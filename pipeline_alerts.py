#!/opt/homebrew/bin/python3.11
"""Zero-cost Pipeline Alert Notifier ($0/mo — no Zapier/SaaS required).

Dispatches alerts across free channels:
  1. macOS Notification Center (`osascript`), enabled by default (`ENABLE_MACOS_ALERTS=1`).
  2. Discord Webhook (`DISCORD_WEBHOOK_URL` in `.env` / environment), optional.
  3. Telegram Bot (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` in `.env` / env), optional.
  4. Always appends structured JSONL event logs to `logs/pipeline_alerts.jsonl`.
"""

import json
import os
import subprocess
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ALERTS_LOG_PATH = os.path.join(BASE_DIR, "logs", "pipeline_alerts.jsonl")

_LEVEL_COLORS = {
    "info": 0x3B82F6,
    "success": 0x22C55E,
    "warning": 0xF59E0B,
    "error": 0xEF4444,
}


def _load_env_map() -> Dict[str, str]:
    env_map = {}
    env_p = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_p):
        try:
            for line in open(env_p, "r", encoding="utf-8"):
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                env_map[k.strip()] = v.strip().strip('"').strip("'")
        except Exception:
            pass
    return env_map


def _get_cfg(key: str, default: str = "", env_file_map: Optional[Dict[str, str]] = None) -> str:
    if os.environ.get(key):
        return str(os.environ[key]).strip()
    if env_file_map and env_file_map.get(key):
        return str(env_file_map[key]).strip()
    return default


def send_pipeline_alert(
    event_type: str,
    title: str,
    message: str,
    level: str = "info",
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Send an instant pipeline alert via free channels and record it in logs/pipeline_alerts.jsonl."""
    env_map = _load_env_map()
    lvl = str(level or "info").lower()
    color = _LEVEL_COLORS.get(lvl, _LEVEL_COLORS["info"])
    ts_utc = datetime.now(timezone.utc).isoformat()
    deliveries: Dict[str, Any] = {}

    # 1. macOS Notification Center (local native, $0/mo)
    mac_enabled = _get_cfg("ENABLE_MACOS_ALERTS", "1", env_map).lower() in ("1", "true", "yes")
    if mac_enabled:
        try:
            safe_title = f"Silent Archive: {title}".replace("\\", "\\\\").replace('"', '\\"')[:120]
            safe_msg = str(message or "").replace("\\", "\\\\").replace('"', '\\"')[:220]
            script = f'display notification "{safe_msg}" with title "{safe_title}"'
            r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=4)
            deliveries["macos"] = {"ok": r.returncode == 0}
        except Exception as exc:
            deliveries["macos"] = {"ok": False, "error": str(exc)}

    # 2. Discord Webhook ($0/mo if configured)
    discord_url = _get_cfg("DISCORD_WEBHOOK_URL", "", env_map)
    if discord_url:
        try:
            payload = {
                "embeds": [
                    {
                        "title": f"[{lvl.upper()}] {title}"[:250],
                        "description": str(message or "")[:2000],
                        "color": color,
                        "footer": {"text": f"event={event_type} | {ts_utc}"},
                    }
                ]
            }
            req = urllib.request.Request(
                discord_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "SilentArchiveNotifier/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                deliveries["discord"] = {"ok": 200 <= resp.status < 300, "status": resp.status}
        except Exception as exc:
            deliveries["discord"] = {"ok": False, "error": str(exc)}

    # 3. Telegram Bot ($0/mo if configured)
    tg_token = _get_cfg("TELEGRAM_BOT_TOKEN", "", env_map)
    tg_chat = _get_cfg("TELEGRAM_CHAT_ID", "", env_map)
    if tg_token and tg_chat:
        try:
            url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            payload = {"chat_id": tg_chat, "text": f"[{lvl.upper()}] {title}\n\n{message}"[:4000]}
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                deliveries["telegram"] = {"ok": 200 <= resp.status < 300, "status": resp.status}
        except Exception as exc:
            deliveries["telegram"] = {"ok": False, "error": str(exc)}

    record = {
        "timestamp_utc": ts_utc,
        "event_type": event_type,
        "level": lvl,
        "title": title,
        "message": message,
        "details": details or {},
        "deliveries": deliveries,
    }
    os.makedirs(os.path.dirname(ALERTS_LOG_PATH), exist_ok=True)
    with open(ALERTS_LOG_PATH, "a", encoding="utf-8") as af:
        af.write(json.dumps(record, default=str) + "\n")

    return record
