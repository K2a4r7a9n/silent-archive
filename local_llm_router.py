#!/usr/bin/env python3
"""
Silent Archive Local Gemma 4 Router (Ollama / Apple Silicon)
============================================================
Routes lightweight text/vision tasks locally at $0.00 using Ollama's local
Gemma 4 models (`gemma4:e4b` / `gemma4:12b-mlx`) and provides automatic
zero-cost fallback if paid Gemini daily/episode budget caps trip.
"""

from __future__ import annotations

import base64
import fcntl
import io
import json
import logging
import os
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional, Tuple

from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "logs")
DEFAULT_LOCAL_LEDGER_PATH = os.path.join(LOGS_DIR, "local_llm_usage.json")
ENV_PATH = os.path.join(BASE_DIR, ".env")

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
LOCAL_FAST_MODEL = os.environ.get("LOCAL_GEMMA4_FAST_MODEL", "gemma4:e4b")
LOCAL_VISION_MODEL = os.environ.get("LOCAL_GEMMA4_VISION_MODEL", "gemma4:12b-mlx")

LOCAL_FIRST_TASKS = frozenset(
    {
        "social_hook",
        "tiktok_hook",
        "editorial_intro_outro",
        "watcher_game_id",
        "video_editor_ios",
        "editorial_game_id",
        "youtube_reply",
        "tiktok_reply",
        "twitter_daemon",
    }
)

BUDGET_FALLBACK_TASKS = frozenset(
    {
        "chapters",
        "subtitle",
        "shorts_dynamic_pick",
        "shorts_combat_pick",
        "thumbnail_art_director",
        "editorial_split_coarse",
        "editorial_split_fine",
    }
)

_AVAIL_CACHE: dict[str, Any] = {"fetched_at": 0.0, "models": []}
logger = logging.getLogger("SilentArchiveLocalLLM")


@dataclass
class LocalLLMResponse:
    """Drop-in response object mimicking `google.genai` GenerateContentResponse attributes."""

    text: str
    model: str
    latency_sec: float = 0.0
    is_local: bool = True
    usage_metadata: Any = None
    candidates: list = field(default_factory=list)


def _read_env_var(key: str) -> Optional[str]:
    val = os.environ.get(key)
    if val is not None and str(val).strip():
        return str(val).strip()
    if os.path.exists(ENV_PATH):
        try:
            with open(ENV_PATH, "r", encoding="utf-8") as f:
                for raw in f:
                    ln = raw.strip()
                    if not ln or ln.startswith("#") or "=" not in ln:
                        continue
                    k, v = ln.split("=", 1)
                    if k.strip() == key:
                        return v.strip().strip('"').strip("'")
        except Exception:
            pass
    return None


def is_local_gemma4_enabled() -> bool:
    """Returns False only when ENABLE_LOCAL_GEMMA4 is explicitly set to 0/false/off/no."""
    raw = _read_env_var("ENABLE_LOCAL_GEMMA4")
    if raw is None or not str(raw).strip():
        return True
    return str(raw).strip().lower() not in ("0", "false", "off", "no")


def is_local_first_task(task: str) -> bool:
    """Returns True if `task` should prefer local Gemma 4 before touching paid Gemini APIs."""
    return str(task or "").strip().lower() in LOCAL_FIRST_TASKS


def is_budget_fallback_task(task: str) -> bool:
    """Returns True if `task` should fall back to local Gemma 4 when Gemini budget caps trip."""
    t_low = str(task or "").strip().lower()
    return t_low in BUDGET_FALLBACK_TASKS or t_low in LOCAL_FIRST_TASKS


def _fetch_ollama_models(ttl: float = 30.0) -> list[str]:
    now = time.time()
    if (now - float(_AVAIL_CACHE.get("fetched_at", 0.0))) < float(ttl):
        return list(_AVAIL_CACHE.get("models") or [])
    models: list[str] = []
    try:
        req = urllib.request.Request(f"{OLLAMA_BASE_URL}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8")) or {}
        for m in data.get("models") or []:
            nm = str(m.get("name") or "").strip()
            if nm:
                models.append(nm)
    except Exception:
        models = []
    _AVAIL_CACHE["fetched_at"] = now
    _AVAIL_CACHE["models"] = models
    return models


def is_ollama_gemma4_available(preferred_model: Optional[str] = None, ttl: float = 30.0) -> Optional[str]:
    """Returns a matching installed Ollama Gemma 4 model name, or None if disabled/unreachable."""
    if not is_local_gemma4_enabled():
        return None
    installed = _fetch_ollama_models(ttl=ttl)
    if not installed:
        return None
    installed_lower = {m.lower(): m for m in installed}

    search_order = []
    for cand in (preferred_model, LOCAL_FAST_MODEL, LOCAL_VISION_MODEL):
        if cand and cand not in search_order:
            search_order.append(cand)
    for cand in search_order:
        if cand.lower() in installed_lower:
            return installed_lower[cand.lower()]
        # Allow tag prefix matches (e.g., gemma4:e4b matches gemma4:e4b-q4_K_M)
        for m_low, m_orig in installed_lower.items():
            if m_low.startswith(cand.lower()):
                return m_orig
    for m_low, m_orig in installed_lower.items():
        if "gemma4" in m_low:
            return m_orig
    return None


def _encode_image_b64(img: Image.Image, max_width: int = 768, quality: int = 85) -> str:
    rgb = img.convert("RGB")
    if rgb.width > max_width:
        new_h = max(1, int(round(rgb.height * (max_width / float(rgb.width)))))
        rgb = rgb.resize((max_width, new_h), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, "JPEG", quality=quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def _extract_prompts_and_images(contents: Any, max_images: int = 6) -> Tuple[str, list[str]]:
    """Extracts concatenated text prompts and up to `max_images` evenly-spaced base64 JPEGs."""
    items = contents if isinstance(contents, (list, tuple)) else [contents]
    texts: list[str] = []
    pil_images: list[Image.Image] = []

    def _visit(obj: Any) -> None:
        if obj is None:
            return
        if isinstance(obj, str):
            s = obj.strip()
            if s:
                texts.append(s)
            return
        if isinstance(obj, Image.Image):
            pil_images.append(obj)
            return
        if isinstance(obj, (bytes, bytearray)):
            try:
                pil_images.append(Image.open(io.BytesIO(bytes(obj))))
            except Exception:
                pass
            return
        if isinstance(obj, (list, tuple)):
            for sub in obj:
                _visit(sub)
            return
        if isinstance(obj, dict):
            if "parts" in obj:
                _visit(obj["parts"])
            elif "text" in obj:
                _visit(obj["text"])
            elif "inline_data" in obj and isinstance(obj["inline_data"], dict):
                raw_d = obj["inline_data"].get("data")
                if isinstance(raw_d, str):
                    try:
                        pil_images.append(Image.open(io.BytesIO(base64.b64decode(raw_d))))
                    except Exception:
                        pass
                elif isinstance(raw_d, (bytes, bytearray)):
                    _visit(bytes(raw_d))
            return
        # Handle google.genai.types.Part / Content objects
        parts = getattr(obj, "parts", None)
        if parts is not None:
            _visit(parts)
            return
        txt_attr = getattr(obj, "text", None)
        if txt_attr:
            _visit(str(txt_attr))
        inline = getattr(obj, "inline_data", None)
        if inline is not None:
            raw_b = getattr(inline, "data", None)
            if raw_b:
                _visit(raw_b)

    for it in items:
        _visit(it)

    if len(pil_images) > max_images > 0:
        step = (len(pil_images) - 1) / float(max(1, max_images - 1))
        idxs = [int(round(i * step)) for i in range(max_images)]
        pil_images = [pil_images[idx] for idx in idxs]

    encoded_imgs: list[str] = []
    for im in pil_images:
        try:
            encoded_imgs.append(_encode_image_b64(im))
        except Exception:
            continue
    return "\n\n".join(texts), encoded_imgs


@contextmanager
def _local_ledger_lock(lock_path: str):
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def record_local_llm_usage(
    model_name: str,
    task: str,
    latency_sec: float,
    has_images: bool = False,
    ledger_path: Optional[str] = None,
) -> dict:
    """Atomically records a $0.00 local Ollama Gemma 4 inference into `logs/local_llm_usage.json`."""
    target = os.path.abspath(ledger_path) if ledger_path else DEFAULT_LOCAL_LEDGER_PATH
    lock_p = f"{os.path.splitext(target)[0]}.lock"
    today = datetime.now().strftime("%Y-%m-%d")
    with _local_ledger_lock(lock_p):
        data: dict = {"schema_version": 1, "updated_at": "", "daily": {}, "by_model": {}, "by_task": {}}
        if os.path.exists(target):
            try:
                loaded = json.load(open(target, "r", encoding="utf-8"))
                if isinstance(loaded, dict):
                    data.update(loaded)
            except Exception:
                pass
        data.setdefault("daily", {})
        data.setdefault("by_model", {})
        data.setdefault("by_task", {})
        day_b = data["daily"].setdefault(today, {"calls": 0, "vision_calls": 0, "total_latency_sec": 0.0, "estimated_usd": 0.0, "by_task": {}})
        day_b["calls"] = int(day_b.get("calls", 0)) + 1
        if has_images:
            day_b["vision_calls"] = int(day_b.get("vision_calls", 0)) + 1
        day_b["total_latency_sec"] = round(float(day_b.get("total_latency_sec", 0.0)) + float(latency_sec), 3)
        day_b["estimated_usd"] = 0.0
        day_tasks = day_b.setdefault("by_task", {})
        day_tasks[task] = int(day_tasks.get(task, 0)) + 1

        mod_b = data["by_model"].setdefault(model_name, {"calls": 0, "estimated_usd": 0.0})
        mod_b["calls"] = int(mod_b.get("calls", 0)) + 1
        mod_b["estimated_usd"] = 0.0

        task_b = data["by_task"].setdefault(task, {"calls": 0, "estimated_usd": 0.0})
        task_b["calls"] = int(task_b.get("calls", 0)) + 1
        task_b["estimated_usd"] = 0.0

        data["updated_at"] = datetime.now().isoformat(timespec="seconds")
        tmp_p = f"{target}.tmp.{os.getpid()}"
        with open(tmp_p, "w", encoding="utf-8") as fw:
            json.dump(data, fw, indent=2)
        os.replace(tmp_p, target)
        return day_b


def get_local_llm_daily_summary(date_str: Optional[str] = None, ledger_path: Optional[str] = None) -> dict:
    """Returns local Gemma 4 call counts and model metadata for a given day (defaults to today)."""
    target = os.path.abspath(ledger_path) if ledger_path else DEFAULT_LOCAL_LEDGER_PATH
    day = date_str or datetime.now().strftime("%Y-%m-%d")
    day_stats = {"calls": 0, "vision_calls": 0, "total_latency_sec": 0.0, "estimated_usd": 0.0, "by_task": {}}
    if os.path.exists(target):
        try:
            loaded = json.load(open(target, "r", encoding="utf-8")) or {}
            if isinstance(loaded.get("daily"), dict) and day in loaded["daily"]:
                day_stats.update(loaded["daily"][day])
        except Exception:
            pass
    active_model = is_ollama_gemma4_available() or LOCAL_FAST_MODEL
    return {"date": day, "active_model": active_model, **day_stats}


def generate_local_gemma4(
    contents: Any,
    task: str = "general",
    max_output_tokens: Optional[int] = 512,
    json_mode: bool = False,
    model: Optional[str] = None,
    timeout: int = 45,
) -> Optional[LocalLLMResponse]:
    """
    Executes local Ollama Gemma 4 inference on Gemini-shaped `contents`.
    Returns `LocalLLMResponse` on success, or `None` if unavailable/error so callers fall back safely.
    """
    chosen_model = is_ollama_gemma4_available(preferred_model=model)
    if not chosen_model:
        return None

    prompt_text, images_b64 = _extract_prompts_and_images(contents, max_images=6)
    if not prompt_text and not images_b64:
        return None

    wants_json = bool(json_mode or ("json" in prompt_text.lower() and "{" in prompt_text))
    msg: dict[str, Any] = {"role": "user", "content": prompt_text or "Describe this image concisely."}
    if images_b64:
        msg["images"] = images_b64

    payload_dict: dict[str, Any] = {
        "model": chosen_model,
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0.2,
            "num_predict": int(max_output_tokens or 512),
        },
        "messages": [msg],
    }
    if wants_json:
        payload_dict["format"] = "json"

    t0 = time.time()
    try:
        req = urllib.request.Request(
            f"{OLLAMA_BASE_URL}/api/chat",
            data=json.dumps(payload_dict).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8")) or {}
        out_text = str(((body.get("message") or {}).get("content")) or "").strip()
        if not out_text:
            return None
        dt = time.time() - t0
        try:
            record_local_llm_usage(chosen_model, task=task, latency_sec=dt, has_images=bool(images_b64))
        except Exception:
            pass
        return LocalLLMResponse(text=out_text, model=chosen_model, latency_sec=dt)
    except Exception as exc:
        logger.debug(f"Local Gemma 4 call skipped/failed for {task}: {exc}")
        return None
