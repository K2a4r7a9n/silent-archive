#!/usr/bin/env python3
"""
Silent Archive — Centralized Gemini API Cost Guard, Thinking Cap & Spend Ledger
===============================================================================
Prevents runaway paid-tier Gemini bills while preserving studio output quality:
1. Bounds `thinking_budget` / `thinking_level` and `max_output_tokens` per task
   (no unbounded reasoning-token burn on simple classifications or JSON extraction).
2. Tracks exact input, output, thinking tokens, image counts, and conservative
   upper-bound USD spend per model and per task in `logs/gemini_spend_ledger.json`.
3. Enforces hard configurable caps via environment / `.env` overrides:
   - GEMINI_DAILY_BUDGET_USD   (default: 1.00)
   - GEMINI_MONTHLY_BUDGET_USD (default: 10.00)
   - GEMINI_DAILY_IMAGE_CAP    (default: 5)
   - GEMINI_HOURLY_CALL_CAP    (default: 40)
   - GEMINI_WARN_PCT           (default: 0.75)
"""

import argparse
import contextvars
import copy
import fcntl
import json
import logging
import os
import subprocess
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER_PATH = os.path.join(BASE_DIR, "logs", "gemini_spend_ledger.json")
_ACTIVE_EPISODE_CTX: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("sa_episode_spend", default=None)

logger = logging.getLogger("gemini_cost_guard")
logging.getLogger("google_genai._api_client").setLevel(logging.ERROR)

# Conservative upper-bound rates ($ per 1M tokens) and per-image generation floor ($)
MODEL_PRICING_PER_1M = {
    # Flash-Lite & Gemini 2.5 Flash tier
    "gemini-3.5-flash-lite": {"in": 0.30, "out": 2.50, "per_img": 0.0},
    "gemini-3.1-flash-lite": {"in": 0.30, "out": 2.50, "per_img": 0.0},
    "gemini-flash-lite-latest": {"in": 0.30, "out": 2.50, "per_img": 0.0},
    "gemini-2.5-flash": {"in": 0.30, "out": 2.50, "per_img": 0.0},
    # Gemini 3 Flash Preview / 3.x Flash tier
    "gemini-3-flash-preview": {"in": 0.50, "out": 3.00, "per_img": 0.0},
    "gemini-3.5-flash": {"in": 0.50, "out": 3.00, "per_img": 0.0},
    "gemini-3.6-flash": {"in": 0.50, "out": 3.00, "per_img": 0.0},
    "gemini-3.7-flash": {"in": 0.50, "out": 3.00, "per_img": 0.0},
    "gemini-3.8-flash": {"in": 0.50, "out": 3.00, "per_img": 0.0},
    # Flash Image generation models
    "gemini-3.1-flash-image": {"in": 1.50, "out": 7.50, "per_img": 0.067},
    "gemini-3.1-flash-image-preview": {"in": 1.50, "out": 7.50, "per_img": 0.067},
    "gemini-nano-banana-2.1": {"in": 1.50, "out": 7.50, "per_img": 0.067},
    "gemini-3.1-flash-lite-image": {"in": 1.50, "out": 7.50, "per_img": 0.067},
    "gemini-2.5-flash-image": {"in": 1.50, "out": 7.50, "per_img": 0.067},
    # Pro Image generation models
    "gemini-3-pro-image": {"in": 2.00, "out": 12.00, "per_img": 0.134},
    "gemini-3-pro-image-preview": {"in": 2.00, "out": 12.00, "per_img": 0.134},
    # Open Gemma models
    "gemma-4-31b-it": {"in": 0.15, "out": 0.60, "per_img": 0.0},
    "gemma-4-26b-a4b-it": {"in": 0.15, "out": 0.60, "per_img": 0.0},
}
DEFAULT_PRICING = {"in": 0.50, "out": 3.00, "per_img": 0.0}

# Models discovered at runtime not to support ThinkingConfig
_NO_THINKING_MODELS: set[str] = set()

# Non-reasoning structured extraction / classification / audit tasks where paid thinking tokens are disabled
NO_THINKING_TASKS = frozenset({
    "chapters",
    "shorts_dynamic_pick",
    "shorts_combat_pick",
    "editorial_split_coarse",
    "editorial_split_fine",
    "thumbnail_audit",
    "thumbnail_art_director",
    "video_editor_ios",
})


class GeminiBudgetExceeded(RuntimeError):
    """Raised when a Gemini API call would exceed configured spend or rate caps."""


def _read_env_setting(key: str, default: str) -> str:
    val = os.environ.get(key)
    if val is not None and str(val).strip():
        return str(val).strip()
    env_p = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_p):
        try:
            with open(env_p, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k_line, v_line = s.split("=", 1)
                    if k_line.strip() == key:
                        clean = v_line.strip().strip('"').strip("'")
                        if clean:
                            return clean
        except Exception:
            pass
    return default


def load_budget_limits() -> dict:
    """Loads budget caps from environment variables / .env with safe defaults."""
    def _f(key: str, d: float) -> float:
        try:
            return max(0.0, float(_read_env_setting(key, str(d))))
        except Exception:
            return d

    def _i(key: str, d: int) -> int:
        try:
            return max(0, int(float(_read_env_setting(key, str(d)))))
        except Exception:
            return d

    return {
        "daily_budget_usd": _f("GEMINI_DAILY_BUDGET_USD", 1.00),
        "monthly_budget_usd": _f("GEMINI_MONTHLY_BUDGET_USD", 10.00),
        "daily_image_cap": _i("GEMINI_DAILY_IMAGE_CAP", 5),
        "hourly_call_cap": _i("GEMINI_HOURLY_CALL_CAP", 40),
        "per_episode_budget_usd": _f("GEMINI_PER_EPISODE_BUDGET_USD", 0.15),
        "warn_pct": min(1.0, max(0.1, _f("GEMINI_WARN_PCT", 0.75))),
    }


@contextmanager
def episode_spend_scope(episode_key: str):
    """Tracks and bounds cumulative Gemini spend within a single processed episode."""
    scope = {"key": str(episode_key or "episode"), "usd": 0.0}
    token = _ACTIVE_EPISODE_CTX.set(scope)
    try:
        yield scope
    finally:
        _ACTIVE_EPISODE_CTX.reset(token)


def _normalize_model_name(model_name: str) -> str:
    m = str(model_name or "").strip()
    if m.startswith("models/"):
        m = m[len("models/"):]
    return m


def _lookup_pricing(model_name: str) -> dict:
    norm = _normalize_model_name(model_name)
    if norm in MODEL_PRICING_PER_1M:
        return MODEL_PRICING_PER_1M[norm]
    low = norm.lower()
    if "pro-image" in low:
        return MODEL_PRICING_PER_1M["gemini-3-pro-image"]
    if "image" in low or "banana" in low:
        return MODEL_PRICING_PER_1M["gemini-3.1-flash-image"]
    if "flash-lite" in low:
        return MODEL_PRICING_PER_1M["gemini-3.5-flash-lite"]
    if "gemma" in low:
        return MODEL_PRICING_PER_1M["gemma-4-31b-it"]
    return DEFAULT_PRICING


def _resolve_ledger_and_lock(ledger_path: Optional[str] = None) -> Tuple[str, str]:
    lp = os.path.abspath(ledger_path) if ledger_path else DEFAULT_LEDGER_PATH
    stem = os.path.splitext(lp)[0]
    return lp, f"{stem}.lock"


@contextmanager
def _ledger_lock(lock_path: str):
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _empty_ledger() -> dict:
    return {
        "schema_version": 1,
        "updated_at": "",
        "daily": {},
        "hourly": {},
        "monthly": {},
        "by_model": {},
        "by_task": {},
        "alerts_sent": {"warn_days": [], "cap_days": []},
    }


def _load_ledger_unlocked(ledger_file: str) -> dict:
    if os.path.exists(ledger_file):
        try:
            with open(ledger_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                base = _empty_ledger()
                base.update(data)
                base.setdefault("daily", {})
                base.setdefault("hourly", {})
                base.setdefault("monthly", {})
                base.setdefault("by_model", {})
                base.setdefault("by_task", {})
                base.setdefault("alerts_sent", {"warn_days": [], "cap_days": []})
                return base
        except Exception:
            pass
    return _empty_ledger()


def _save_ledger_unlocked(ledger_file: str, data: dict) -> None:
    os.makedirs(os.path.dirname(ledger_file), exist_ok=True)
    tmp_p = f"{ledger_file}.tmp.{os.getpid()}"
    with open(tmp_p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_p, ledger_file)


def _send_macos_alert(title: str, message: str) -> None:
    try:
        t_clean = title.replace('"', "'")
        m_clean = message.replace('"', "'")
        subprocess.Popen(
            ["osascript", "-e", f'display notification "{m_clean}" with title "{t_clean}"'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def _extract_tokens(usage_metadata: Any = None, raw_json: Optional[dict] = None) -> Tuple[int, int, int]:
    meta = usage_metadata
    if meta is None and isinstance(raw_json, dict):
        meta = raw_json.get("usageMetadata") or raw_json.get("usage_metadata")
    if meta is None:
        return 0, 0, 0

    def _get_field(*names: str) -> int:
        for nm in names:
            val = meta.get(nm) if isinstance(meta, dict) else getattr(meta, nm, None)
            if val is not None:
                try:
                    return max(0, int(val))
                except Exception:
                    return 0
        return 0

    in_tok = _get_field("prompt_token_count", "promptTokenCount")
    out_tok = _get_field("candidates_token_count", "candidatesTokenCount")
    thought_tok = _get_field("thoughts_token_count", "thoughtsTokenCount")
    return in_tok, out_tok, thought_tok


def _count_sdk_inline_images(resp: Any) -> int:
    count = 0
    try:
        candidates = getattr(resp, "candidates", None) or []
        for cand in candidates:
            content = getattr(cand, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    count += 1
    except Exception:
        pass
    return count


def _count_rest_inline_images(resp_data: Any) -> int:
    count = 0
    try:
        for cand in (resp_data or {}).get("candidates", []) or []:
            parts = (cand.get("content") or {}).get("parts", []) or []
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict) and inline.get("data"):
                    count += 1
    except Exception:
        pass
    return count


def _new_bucket() -> dict:
    return {
        "calls": 0,
        "images": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "thought_tokens": 0,
        "estimated_usd": 0.0,
    }


def _add_to_bucket(bucket: dict, in_tok: int, out_tok: int, thought_tok: int, images: int, usd: float) -> None:
    bucket["calls"] = int(bucket.get("calls", 0)) + 1
    bucket["images"] = int(bucket.get("images", 0)) + int(images)
    bucket["input_tokens"] = int(bucket.get("input_tokens", 0)) + int(in_tok)
    bucket["output_tokens"] = int(bucket.get("output_tokens", 0)) + int(out_tok)
    bucket["thought_tokens"] = int(bucket.get("thought_tokens", 0)) + int(thought_tok)
    bucket["estimated_usd"] = round(float(bucket.get("estimated_usd", 0.0)) + float(usd), 6)


def check_budget_available(
    task: str = "general",
    is_image: bool = False,
    ledger_path: Optional[str] = None,
) -> Tuple[bool, str]:
    """Checks hourly call cap, daily USD cap, daily image cap, and monthly USD cap."""
    limits = load_budget_limits()
    ledger_file, lock_file = _resolve_ledger_and_lock(ledger_path)
    now = datetime.now()
    day_key = now.strftime("%Y-%m-%d")
    hour_key = now.strftime("%Y-%m-%dT%H")
    month_key = now.strftime("%Y-%m")

    with _ledger_lock(lock_file):
        data = _load_ledger_unlocked(ledger_file)

    hourly_b = (data.get("hourly") or {}).get(hour_key, {})
    daily_b = (data.get("daily") or {}).get(day_key, {})
    monthly_b = (data.get("monthly") or {}).get(month_key, {})

    hourly_calls = int(hourly_b.get("calls", 0))
    daily_usd = float(daily_b.get("estimated_usd", 0.0))
    daily_imgs = int(daily_b.get("images", 0))
    monthly_usd = float(monthly_b.get("estimated_usd", 0.0))

    if hourly_calls >= limits["hourly_call_cap"]:
        return False, (
            f"Hourly Gemini call cap reached ({hourly_calls}/{limits['hourly_call_cap']} "
            f"calls in {hour_key}; task={task})"
        )
    if daily_usd >= limits["daily_budget_usd"]:
        return False, (
            f"Daily Gemini USD budget reached (${daily_usd:.4f}/${limits['daily_budget_usd']:.2f} "
            f"on {day_key}; task={task})"
        )
    if is_image and daily_imgs >= limits["daily_image_cap"]:
        return False, (
            f"Daily Gemini image cap reached ({daily_imgs}/{limits['daily_image_cap']} "
            f"images on {day_key}; task={task})"
        )
    if monthly_usd >= limits["monthly_budget_usd"]:
        return False, (
            f"Monthly Gemini USD budget reached (${monthly_usd:.4f}/${limits['monthly_budget_usd']:.2f} "
            f"in {month_key}; task={task})"
        )
    ep_scope = _ACTIVE_EPISODE_CTX.get()
    if isinstance(ep_scope, dict) and limits.get("per_episode_budget_usd", 0.0) > 0.0:
        if float(ep_scope.get("usd", 0.0)) >= limits["per_episode_budget_usd"]:
            return False, (
                f"Per-episode Gemini USD budget reached (${ep_scope['usd']:.4f}/"
                f"${limits['per_episode_budget_usd']:.2f} for {ep_scope.get('key', 'episode')}; task={task})"
            )
    return True, "ok"


def record_usage(
    model_name: str,
    task: str = "general",
    usage_metadata: Any = None,
    is_image: bool = False,
    image_count: int = 0,
    raw_json: Optional[dict] = None,
    ledger_path: Optional[str] = None,
) -> dict:
    """Atomically records a completed Gemini API call and its estimated USD cost."""
    norm_model = _normalize_model_name(model_name) or "unknown"
    pricing = _lookup_pricing(norm_model)
    in_tok, out_tok, thought_tok = _extract_tokens(usage_metadata=usage_metadata, raw_json=raw_json)
    eff_img_count = int(image_count) if image_count > 0 else (1 if is_image else 0)

    token_usd = (in_tok * pricing["in"] + (out_tok + thought_tok) * pricing["out"]) / 1_000_000.0
    if is_image or image_count > 0 or pricing["per_img"] > 0.0:
        per_img_rate = pricing["per_img"] or 0.067
        img_floor = max(1, eff_img_count) * per_img_rate
        est_usd = max(token_usd, (in_tok * pricing["in"]) / 1_000_000.0 + img_floor)
        eff_img_count = max(1, eff_img_count)
    else:
        est_usd = token_usd

    now = datetime.now()
    day_key = now.strftime("%Y-%m-%d")
    hour_key = now.strftime("%Y-%m-%dT%H")
    month_key = now.strftime("%Y-%m")
    limits = load_budget_limits()

    ledger_file, lock_file = _resolve_ledger_and_lock(ledger_path)
    notify_warn = False
    notify_cap = False
    daily_total_usd = 0.0

    with _ledger_lock(lock_file):
        data = _load_ledger_unlocked(ledger_file)
        data["updated_at"] = now.isoformat(timespec="seconds")

        for sec, k in (
            ("daily", day_key),
            ("hourly", hour_key),
            ("monthly", month_key),
            ("by_model", norm_model),
            ("by_task", str(task or "general")),
        ):
            bucket = data[sec].setdefault(k, _new_bucket())
            _add_to_bucket(bucket, in_tok, out_tok, thought_tok, eff_img_count, est_usd)

        # Prune hourly buckets > 48h and daily buckets > 65 days
        cutoff_hour = (now - timedelta(hours=48)).strftime("%Y-%m-%dT%H")
        data["hourly"] = {hk: hv for hk, hv in data["hourly"].items() if hk >= cutoff_hour}
        cutoff_day = (now - timedelta(days=65)).strftime("%Y-%m-%d")
        data["daily"] = {dk: dv for dk, dv in data["daily"].items() if dk >= cutoff_day}

        daily_total_usd = float(data["daily"][day_key]["estimated_usd"])
        alerts = data.setdefault("alerts_sent", {"warn_days": [], "cap_days": []})
        warn_days = alerts.setdefault("warn_days", [])
        cap_days = alerts.setdefault("cap_days", [])

        if daily_total_usd >= limits["daily_budget_usd"] and day_key not in cap_days:
            cap_days.append(day_key)
            alerts["cap_days"] = cap_days[-14:]
            notify_cap = True
        elif daily_total_usd >= limits["daily_budget_usd"] * limits["warn_pct"] and day_key not in warn_days:
            warn_days.append(day_key)
            alerts["warn_days"] = warn_days[-14:]
            notify_warn = True

        _save_ledger_unlocked(ledger_file, data)

    ep_scope = _ACTIVE_EPISODE_CTX.get()
    if isinstance(ep_scope, dict):
        ep_scope["usd"] = round(float(ep_scope.get("usd", 0.0)) + float(est_usd), 6)

    if notify_cap:
        msg = f"Daily Gemini budget reached: ${daily_total_usd:.2f} / ${limits['daily_budget_usd']:.2f}. Pausing non-critical AI calls."
        logger.warning(f"🛑 [GEMINI BUDGET] {msg}")
        if ledger_path is None:
            _send_macos_alert("Silent Archive Gemini Cap Reached", msg)
    elif notify_warn:
        msg = f"Gemini daily spend hit ${daily_total_usd:.2f} / ${limits['daily_budget_usd']:.2f} ({int(limits['warn_pct'] * 100)}%+ alert)."
        logger.warning(f"⚠️ [GEMINI BUDGET] {msg}")
        if ledger_path is None:
            _send_macos_alert("Silent Archive Gemini Spend Alert", msg)

    return {
        "model": norm_model,
        "task": task,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "thought_tokens": thought_tok,
        "images": eff_img_count,
        "estimated_usd": round(est_usd, 6),
        "daily_total_usd": round(daily_total_usd, 6),
    }


def build_thinking_config(model_name: str, thinking_budget: Optional[int]):
    """Builds a ThinkingConfig appropriate for the model family, or None if unsupported/disabled."""
    norm = _normalize_model_name(model_name)
    low = norm.lower()
    if thinking_budget is None or norm in _NO_THINKING_MODELS:
        return None
    if any(tok in low for tok in ("image", "banana", "gemma", "tts", "live", "transcribe")):
        return None

    from google.genai import types
    budget_i = int(thinking_budget)
    if "gemini-2.5" in low:
        return types.ThinkingConfig(thinking_budget=budget_i)
    if "gemini-3" in low:
        lvl = "MINIMAL" if budget_i <= 0 else "LOW"
        return types.ThinkingConfig(thinking_level=lvl)
    return None


def _build_rest_thinking_payload(model_name: str, thinking_budget: Optional[int]) -> Optional[dict]:
    norm = _normalize_model_name(model_name)
    low = norm.lower()
    if thinking_budget is None or norm in _NO_THINKING_MODELS:
        return None
    if any(tok in low for tok in ("image", "banana", "gemma", "tts", "live", "transcribe")):
        return None
    budget_i = int(thinking_budget)
    if "gemini-2.5" in low:
        return {"thinkingBudget": budget_i}
    if "gemini-3" in low:
        return {"thinkingLevel": "MINIMAL" if budget_i <= 0 else "LOW"}
    return None


def _prepare_sdk_config(
    model_name: str,
    config: Any,
    thinking_budget: Optional[int],
    max_output_tokens: Optional[int],
    is_image: bool,
):
    from google.genai import types

    if config is None:
        updates: dict[str, Any] = {}
        if not is_image:
            tc = build_thinking_config(model_name, thinking_budget)
            if tc is not None:
                updates["thinking_config"] = tc
        if max_output_tokens is not None:
            updates["max_output_tokens"] = int(max_output_tokens)
        return types.GenerateContentConfig(**updates) if updates else None

    if isinstance(config, dict):
        cfg_dict = dict(config)
        if not is_image and "thinking_config" not in cfg_dict:
            tc = build_thinking_config(model_name, thinking_budget)
            if tc is not None:
                cfg_dict["thinking_config"] = tc
        if max_output_tokens is not None and "max_output_tokens" not in cfg_dict:
            cfg_dict["max_output_tokens"] = int(max_output_tokens)
        return types.GenerateContentConfig(**cfg_dict)

    updates = {}
    if not is_image and getattr(config, "thinking_config", None) is None:
        tc = build_thinking_config(model_name, thinking_budget)
        if tc is not None:
            updates["thinking_config"] = tc
    if max_output_tokens is not None and getattr(config, "max_output_tokens", None) is None:
        updates["max_output_tokens"] = int(max_output_tokens)
    if not updates:
        return config
    return config.model_copy(update=updates)


def guarded_generate_content(
    client: Any,
    model: str,
    contents: Any,
    task: str = "general",
    config: Any = None,
    thinking_budget: Optional[int] = 0,
    max_output_tokens: Optional[int] = None,
    is_image: bool = False,
    ledger_path: Optional[str] = None,
):
    """Budget-gated wrapper around google.genai client.models.generate_content()."""
    norm_model = _normalize_model_name(model)
    low_m = norm_model.lower()
    eff_is_image = bool(is_image or "image" in low_m or "banana" in low_m)

    if str(task or "").strip() in NO_THINKING_TASKS and _read_env_setting("GEMINI_ALLOW_THINKING", "0") != "1":
        thinking_budget = 0

    # Local-First $0.00 routing on lightweight high-volume tasks (never when image or custom unit-test ledger_path is passed)
    if (not eff_is_image) and (ledger_path is None):
        try:
            from local_llm_router import generate_local_gemma4, is_local_first_task
            if is_local_first_task(task):
                local_resp = generate_local_gemma4(
                    contents=contents,
                    task=task,
                    max_output_tokens=max_output_tokens,
                )
                if local_resp and local_resp.text:
                    logger.info(
                        f"⚡ [LOCAL GEMMA 4] Routed {task} locally via {local_resp.model} "
                        f"($0.00, {local_resp.latency_sec:.2f}s)"
                    )
                    return local_resp
        except Exception:
            pass

    allowed, reason = check_budget_available(task=task, is_image=eff_is_image, ledger_path=ledger_path)
    if not allowed:
        if (not eff_is_image) and (ledger_path is None):
            try:
                from local_llm_router import generate_local_gemma4, is_budget_fallback_task
                if is_budget_fallback_task(task):
                    fb_resp = generate_local_gemma4(
                        contents=contents,
                        task=task,
                        max_output_tokens=max_output_tokens,
                        json_mode=True,
                    )
                    if fb_resp and fb_resp.text:
                        logger.info(
                            f"♻️ [LOCAL GEMMA 4 FALLBACK] Gemini budget cap reached for {task} — "
                            f"served locally via {fb_resp.model} ($0.00, {fb_resp.latency_sec:.2f}s)"
                        )
                        return fb_resp
            except Exception:
                pass
        logger.warning(f"🛑 [GEMINI BUDGET] Blocked {task} call to {norm_model}: {reason}")
        raise GeminiBudgetExceeded(reason)

    eff_cfg = _prepare_sdk_config(norm_model, config, thinking_budget, max_output_tokens, eff_is_image)

    try:
        call_kwargs = {"model": model, "contents": contents}
        if eff_cfg is not None:
            call_kwargs["config"] = eff_cfg
        resp = client.models.generate_content(**call_kwargs)
    except Exception as exc:
        err_low = str(exc).lower()
        has_tc = eff_cfg is not None and getattr(eff_cfg, "thinking_config", None) is not None
        if has_tc and ("thinking" in err_low or "invalid_argument" in err_low):
            _NO_THINKING_MODELS.add(norm_model)
            retry_cfg = eff_cfg.model_copy(update={"thinking_config": None})
            resp = client.models.generate_content(model=model, contents=contents, config=retry_cfg)
        else:
            raise

    img_count = _count_sdk_inline_images(resp)
    record_usage(
        norm_model,
        task=task,
        usage_metadata=getattr(resp, "usage_metadata", None),
        is_image=eff_is_image or img_count > 0,
        image_count=img_count,
        ledger_path=ledger_path,
    )
    return resp


def guarded_rest_generate_content(
    api_key: str,
    model: str,
    payload: dict,
    task: str = "general",
    thinking_budget: Optional[int] = 0,
    max_output_tokens: Optional[int] = None,
    timeout: int = 35,
    ledger_path: Optional[str] = None,
) -> dict:
    """Budget-gated wrapper for REST calls to generativelanguage.googleapis.com."""
    norm_model = _normalize_model_name(model)
    low_m = norm_model.lower()
    eff_is_image = bool("image" in low_m or "banana" in low_m)

    if str(task or "").strip() in NO_THINKING_TASKS and _read_env_setting("GEMINI_ALLOW_THINKING", "0") != "1":
        thinking_budget = 0

    allowed, reason = check_budget_available(task=task, is_image=eff_is_image, ledger_path=ledger_path)
    if not allowed:
        logger.warning(f"🛑 [GEMINI BUDGET] Blocked REST {task} call to {norm_model}: {reason}")
        raise GeminiBudgetExceeded(reason)

    eff_payload = copy.deepcopy(payload) if isinstance(payload, dict) else {}
    gen_cfg = dict(eff_payload.get("generationConfig") or {})
    if max_output_tokens is not None and "maxOutputTokens" not in gen_cfg:
        gen_cfg["maxOutputTokens"] = int(max_output_tokens)

    injected_thinking = False
    if not eff_is_image and "thinkingConfig" not in gen_cfg:
        tc_rest = _build_rest_thinking_payload(norm_model, thinking_budget)
        if tc_rest is not None:
            gen_cfg["thinkingConfig"] = tc_rest
            injected_thinking = True

    if gen_cfg:
        eff_payload["generationConfig"] = gen_cfg

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{norm_model}:generateContent?key={api_key}"

    def _post(body_dict: dict) -> dict:
        req = urllib.request.Request(
            url,
            data=json.dumps(body_dict).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        resp_data = _post(eff_payload)
    except urllib.error.HTTPError as he:
        if he.code == 400 and injected_thinking:
            err_body = ""
            try:
                err_body = he.read().decode("utf-8", errors="ignore")
            except Exception:
                pass
            if "thinking" in err_body.lower() or "invalid" in err_body.lower() or not err_body:
                _NO_THINKING_MODELS.add(norm_model)
                eff_payload["generationConfig"].pop("thinkingConfig", None)
                if not eff_payload["generationConfig"]:
                    eff_payload.pop("generationConfig", None)
                resp_data = _post(eff_payload)
            else:
                raise RuntimeError(f"HTTP 400 from {norm_model}: {err_body[:300]}") from he
        else:
            raise

    img_count = _count_rest_inline_images(resp_data)
    record_usage(
        norm_model,
        task=task,
        raw_json=resp_data,
        is_image=eff_is_image or img_count > 0,
        image_count=img_count,
        ledger_path=ledger_path,
    )
    return resp_data


def format_spend_report(ledger_path: Optional[str] = None) -> str:
    """Formats a human-readable budget and spend report from the ledger."""
    limits = load_budget_limits()
    ledger_file, lock_file = _resolve_ledger_and_lock(ledger_path)
    with _ledger_lock(lock_file):
        data = _load_ledger_unlocked(ledger_file)

    now = datetime.now()
    day_key = now.strftime("%Y-%m-%d")
    hour_key = now.strftime("%Y-%m-%dT%H")
    month_key = now.strftime("%Y-%m")

    d_b = data.get("daily", {}).get(day_key, _new_bucket())
    h_b = data.get("hourly", {}).get(hour_key, _new_bucket())
    m_b = data.get("monthly", {}).get(month_key, _new_bucket())

    lines = [
        "=== SILENT ARCHIVE GEMINI SPEND REPORT ===",
        f"Ledger Path   : {ledger_file}",
        f"Last Updated  : {data.get('updated_at') or 'never'}",
        f"Today ({day_key}) : ${d_b['estimated_usd']:.4f} / ${limits['daily_budget_usd']:.2f} "
        f"| calls={d_b['calls']} | images={d_b['images']}/{limits['daily_image_cap']} "
        f"| tokens(in={d_b['input_tokens']:,}, out={d_b['output_tokens']:,}, think={d_b['thought_tokens']:,})",
        f"Hour  ({hour_key}) : calls={h_b['calls']}/{limits['hourly_call_cap']} | ${h_b['estimated_usd']:.4f}",
        f"Month ({month_key})    : ${m_b['estimated_usd']:.4f} / ${limits['monthly_budget_usd']:.2f} | calls={m_b['calls']} | images={m_b['images']}",
    ]
    by_model = data.get("by_model") or {}
    if by_model:
        lines.append("\nBy Model:")
        for m_name, b in sorted(by_model.items(), key=lambda x: -float(x[1].get("estimated_usd", 0.0))):
            lines.append(
                f"  - {m_name:30s}: ${b['estimated_usd']:.4f} | calls={b['calls']} | imgs={b['images']} "
                f"| in={b['input_tokens']:,} out={b['output_tokens']:,} think={b['thought_tokens']:,}"
            )
    by_task = data.get("by_task") or {}
    if by_task:
        lines.append("\nBy Task:")
        for t_name, b in sorted(by_task.items(), key=lambda x: -float(x[1].get("estimated_usd", 0.0))):
            lines.append(
                f"  - {t_name:30s}: ${b['estimated_usd']:.4f} | calls={b['calls']} | imgs={b['images']}"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Silent Archive Gemini Cost Guard & Spend Ledger")
    parser.add_argument("--report", action="store_true", help="Print formatted spend report")
    parser.add_argument("--json", action="store_true", help="Print raw JSON ledger with current limits")
    parser.add_argument("--ledger", default=None, help="Optional custom ledger path")
    args = parser.parse_args()

    if args.json:
        lf, lkf = _resolve_ledger_and_lock(args.ledger)
        with _ledger_lock(lkf):
            payload = {"limits": load_budget_limits(), "ledger": _load_ledger_unlocked(lf)}
        print(json.dumps(payload, indent=2))
    else:
        print(format_spend_report(ledger_path=args.ledger))
