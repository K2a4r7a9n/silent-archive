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


def discover_all_channel_tokens(base_dir=None, only_valid=True):
    """Unions `main` tokens with all channel tokens configured in `config/channels.json`."""
    bdir = base_dir or BASE_DIR
    ordered = list(discover_token_files(base_dir=bdir, only_valid=False))
    try:
        from channel_router import CHANNEL_CANONICAL_TOKEN_ORDER, load_channels_config
        cfg = load_channels_config(config_path=os.path.join(bdir, "config", "channels.json"))
        for ch_k, ch_d in (cfg.get("channels") or {}).items():
            for tn in list(ch_d.get("tokens") or []) + list(CHANNEL_CANONICAL_TOKEN_ORDER.get(ch_k, [])):
                t_b = os.path.basename(str(tn or "").strip())
                if t_b and t_b not in ordered and os.path.exists(os.path.join(bdir, t_b)):
                    ordered.append(t_b)
    except Exception:
        pass
    for p in sorted(glob.glob(os.path.join(bdir, "token_*.json"))):
        bn = os.path.basename(p)
        if bn not in ordered:
            ordered.append(bn)
    if not only_valid:
        return ordered
    usable = [tn for tn in ordered if _is_token_usable(os.path.join(bdir, tn))]
    return usable or ordered


def _get_token_client_id(token_name, base_dir=None):
    bdir = base_dir or BASE_DIR
    t_path = token_name if os.path.isabs(str(token_name or "")) else os.path.join(bdir, str(token_name or ""))
    if os.path.exists(t_path):
        try:
            with open(t_path) as f:
                return json.load(f).get("client_id") or os.path.basename(t_path)
        except Exception:
            pass
    return token_name


class QuotaLedger:
    def __init__(self, ledger_file=None, base_dir=None):
        self.ledger_file = ledger_file or LEDGER_FILE
        self.base_dir = base_dir or (os.path.dirname(os.path.abspath(self.ledger_file)) if ledger_file else BASE_DIR)
        self.data = self._load()

    def _load(self):
        today_pt = datetime.now(PACIFIC_TZ).strftime("%Y-%m-%d")
        discovered = discover_all_channel_tokens(base_dir=self.base_dir)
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
        # Inherit exact shared-project quota if a new token for an already-used client_id is added mid-day
        cid_state = {}
        for existing_tn, existing_d in tokens_dict.items():
            if not isinstance(existing_d, dict):
                continue
            cid = _get_token_client_id(existing_tn, base_dir=self.base_dir)
            if cid and (cid not in cid_state or int(existing_d.get("units_used", 0) or 0) > int(cid_state[cid].get("units_used", 0) or 0)):
                cid_state[cid] = existing_d

        for t_name in discovered:
            if t_name not in tokens_dict:
                cid = _get_token_client_id(t_name, base_dir=self.base_dir)
                sib = cid_state.get(cid)
                if sib:
                    tokens_dict[t_name] = {
                        "units_used": int(sib.get("units_used", 0) or 0),
                        "remaining": int(sib.get("remaining", DAILY_QUOTA_LIMIT)),
                        "operations": list(sib.get("operations") or []),
                        **({"upload_exhausted": True} if sib.get("upload_exhausted") else {}),
                    }
                else:
                    tokens_dict[t_name] = {"units_used": 0, "remaining": DAILY_QUOTA_LIMIT, "operations": []}
        return content

    def _save(self):
        with open(self.ledger_file, "w") as f:
            json.dump(self.data, f, indent=2)

    def _matching_tokens(self, token_name):
        target_cid = _get_token_client_id(token_name, base_dir=self.base_dir)
        matching_tokens = {token_name}
        for candidate in discover_all_channel_tokens(base_dir=self.base_dir, only_valid=False):
            if _get_token_client_id(candidate, base_dir=self.base_dir) == target_cid:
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

    def _channel_has_pending_uploads(self, owner_ch: str) -> bool:
        """Checks whether `owner_ch` currently has unuploaded ready packages or queued Shorts."""
        from channel_router import resolve_target_channel
        qdir = os.path.join(self.base_dir, "upload_queue")
        if os.path.exists(qdir):
            for qf in os.listdir(qdir):
                if qf.startswith("package_") and qf.endswith(".json"):
                    try:
                        qd = json.load(open(os.path.join(qdir, qf)))
                        if qd.get("status") == "ready_for_upload" and not qd.get("youtube_video_id"):
                            ch_k = qd.get("target_channel_key") or resolve_target_channel(
                                game_title=qd.get("game_title", ""),
                                is_ambiance=bool(qd.get("is_ambiance")),
                                filename=qf,
                            ).get("channel_key", "main")
                            if ch_k == owner_ch:
                                return True
                    except Exception:
                        pass
        s_path = os.path.join(self.base_dir, "shorts_schedule.json")
        if os.path.exists(s_path):
            try:
                sd = json.load(open(s_path))
                for sh in sd.get("scheduled_shorts", []):
                    if sh.get("status") == "ready_for_upload" and not sh.get("video_id"):
                        sh_ch = sh.get("target_channel_key") or resolve_target_channel(
                            game_title=sh.get("game", ""),
                            is_short=True,
                            filename=sh.get("file", ""),
                        ).get("channel_key", "main")
                        if sh_ch == owner_ch:
                            return True
            except Exception:
                pass
        return False

    def select_token_for_channel(
        self,
        channel_key: str = "main",
        operation: str = "upload",
        min_units: int = None,
        preferred_token: str = None,
        owner_has_pending_fn=None,
        config_path: str = None,
    ) -> tuple:
        """
        Primary-first + Smart Spillover OAuth token selector for (`main`, `ambience`, `mobile`):
        - Pass 1: Picks `channel_key`'s own dedicated primary GCP project first (zero reserve hold).
        - Pass 2: If its primary project is exhausted/low, dips into other GCP projects' spare quota
          while preserving a `1,650`-unit upload reserve for any primary owner that currently has pending uploads.
        Returns `(token_filename_or_None, remaining_units)`.
        """
        from channel_router import get_channel_token_candidates, get_token_primary_owner

        ch_norm = str(channel_key or "main").strip().lower() or "main"
        min_upload = OPERATION_COSTS["upload"] + THUMBNAIL_RESERVE_UNITS  # 1650
        needed = int(min_units) if min_units is not None else (min_upload if operation == "upload" else OPERATION_COSTS.get(operation, 1))
        candidates = get_channel_token_candidates(ch_norm, config_path=config_path, base_dir=self.base_dir)
        valid_candidates = [t for t in candidates if _is_token_usable(os.path.join(self.base_dir, t))]
        if not valid_candidates:
            valid_candidates = list(candidates)
        if preferred_token and preferred_token in valid_candidates:
            valid_candidates = [preferred_token] + [t for t in valid_candidates if t != preferred_token]

        def _rem_for(t_name: str) -> int:
            entry = self.data.get("tokens", {}).get(t_name)
            if isinstance(entry, dict) and "remaining" in entry:
                return int(entry["remaining"])
            # Inherit from sibling sharing the same client_id if present
            cid = _get_token_client_id(t_name, base_dir=self.base_dir)
            for sib_t, sib_d in (self.data.get("tokens") or {}).items():
                if isinstance(sib_d, dict) and _get_token_client_id(sib_t, base_dir=self.base_dir) == cid:
                    return int(sib_d.get("remaining", DAILY_QUOTA_LIMIT))
            return DAILY_QUOTA_LIMIT

        # Partition into own-primary vs spillover candidates
        own_primary = []
        spillover = []
        for t in valid_candidates:
            owner_ch = get_token_primary_owner(t, base_dir=self.base_dir)
            if owner_ch == ch_norm or (len(valid_candidates) == 1 and owner_ch is None):
                own_primary.append(t)
            else:
                spillover.append((t, owner_ch))

        # Pass 1: Own primary GCP project first
        best_rem = 0
        for t in own_primary:
            rem = _rem_for(t)
            best_rem = max(best_rem, rem)
            if operation == "upload" and self._is_upload_exhausted(t):
                continue
            if rem >= needed:
                return t, rem

        # Pass 2: Spillover into other GCP projects while protecting 1,650 units if owner has queued work
        pending_check = owner_has_pending_fn or self._channel_has_pending_uploads
        for t, owner_ch in spillover:
            rem = _rem_for(t)
            best_rem = max(best_rem, rem)
            if operation == "upload" and self._is_upload_exhausted(t):
                continue
            reserve = 0
            if owner_ch and owner_ch != ch_norm and operation == "upload":
                try:
                    if pending_check(owner_ch):
                        reserve = min_upload
                except Exception:
                    reserve = 0
            if rem - needed >= reserve:
                return t, rem

        return None, best_rem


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
