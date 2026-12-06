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
DEFAULT_CHANNEL_PLAYLISTS_PATH = os.path.join(BASE_DIR, "config", "channel_playlists_by_channel.json")
SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"

# 3-GCP-Project Split + Cross-Project Spillover Order:
# P1 (client_secret.json) -> primary owner: main
# P2 (client_secret_secondary.json) -> primary owner: ambience
# P3 (client_secret_3.json) -> primary owner: mobile
CHANNEL_PRIMARY_TOKENS = {
    "main": "token.json",
    "ambience": "token_ambience_secondary.json",
    "mobile": "token_mobile_3.json",
}

CHANNEL_CANONICAL_TOKEN_ORDER = {
    "main": ["token.json", "token_secondary.json", "token_3.json"],
    "ambience": ["token_ambience_secondary.json", "token_ambience_3.json", "token_ambience.json"],
    "mobile": ["token_mobile_3.json", "token_mobile_secondary.json", "token_mobile.json"],
}

PROJECT_PRIMARY_OWNER_MAP = {
    "client_secret.json": "main",
    "client_secret_secondary.json": "ambience",
    "client_secret_3.json": "mobile",
}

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
                "tokens": ["token_ambience_secondary.json", "token_ambience_3.json", "token_ambience.json"],
                "enabled": False,
                "hold_until_authorized": True,
                "default_no_commentary": True,
            },
            "mobile": {
                "name": "The Silent Mobile Archive",
                "channel_id": None,
                "tokens": ["token_mobile_3.json", "token_mobile_secondary.json", "token_mobile.json"],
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


def get_channel_token_candidates(channel_key: str = "main", config_path: Optional[str] = None, base_dir: Optional[str] = None) -> list:
    """Returns ordered existing OAuth token filenames for a target channel (`main`, `mobile`, `ambience`)."""
    eff_base = base_dir or BASE_DIR
    ch_norm = channel_key or "main"
    cfg = load_channels_config(config_path=config_path)
    ch_cfg = (cfg.get("channels") or {}).get(ch_norm) or {}
    canonical = CHANNEL_CANONICAL_TOKEN_ORDER.get(ch_norm, [])
    raw_tokens = list(ch_cfg.get("tokens") or ch_cfg.get("token_files") or (["token.json"] if ch_norm == "main" else []))
    for ct in canonical:
        if ct not in raw_tokens:
            raw_tokens.append(ct)
    found = []
    for tok_name in raw_tokens:
        t_str = str(tok_name or "").strip()
        if not t_str or t_str in found:
            continue
        t_path = t_str if os.path.isabs(t_str) else os.path.join(eff_base, t_str)
        if os.path.exists(t_path) and os.path.isfile(t_path):
            found.append(t_str)
    if not found and ch_norm == "main":
        found = ["token.json"]
    return found


def get_token_primary_owner(token_name: str, base_dir: Optional[str] = None) -> Optional[str]:
    """
    Returns which channel (`main`, `ambience`, `mobile`) is the designated primary owner
    of the GCP OAuth project behind `token_name`, so spillover logic preserves a fair-share reserve.
    """
    eff_base = base_dir or BASE_DIR
    t_base = os.path.basename(str(token_name or "").strip())
    if not t_base:
        return None
    # Fast filename suffix convention
    if "_secondary" in t_base:
        return "ambience"
    if "_3" in t_base:
        return "mobile"
    if t_base in ("token.json", "token_ambience.json", "token_mobile.json"):
        return "main"
    # Fallback: match client_id against client_secret*.json
    tok_p = os.path.join(eff_base, t_base)
    if os.path.exists(tok_p):
        try:
            tok_cid = str((json.load(open(tok_p, "r", encoding="utf-8")) or {}).get("client_id") or "").strip()
            if tok_cid:
                for sec_fn, owner_ch in PROJECT_PRIMARY_OWNER_MAP.items():
                    sec_p = os.path.join(eff_base, sec_fn)
                    if os.path.exists(sec_p):
                        sec_d = json.load(open(sec_p, "r", encoding="utf-8")) or {}
                        inner = sec_d.get("installed") or sec_d.get("web") or sec_d
                        if str(inner.get("client_id") or "").strip() == tok_cid:
                            return owner_ch
        except Exception:
            pass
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
        tok_s = str(token_filename)
        existing_list = [str(t) for t in (entry.get("tokens") or []) if str(t) != tok_s]
        canon = CHANNEL_CANONICAL_TOKEN_ORDER.get(channel_key, [])
        if canon:
            merged = list(canon)
            for t in [tok_s] + existing_list:
                if t not in merged:
                    merged.append(t)
            entry["tokens"] = merged
        else:
            entry["tokens"] = [tok_s] + existing_list
    entry["enabled"] = bool(entry["channel_id"])
    entry["hold_until_authorized"] = False
    channels[channel_key] = entry

    os.makedirs(os.path.dirname(os.path.abspath(cfg_p)), exist_ok=True)
    tmp_p = f"{cfg_p}.tmp.{os.getpid()}"
    with open(tmp_p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp_p, cfg_p)
    return entry


def load_channel_playlists(playlists_path: Optional[str] = None) -> dict:
    """Loads per-channel playlist mappings from `config/channel_playlists_by_channel.json`."""
    p_path = playlists_path or DEFAULT_CHANNEL_PLAYLISTS_PATH
    if not os.path.exists(p_path):
        return {"mobile": {}, "ambience": {}}
    try:
        with open(p_path, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        if not isinstance(data, dict):
            return {"mobile": {}, "ambience": {}}
        return data
    except Exception:
        return {"mobile": {}, "ambience": {}}


def save_channel_playlist_id(
    channel_key: str,
    game_key: str,
    playlist_id: str,
    playlists_path: Optional[str] = None,
) -> dict:
    """Atomically stores a per-channel playlist ID in `config/channel_playlists_by_channel.json`."""
    p_path = playlists_path or DEFAULT_CHANNEL_PLAYLISTS_PATH
    data = load_channel_playlists(playlists_path=p_path)
    ch_map = dict(data.get(channel_key) or {})
    g_norm = str(game_key or "").strip().lower()
    if g_norm and playlist_id:
        ch_map[g_norm] = str(playlist_id).strip()
    data[channel_key] = ch_map
    os.makedirs(os.path.dirname(os.path.abspath(p_path)), exist_ok=True)
    tmp_p = f"{p_path}.tmp.{os.getpid()}"
    with open(tmp_p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_p, p_path)
    return data


def get_channel_playlist_id(
    channel_key: str,
    game_title: str = "",
    highlight_category: Optional[str] = None,
    playlists_path: Optional[str] = None,
    base_dir: Optional[str] = None,
) -> str:
    """
    Returns the playlist ID for `(channel_key, game_title)` without cross-contaminating
    non-main channels with main-channel playlist IDs.
    """
    eff_base = base_dir or BASE_DIR
    g_low = str(game_title or "").strip().lower()
    cat_low = str(highlight_category or "").strip().lower()

    if channel_key == "main":
        reg_p = os.path.join(eff_base, "channel_playlists.json")
        if os.path.exists(reg_p):
            try:
                dyn = json.load(open(reg_p, "r", encoding="utf-8")) or {}
                if g_low in dyn and dyn[g_low]:
                    return str(dyn[g_low])
                for k in sorted(dyn.keys(), key=len, reverse=True):
                    if k and k in g_low and dyn[k]:
                        return str(dyn[k])
            except Exception:
                pass
        return ""

    by_ch = load_channel_playlists(playlists_path=playlists_path)
    ch_map = by_ch.get(channel_key) or {}
    if not isinstance(ch_map, dict) or not ch_map:
        return ""

    if "afk journey" in g_low and cat_low:
        if cat_low in ("dream_realm", "primal_lord", "boss") and ch_map.get("afk journey dream realm"):
            return str(ch_map["afk journey dream realm"])
        if cat_low in ("dura_trials", "legend_trial", "phantimal_stage", "afk_stage") and ch_map.get("afk journey trials"):
            return str(ch_map["afk journey trials"])

    if g_low in ch_map and ch_map[g_low]:
        return str(ch_map[g_low])
    for k in sorted(ch_map.keys(), key=len, reverse=True):
        if k and k != "default" and k in g_low and ch_map[k]:
            return str(ch_map[k])
    return str(ch_map.get("default") or "")


def get_channel_branding_info(
    channel_key: str,
    config_path: Optional[str] = None,
) -> dict:
    """Returns canonical display name, channel URL, handle/label, and subscribe URL for a channel."""
    cfg = load_channels_config(config_path=config_path)
    ent = (cfg.get("channels") or {}).get(channel_key) or {}
    ch_id = str(ent.get("channel_id") or "").strip()
    name = str(ent.get("name") or "The Silent Game Archive").strip()
    handle = str(ent.get("handle") or ("@thesilentgamearchive" if channel_key == "main" else "")).strip()
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"

    if channel_key == "main":
        eff_id = ch_id or SILENT_ARCHIVE_CHANNEL_ID
        eff_handle = handle or "@thesilentgamearchive"
        ch_url = f"https://www.youtube.com/{eff_handle}"
        return {
            "channel_key": "main",
            "name": name,
            "channel_id": eff_id,
            "handle": eff_handle,
            "channel_url": ch_url,
            "subscribe_url": f"{ch_url}?sub_confirmation=1",
            "handle_or_name": eff_handle,
        }

    ch_url = f"https://www.youtube.com/{handle}" if handle else (
        f"https://www.youtube.com/channel/{ch_id}" if ch_id else "https://www.youtube.com"
    )
    return {
        "channel_key": channel_key,
        "name": name,
        "channel_id": ch_id,
        "handle": handle,
        "channel_url": ch_url,
        "subscribe_url": f"{ch_url}?sub_confirmation=1",
        "handle_or_name": handle or name,
    }
