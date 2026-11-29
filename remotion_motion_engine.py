#!/usr/bin/env python3
"""
Remotion Motion Overlay Engine for The Silent Game Archive.
Renders collector-aesthetic transparent alpha motion graphics (ProRes 4444 yuva444p10le)
from `remotion_studio/` with strict forbidden-term sanitization.
"""

import json
import os
import re
import subprocess

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REMOTION_STUDIO_DIR = os.path.join(BASE_DIR, "remotion_studio")


def _sanitize_text(text: str) -> str:
    cleaned = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(text or ""))
    return cleaned.strip()


def _sanitize_props(props: dict) -> dict:
    return {k: (_sanitize_text(v) if isinstance(v, str) else v) for k, v in (props or {}).items()}


def is_remotion_ready() -> bool:
    """Returns True when `remotion_studio` dependencies and root entrypoints are installed."""
    bin_path = os.path.join(REMOTION_STUDIO_DIR, "node_modules", ".bin", "remotion")
    root_path = os.path.join(REMOTION_STUDIO_DIR, "src", "Root.tsx")
    return os.path.exists(bin_path) and os.path.exists(root_path)


def render_remotion_overlay(
    composition_id: str,
    props: dict,
    out_path: str,
    codec: str = "prores",
    pixel_format: str = "yuva444p10le",
    timeout_sec: int = 90,
) -> str | None:
    """
    Renders a transparent Remotion motion composition to `out_path`.
    Returns `out_path` on success or `None` if Remotion is unavailable or rendering fails.
    """
    if not is_remotion_ready():
        return None
    clean_props = _sanitize_props(props)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    remotion_bin = os.path.join(REMOTION_STUDIO_DIR, "node_modules", ".bin", "remotion")
    cmd = [
        remotion_bin,
        "render",
        "src/index.ts",
        composition_id,
        os.path.abspath(out_path),
        f"--props={json.dumps(clean_props)}",
        f"--codec={codec}",
        f"--pixel-format={pixel_format}",
        "--chrome-mode=chrome-for-testing",
        "--image-format=png",
        "--log=error",
    ]
    if codec == "prores":
        cmd.append("--prores-profile=4444")
    try:
        res = subprocess.run(
            cmd,
            cwd=REMOTION_STUDIO_DIR,
            capture_output=True,
            text=True,
            timeout=int(timeout_sec),
        )
        if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            return os.path.abspath(out_path)
    except Exception:
        pass
    return None


def render_remotion_hook_overlay(hook_text: str, out_path: str) -> str | None:
    return render_remotion_overlay("ShortsKineticHook", {"hookText": hook_text}, out_path)


def render_remotion_end_cta_overlay(line1: str, line2: str, out_path: str) -> str | None:
    return render_remotion_overlay("ShortsEndCta", {"line1": line1, "line2": line2}, out_path)


def render_remotion_end_card(game_title: str, next_subtitle: str, out_path: str) -> str | None:
    return render_remotion_overlay(
        "EpisodeEndCard",
        {"gameTitle": game_title, "nextSubtitle": next_subtitle},
        out_path,
    )
