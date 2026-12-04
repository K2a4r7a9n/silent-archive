#!/opt/homebrew/bin/python3.11
"""
Multi-Channel Auto-Router for The Silent Game Archive Network
=============================================================
Routes uploads, playlists, and Shorts safely across the 3-channel network:
- `main`: The Silent Game Archive (AAA PC/Console No-Commentary Gameplay)
- `ambience`: The Silent Ambience Archive (1-5+ hour 4K 60FPS Soundscapes)
- `mobile`: The Silent Mobile Archive (AFK Journey & Mobile/Gacha 120FPS Gameplay)

Fail-closed by design:
- Non-main channels default to `hold_until_authorized=True` / `enabled=False`.
- Until a channel has both a non-empty `channel_id` and a token file on disk,
  `is_ready` is False so items hold safely instead of accidentally uploading to `main`
  or a personal Google account.
"""

import json
import os
from typing import Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CHANNELS_CONFIG_PATH = os.path.join(BASE_DIR, "config", "channels.json")
SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"

MOBILE_GAME_KEYWORDS = (
    "afk journey",
    "afk_journey",
    "plinkidle",
    "clicky islands",
    "clicky_islands",
    "shred dead",
    "screenrecording_",
)

AMBIENCE_KEYWORDS = (
    "ambience",
    "ambiance",
    "soundscape",
    "5-hour world ambience",
    "day_to_night",
    "day-to-night",
)


def _default_channels_payload() -> dict:
    return {
        "channels": {
            "main": {
                "name": "The Silent Game Archive",
                "channel_id": SILENT_ARCHIVE_CHANNEL_ID,
                "tokens": ["token.json", "token_secondary.json", "token_3.json"],
                "enabled": True,
                "hold_until_authorized": False,
                "default_no_commentary": True,
            },
            "ambience": {
                "name": "The Silent Ambience Archive",
                "channel_id": None,
                "tokens": ["token_ambience.json"],
                "enabled": False,
                "hold_until_authorized": True,
                "default_no_commentary": True,
            },
            "mobile": {
                "name": "The Silent Mobile Archive",
                "channel_id": None,
                "tokens": ["token_mobile.json"],
                "enabled": False,
                "hold_until_authorized": True,
                "default_no_commentary": True,
            },
        }
    }


def load_channels_config(config_path: Optional[str] = None) -> dict:
    """Loads `config/channels.json`, falling back safely to fail-closed defaults."""
    cfg_p = config_path or DEFAULT_CHANNELS_CONFIG_PATH
    defaults = _default_channels_payload()
    if not os.path.exists(cfg_p):
        return defaults
    try:
        with open(cfg_p, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        if not isinstance(data, dict) or not isinstance(data.get("channels"), dict):
            return defaults
        merged = {"channels": dict(defaults["channels"])}
        for k, v in data["channels"].items():
            if isinstance(v, dict):
                base_entry = dict(merged["channels"].get(k, {}))
                base_entry.update(v)
                merged["channels"][k] = base_entry
        return merged
    except Exception:
        return defaults


def _resolve_existing_token(tokens: list, base_dir: str) -> Optional[str]:
    for tok_name in tokens or []:
        t_str = str(tok_name or "").strip()
        if not t_str:
            continue
        t_path = t_str if os.path.isabs(t_str) else os.path.join(base_dir, t_str)
        if os.path.exists(t_path) and os.path.isfile(t_path):
            return t_path
    return None


def resolve_target_channel(
    game_title: str = "",
    is_ambiance: bool = False,
    is_short: bool = False,
    filename: str = "",
    config_path: Optional[str] = None,
    base_dir: Optional[str] = None,
) -> dict:
    """
    Deterministically routes a video or Short to `ambience`, `mobile`, or `main`
    and reports whether that target channel is authorized and ready for live upload.
    """
    eff_base = base_dir or BASE_DIR
    cfg = load_channels_config(config_path=config_path)
    channels = cfg.get("channels", {})

    blob = f"{game_title or ''} {filename or ''}".strip().lower()
    if bool(is_ambiance) or any(k in blob for k in AMBIENCE_KEYWORDS):
        channel_key = "ambience"
        reason = "ambience_flag_or_keyword"
    elif any(k in blob for k in MOBILE_GAME_KEYWORDS):
        channel_key = "mobile"
        reason = "mobile_game_keyword"
    else:
        channel_key = "main"
        reason = "default_aaa_gaming"

    entry = dict(channels.get(channel_key) or {})
    ch_name = str(entry.get("name") or f"Silent Archive ({channel_key})")
    ch_id = str(entry.get("channel_id") or "").strip() or None
    tokens = list(entry.get("tokens") or [])
    enabled = bool(entry.get("enabled", False))
    hold_until_auth = bool(entry.get("hold_until_authorized", channel_key != "main"))
    resolved_tok = _resolve_existing_token(tokens, eff_base)

    is_ready = bool(enabled and ch_id and resolved_tok)
    if not is_ready:
        if not enabled or not ch_id:
            ready_reason = f"channel_{channel_key}_awaiting_oauth_binding"
        elif not resolved_tok:
            ready_reason = f"channel_{channel_key}_token_missing"
        else:
            ready_reason = f"channel_{channel_key}_not_ready"
    else:
        ready_reason = "ready"

    return {
        "channel_key": channel_key,
        "name": ch_name,
        "channel_id": ch_id,
        "tokens": tokens,
        "enabled": enabled,
        "hold_until_authorized": hold_until_auth,
        "is_ready": is_ready,
        "resolved_token_path": resolved_tok,
        "is_short": bool(is_short),
        "reason": reason,
        "ready_reason": ready_reason,
        "default_no_commentary": bool(entry.get("default_no_commentary", True)),
    }


def is_channel_ready_for_upload(
    channel_key: str,
    config_path: Optional[str] = None,
    base_dir: Optional[str] = None,
) -> Tuple[bool, str]:
    """Returns `(True, 'ready')` only when the specified channel is enabled, bound, and has a token on disk."""
    eff_base = base_dir or BASE_DIR
    cfg = load_channels_config(config_path=config_path)
    entry = (cfg.get("channels") or {}).get(channel_key)
    if not isinstance(entry, dict):
        return False, f"unknown_channel_{channel_key}"
    enabled = bool(entry.get("enabled", False))
    ch_id = str(entry.get("channel_id") or "").strip()
    tok = _resolve_existing_token(list(entry.get("tokens") or []), eff_base)
    if not enabled:
        return False, f"channel_{channel_key}_disabled"
    if not ch_id:
        return False, f"channel_{channel_key}_missing_channel_id"
    if not tok:
        return False, f"channel_{channel_key}_missing_token"
    return True, "ready"


def bind_channel_metadata(
    channel_key: str,
    channel_id: str,
    channel_name: str,
    token_filename: Optional[str] = None,
    config_path: Optional[str] = None,
) -> dict:
    """Atomically binds a newly authorized YouTube channel ID & name in `config/channels.json`."""
    cfg_p = config_path or DEFAULT_CHANNELS_CONFIG_PATH
    cfg = load_channels_config(config_path=cfg_p)
    channels = cfg.setdefault("channels", {})
    entry = dict(channels.get(channel_key) or {})
    entry["name"] = str(channel_name or entry.get("name") or channel_key).strip()
    entry["channel_id"] = str(channel_id or "").strip()
    if token_filename:
        tok_list = [str(token_filename)] + [
            t for t in (entry.get("tokens") or []) if str(t) != str(token_filename)
        ]
        entry["tokens"] = tok_list
    entry["enabled"] = bool(entry["channel_id"])
    entry["hold_until_authorized"] = False
    channels[channel_key] = entry

    os.makedirs(os.path.dirname(os.path.abspath(cfg_p)), exist_ok=True)
    tmp_p = f"{cfg_p}.tmp.{os.getpid()}"
    with open(tmp_p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp_p, cfg_p)
    return entry
