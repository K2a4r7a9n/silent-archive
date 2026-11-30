#!/usr/bin/env python3
"""
Silent Archive YouTube Quota Ledger & Dynamic N-Project Token Router (v2.0)
===========================================================================
Manages YouTube Data API quota units (10,000 units/day per GCP project):
1. Dynamically discovers ALL `token*.json` files (`token.json`, `token_secondary.json`, `token_3.json`, ...).
2. Auto-resets daily at Midnight Pacific Time (`America/Los_Angeles`).
3. Maximizes upload throughput to up to 6 long-form videos per 10,000-unit token (`1,650` units/video)
   and routes stranded remainder quota (`450 <= remaining < 1,650`) to deferred `.vtt` captions & playlists.
"""

import os
import glob
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LEDGER_FILE = os.path.join(BASE_DIR, "quota_ledger.json")
TOKEN_HEALTH_FILE = os.path.join(BASE_DIR, "logs", ".oauth_token_health.json")
PACIFIC_TZ = ZoneInfo("America/Los_Angeles")
_TOKEN_HEALTH_MEM = {}

OPERATION_COSTS = {
    "upload": 1600,
    "upload_caption": 400,
    "delete": 50,
    "delete_video": 50,
    "set_thumbnail": 50,
    "add_comment": 50,
    "update_comment": 50,
    "add_to_playlist": 50,
    "update_video": 50,
    "list": 1,
    "search": 100,
}

DAILY_QUOTA_LIMIT = 10000
# Reserve exactly 50 units so every 1,600-unit upload can ALWAYS apply its 50-unit custom thumbnail (6 * 1650 = 9900 <= 10000)
THUMBNAIL_RESERVE_UNITS = 50


def _load_token_health_disk():
    if os.path.exists(TOKEN_HEALTH_FILE):
        try:
            with open(TOKEN_HEALTH_FILE, "r") as hf:
                d = json.load(hf)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _save_token_health_disk(data):
    try:
        os.makedirs(os.path.dirname(TOKEN_HEALTH_FILE), exist_ok=True)
        tmp_p = f"{TOKEN_HEALTH_FILE}.tmp.{os.getpid()}"
        with open(tmp_p, "w") as hf:
            json.dump(data, hf, indent=2)
        os.replace(tmp_p, TOKEN_HEALTH_FILE)
    except Exception:
        pass


def _is_token_usable(token_path):
    """
    Validates OAuth credentials once per file mtime (persisted in logs/.oauth_token_health.json)
    so 7-day Testing `invalid_grant` tokens are bypassed immediately without log/API spam until re-authed.
    """
    if not token_path or not os.path.exists(token_path):
        return False
    tname = os.path.basename(token_path)
    try:
        mtime = round(os.path.getmtime(token_path), 2)
    except Exception:
        return False

    now_ts = time.time()
    mem_hit = _TOKEN_HEALTH_MEM.get(token_path)
    if mem_hit and mem_hit[0] == mtime:
        # Permanent cached result (until mtime changes) or short 60s transient cache
        if mem_hit[3] or (now_ts - mem_hit[2]) < 60.0:
            return bool(mem_hit[1])

    disk_health = _load_token_health_disk()
    d_entry = disk_health.get(tname)
    if isinstance(d_entry, dict) and d_entry.get("mtime") == mtime:
        usable = bool(d_entry.get("usable", False))
        _TOKEN_HEALTH_MEM[token_path] = (mtime, usable, now_ts, True)
        return usable

    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        creds = Credentials.from_authorized_user_file(token_path)
        if not creds:
            raise ValueError("Empty credentials")
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            try:
                tmp_tp = f"{token_path}.tmp.{os.getpid()}"
                with open(tmp_tp, "w") as tf_out:
                    tf_out.write(creds.to_json())
                os.replace(tmp_tp, token_path)
                mtime = round(os.path.getmtime(token_path), 2)
            except Exception:
                pass
        usable = bool(creds.valid or (not creds.expired))
        disk_health[tname] = {"mtime": mtime, "usable": usable, "checked_at": datetime.now(PACIFIC_TZ).isoformat()}
        _save_token_health_disk(disk_health)
        _TOKEN_HEALTH_MEM[token_path] = (mtime, usable, now_ts, True)
        return usable
    except Exception as e:
        err_l = str(e).lower()
        is_perm = any(k in err_l for k in ("invalid_grant", "expired", "revoked", "unauthorized", "invalid_client", "json", "valueerror"))
        if is_perm:
            disk_health[tname] = {
                "mtime": mtime,
                "usable": False,
                "error": str(e)[:200],
                "checked_at": datetime.now(PACIFIC_TZ).isoformat(),
            }
            _save_token_health_disk(disk_health)
        _TOKEN_HEALTH_MEM[token_path] = (mtime, False, now_ts, is_perm)
        return False


def discover_all_token_files(base_dir=None):
    """Returns all configured Silent Archive OAuth token filenames regardless of refresh health."""
    return discover_token_files(base_dir=base_dir, only_valid=False)


def discover_token_files(base_dir=None, only_valid=True):
    """Discovers Silent Archive YouTube OAuth token files (filtering out expired/revoked tokens when only_valid=True)."""
    import re
    bdir = base_dir or BASE_DIR
    ordered = []
    for preferred in ("token.json", "token_secondary.json"):
        p = os.path.join(bdir, preferred)
        if os.path.exists(p):
            ordered.append(preferred)
    for p in sorted(glob.glob(os.path.join(bdir, "token_*.json"))):
        bn = os.path.basename(p)
        if bn in ordered:
            continue
        if re.match(r"^token_(?:tertiary|\d+)\.json$", bn, re.I):
            ordered.append(bn)
    if not ordered:
        ordered = ["token.json", "token_secondary.json"]
    if not only_valid:
        return ordered
    usable_list = [tn for tn in ordered if _is_token_usable(os.path.join(bdir, tn))]
    if usable_list:
        return usable_list
    return [ordered[0]] if ordered else ["token.json"]


def _get_token_client_id(token_name):
    t_path = os.path.join(BASE_DIR, token_name)
    if os.path.exists(t_path):
        try:
            with open(t_path) as f:
                return json.load(f).get("client_id") or token_name
        except Exception:
            pass
    return token_name


class QuotaLedger:
    def __init__(self, ledger_file=None):
        self.ledger_file = ledger_file or LEDGER_FILE
        self.data = self._load()

    def _load(self):
        today_pt = datetime.now(PACIFIC_TZ).strftime("%Y-%m-%d")
        discovered = discover_token_files()
        content = None
        if os.path.exists(self.ledger_file):
            try:
                with open(self.ledger_file) as f:
                    loaded = json.load(f)
                    if loaded.get("date_pt") == today_pt:
                        content = loaded
            except Exception:
                content = None

        if not content:
            content = {"date_pt": today_pt, "tokens": {}}

        tokens_dict = content.setdefault("tokens", {})
        for t_name in discovered:
            tokens_dict.setdefault(
                t_name,
                {"units_used": 0, "remaining": DAILY_QUOTA_LIMIT, "operations": []},
            )
        return content

    def _save(self):
        with open(self.ledger_file, "w") as f:
            json.dump(self.data, f, indent=2)

    def _matching_tokens(self, token_name):
        target_cid = _get_token_client_id(token_name)
        matching_tokens = {token_name}
        for candidate in discover_token_files():
            if _get_token_client_id(candidate) == target_cid:
                matching_tokens.add(candidate)
        return matching_tokens

    def _is_upload_exhausted(self, token_name):
        return bool(self.data.get("tokens", {}).get(token_name, {}).get("upload_exhausted", False))

    def mark_upload_exhausted(self, token_name, reason=""):
        matching_tokens = self._matching_tokens(token_name)
        for t_name in matching_tokens:
            tok_data = self.data["tokens"].setdefault(
                t_name,
                {"units_used": 0, "remaining": DAILY_QUOTA_LIMIT, "operations": []},
            )
            tok_data["upload_exhausted"] = True
            if reason:
                tok_data["upload_exhausted_reason"] = str(reason)[:200]
        self._save()

    def mark_quota_exhausted(self, token_name, reason=""):
        matching_tokens = self._matching_tokens(token_name)
        for t_name in matching_tokens:
            tok_data = self.data["tokens"].setdefault(
                t_name,
                {"units_used": 0, "remaining": DAILY_QUOTA_LIMIT, "operations": []},
            )
            tok_data["units_used"] = DAILY_QUOTA_LIMIT
            tok_data["remaining"] = 0
            tok_data["upload_exhausted"] = True
            if reason:
                tok_data["quota_exhausted_reason"] = str(reason)[:200]
        self._save()

    def record_usage(self, token_name, operation):
        cost = OPERATION_COSTS.get(operation, 1)
        now_iso = datetime.now(PACIFIC_TZ).isoformat()

        # Deduct across any token files that share the exact same GCP OAuth client_id
        matching_tokens = self._matching_tokens(token_name)

        rem = DAILY_QUOTA_LIMIT
        for t_name in matching_tokens:
            tok_data = self.data["tokens"].setdefault(
                t_name,
                {"units_used": 0, "remaining": DAILY_QUOTA_LIMIT, "operations": []},
            )
            tok_data["units_used"] += cost
            tok_data["remaining"] = max(0, DAILY_QUOTA_LIMIT - tok_data["units_used"])
            tok_data["operations"].append(
                {
                    "operation": operation,
                    "cost": cost,
                    "timestamp": now_iso,
                    "via_token": token_name,
                }
            )
            rem = tok_data["remaining"]

        self._save()
        shared_note = " (shared GCP client_id)" if len(matching_tokens) > 1 else ""
        print(
            f"📊 [QUOTA LEDGER] Recorded {cost} units on {token_name}{shared_note}. "
            f"Remaining: {rem}/{DAILY_QUOTA_LIMIT}"
        )
        return rem

    def get_all_remaining(self):
        """Returns {token_name: remaining_units} across all discovered tokens."""
        return {
            t: self.data.get("tokens", {}).get(t, {}).get("remaining", DAILY_QUOTA_LIMIT)
            for t in discover_token_files()
        }

    def can_afford(self, token_name, operation="list") -> bool:
        """Returns True if `token_name` has enough remaining quota units for `operation`."""
        if operation == "upload" and self._is_upload_exhausted(token_name):
            return False
        cost = OPERATION_COSTS.get(operation, 1)
        tok_entry = self.data.get("tokens", {}).get(token_name)
        if not isinstance(tok_entry, dict):
            return False
        rem = int(tok_entry.get("remaining", DAILY_QUOTA_LIMIT))
        return rem >= cost

    def get_best_token(self, operation="read"):
        """
        - For 'upload': picks the first token with >= 1650 units (upload 1600 + thumbnail 50)
          that is not marked upload_exhausted.
        - For 'stranded_caption': picks a token with 450 <= remaining < 1650 (uses leftover units that cannot fit a video!).
        - For 'read' / lightweight ops: prefers a token that already has < 1650 units (>= 100) so full upload slots aren't chipped away.
        """
        rem_map = self.get_all_remaining()
        min_upload = OPERATION_COSTS["upload"] + THUMBNAIL_RESERVE_UNITS  # 1650

        if operation == "upload":
            for t_name, rem in rem_map.items():
                if rem >= min_upload and not self._is_upload_exhausted(t_name):
                    return t_name
            return None

        if operation == "stranded_caption":
            for t_name, rem in rem_map.items():
                if 450 <= rem < min_upload:
                    return t_name
            return None

        # Prefer stranded (< 1650 but >= 100) token for read/playlist/comment ops so 6-upload capacity stays intact!
        for t_name, rem in rem_map.items():
            if 100 <= rem < min_upload:
                return t_name
        for t_name, rem in rem_map.items():
            if rem >= 100:
                return t_name
        return next(iter(rem_map.keys()), "token.json")

    def select_token(self, operation="read", preferred_token=None):
        """
        Returns (token_name_or_None, remaining_units) for the given operation across all discovered tokens.
        """
        rem_map = self.get_all_remaining()
        min_upload = OPERATION_COSTS["upload"] + THUMBNAIL_RESERVE_UNITS  # 1650

        if operation == "upload":
            if (
                preferred_token
                and rem_map.get(preferred_token, 0) >= min_upload
                and not self._is_upload_exhausted(preferred_token)
            ):
                return preferred_token, rem_map[preferred_token]
            for t_name, rem in rem_map.items():
                if rem >= min_upload and not self._is_upload_exhausted(t_name):
                    return t_name, rem
            avail_rems = [rem for t_name, rem in rem_map.items() if not self._is_upload_exhausted(t_name)]
            best_rem = max(avail_rems) if avail_rems else 0
            return None, best_rem

        if operation == "stranded_caption":
            for t_name, rem in rem_map.items():
                if 450 <= rem < min_upload:
                    return t_name, rem
            return None, 0

        if operation == "upload_caption":
            for t_name, rem in rem_map.items():
                if rem >= 450:
                    return t_name, rem
            return None, 0

        chosen = self.get_best_token(operation=operation)
        return chosen, rem_map.get(chosen, 0) if chosen else 0


if __name__ == "__main__":
    ledger = QuotaLedger()
    print("\n" + "=" * 56)
    print("YOUTUBE API QUOTA LEDGER REPORT (DYNAMIC MULTI-PROJECT)")
    print("=" * 56)
    total_rem = 0
    for tok, d in ledger.data["tokens"].items():
        total_rem += d["remaining"]
        print(f"  {tok:24s}: {d['units_used']:6,} used | {d['remaining']:6,} remaining")
    print("-" * 56)
    print(f"  TOTAL REMAINING TODAY   : {total_rem:,} units (~{total_rem // 1650} video uploads)")
