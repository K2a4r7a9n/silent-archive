#!/usr/bin/env python3
"""
Silent Archive Autonomous CTR Watchdog & A/B Swapper v3.0
=========================================================
1. Computes a dynamic channel-median views/day baseline across recent public long-form
   uploads (clamped [floor, ceiling]) instead of relying solely on a static 1.5 views/day floor.
2. Evaluates past A/B swaps after >=72h to record `post_swap_views_per_day` and `velocity_lift_pct`.
3. Validates Variant B against Collector Poster standards (`1920x1080`, `<2MB`, `#F4F1EA` border,
   0% flat PIL text, `.meta.json` subtitle freshness) with zero extra Gemini vision API burn.
4. Respects `QuotaLedger` and `.yt_thumb_cooldown.json` — automatically routing rate-limited
   swaps into `upload_queue/pending_thumbnail_sync.json` instead of dropping them.
"""

import glob
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from googleapiclient.http import MediaFileUpload

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, "ctr_watchdog_state.json")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")

VELOCITY_SWAP_FLOOR = 1.5  # Minimum baseline floor (views/day)
VELOCITY_SWAP_CEILING = 12.0
MEDIAN_TRIGGER_RATIO = 0.55


def load_watchdog_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"swapped_videos": [], "last_check": None}


def save_watchdog_state(data):
    tmp_p = f"{STATE_FILE}.tmp.{os.getpid()}"
    with open(tmp_p, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_p, STATE_FILE)


def _norm_sub(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _extract_game_and_part(title: str):
    """
    Parses game title, part number, and episode subtitle from BOTH:
    - `Game - Part 14: Subtitle | ...`
    - `Game - Subtitle (Part 14) | ...`
    Returns `(game_title, part_num_or_None, subtitle)`.
    """
    raw = str(title or "").split(" | ")[0].strip()
    if " - " in raw:
        game_cand, rhs = raw.split(" - ", 1)
        game_cand = game_cand.strip()
        rhs = rhs.strip()
    else:
        game_cand, rhs = raw, ""

    m_paren = re.search(r"\(\s*Part\s*(\d+)\s*\)", rhs or raw, re.IGNORECASE)
    if m_paren:
        part_num = int(m_paren.group(1))
        sub = re.sub(r"\(\s*Part\s*\d+\s*\)", "", rhs, flags=re.IGNORECASE).strip(" :-")
        return game_cand, part_num, sub

    m_colon = re.search(r"\bPart\s*(\d+)\s*:\s*(.+)$", rhs or raw, re.IGNORECASE)
    if m_colon:
        part_num = int(m_colon.group(1))
        sub = re.sub(r"\([^)]+\)$", "", m_colon.group(2)).strip(" :-")
        return game_cand, part_num, sub

    m_any = re.search(r"\bPart\s*(\d+)\b", raw, re.IGNORECASE)
    if m_any:
        part_num = int(m_any.group(1))
        sub = re.sub(r"\bPart\s*\d+\b[:\-\s]*", "", rhs, flags=re.IGNORECASE).strip()
        return game_cand, part_num, sub

    return game_cand, None, rhs


def compute_dynamic_velocity_threshold(
    videos: list,
    now_utc: datetime,
    floor: float = VELOCITY_SWAP_FLOOR,
    ceiling: float = VELOCITY_SWAP_CEILING,
    ratio: float = MEDIAN_TRIGGER_RATIO,
) -> tuple:
    """
    Computes `(channel_median_views_per_day, effective_threshold)` from public long-form
    episodes live 1.5–30.0 days. Falls back cleanly to `(floor, floor)` on sparse data.
    """
    velocities = []
    for item in videos or []:
        snip = item.get("snippet", {})
        title = str(snip.get("title", ""))
        t_low = title.lower()
        if any(k in t_low for k in ("#shorts", "#short", "ambience", "ambiance")):
            continue
        pub_str = snip.get("publishedAt", "")
        if not pub_str:
            continue
        try:
            pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
            days_live = (now_utc - pub_dt).total_seconds() / 86400.0
        except Exception:
            continue
        if days_live < 1.5 or days_live > 30.0:
            continue
        views = int((item.get("statistics") or {}).get("viewCount", 0) or 0)
        velocities.append(views / max(1.0, days_live))

    if not velocities:
        return float(floor), float(floor)
    med = round(float(statistics.median(velocities)), 2)
    eff = round(max(float(floor), min(float(ceiling), med * float(ratio))), 2)
    return med, eff


def _variant_b_matches_subtitle(img_path: str, expected_subtitle: str) -> bool:
    if not expected_subtitle:
        return True
    meta_p = f"{img_path}.meta.json"
    if not os.path.exists(meta_p):
        return True
    try:
        with open(meta_p, "r") as mf:
            md = json.load(mf)
        recorded = _norm_sub(md.get("subtitle", ""))
        expected = _norm_sub(expected_subtitle)
        if recorded and expected and recorded != expected and expected not in recorded and recorded not in expected:
            return False
    except Exception:
        pass
    return True


def _locate_package_metadata(game_title: str, part_num: int):
    game_clean = re.sub(r"[^A-Za-z0-9]+", "_", game_title).strip("_")
    direct_path = os.path.join(QUEUE_DIR, f"package_{game_clean}_Part_{part_num}.json")
    if os.path.exists(direct_path):
        try:
            with open(direct_path, "r") as pf:
                return json.load(pf)
        except Exception:
            pass

    g_norm = re.sub(r"[^a-z0-9]", "", game_title.lower())
    pkg_files = (
        glob.glob(os.path.join(QUEUE_DIR, "package_*.json"))
        + glob.glob(os.path.join(QUEUE_DIR, "processed", "**", "package_*.json"), recursive=True)
    )
    for pf_path in pkg_files:
        try:
            with open(pf_path, "r") as pf:
                pd = json.load(pf)
            if not isinstance(pd, dict):
                continue
            pd_norm = re.sub(r"[^a-z0-9]", "", str(pd.get("game_title") or "").lower())
            pd_part = int(float(pd.get("part_num") or -1))
            if pd_norm == g_norm and pd_part == int(part_num):
                return pd
        except Exception:
            continue
    return None


def _find_variant_a_path(game_title: str, part_num: int, meta: dict | None = None) -> str | None:
    game_clean = game_title.replace(" ", "_").replace(":", "").replace("'", "")
    game_alnum = re.sub(r"[^A-Za-z0-9]+", "_", game_title).strip("_")
    cands = []
    if isinstance(meta, dict) and meta.get("thumbnail_path"):
        cands.append(meta["thumbnail_path"])
    for g_slug in (game_clean, game_alnum):
        cands.append(os.path.join(THUMB_DIR, f"thumb_{g_slug}_Part_{part_num}.jpg"))
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def _persist_distinct_variant_b_flag(game_title: str, part_num: int, var_b_path: str | None = None):
    for qf in glob.glob(os.path.join(QUEUE_DIR, "package_*.json")):
        try:
            with open(qf, "r", encoding="utf-8") as f:
                qd = json.load(f) or {}
            if _norm_sub(qd.get("game_title", "")) == _norm_sub(game_title) and int(float(qd.get("part_num") or -1)) == int(part_num):
                qd["variant_b_distinct_collector"] = True
                if var_b_path:
                    qd["thumbnail_variant_b_path"] = var_b_path
                tmp_q = f"{qf}.tmp.{os.getpid()}"
                with open(tmp_q, "w", encoding="utf-8") as fw:
                    json.dump(qd, fw, indent=2)
                os.replace(tmp_q, qf)
                break
        except Exception:
            continue


def find_or_build_variant_b(game_title, part_num, expected_subtitle: str = "", allow_generate: bool = False):
    """Locates or generates a genuinely distinct Variant B Watercolor Collector Poster (never cloned/cropped)."""
    from youtube_studio_auditor import is_valid_distinct_ab_pair

    game_clean = game_title.replace(" ", "_").replace(":", "").replace("'", "")
    game_alnum = re.sub(r"[^A-Za-z0-9]+", "_", game_title).strip("_")
    meta = _locate_package_metadata(game_title, part_num)
    var_a = _find_variant_a_path(game_title, part_num, meta=meta)
    eff_sub = expected_subtitle or (meta.get("dynamic_subtitle") if isinstance(meta, dict) else "") or ""

    candidates = [
        f"thumb_variant_B_{game_clean}_Part_{part_num}.jpg",
        f"thumb_variant_B_{game_alnum}_Part_{part_num}.jpg",
        f"thumb_{game_clean}_Part_{part_num}_variant_b.jpg",
        f"thumb_variant_B_{game_clean}_part_{part_num}.jpg",
    ]
    for c in candidates:
        p = os.path.join(THUMB_DIR, c)
        if os.path.exists(p) and _variant_b_matches_subtitle(p, eff_sub):
            ok_pair, reason = is_valid_distinct_ab_pair(var_a, p, pkg=meta or {"variant_b_distinct_collector": True})
            if ok_pair:
                return p
            print(f"🧹 [CTR WATCHDOG] Rejected non-distinct Variant B '{c}': {reason}")

    if allow_generate and meta:
        # Step 1 ($0.00): Prefer High-Contrast Native Gaming Showdown Variant B from crisp local keyframes
        try:
            from thumbnail_studio import compose_gaming_showdown_variant_b, save_optimal_jpeg
            kfs = [kf for kf in (meta.get("keyframes") or []) if isinstance(kf, dict) and kf.get("file_path") and os.path.exists(kf["file_path"])]
            kfs.sort(key=lambda x: -float(x.get("aesthetic_score") or 0.0))
            if kfs and var_a and os.path.exists(var_a):
                kf_cand = (kfs[1]["file_path"] if len(kfs) >= 2 else kfs[0]["file_path"])
                meta_sd = dict(meta)
                res_sd = compose_gaming_showdown_variant_b(kf_cand, meta_sd)
                t_out_sd = os.path.join(THUMB_DIR, f"thumb_variant_B_{game_clean}_Part_{part_num}.jpg")
                save_optimal_jpeg(res_sd, t_out_sd)
                with open(f"{t_out_sd}.meta.json", "w", encoding="utf-8") as mf_sd:
                    json.dump(
                        {
                            "game": game_title,
                            "part": str(part_num),
                            "subtitle": eff_sub,
                            "variant": "B",
                            "ab_showdown_mode": "watercolor_vs_gaming",
                            "distinct_collector_poster": True,
                        },
                        mf_sd,
                        indent=2,
                    )
                if os.path.exists(t_out_sd):
                    meta_sd["variant_b_distinct_collector"] = True
                    meta_sd["ab_showdown_mode"] = "watercolor_vs_gaming"
                    ok_sd, _ = is_valid_distinct_ab_pair(var_a, t_out_sd, pkg=meta_sd)
                    if ok_sd:
                        _persist_distinct_variant_b_flag(game_title, part_num, t_out_sd)
                        return t_out_sd
        except Exception as sd_err:
            print(f"[CTR WATCHDOG] Local Showdown Variant B note: {sd_err}")

        # Step 2 (Paid fallback only if local Showdown Variant B could not be built): Gemini Variant B
        try:
            from thumbnail_studio import (
                generate_distinct_variant_b_poster,
                compose_studio_thumbnail,
                save_optimal_jpeg,
            )
            baked_b = generate_distinct_variant_b_poster(
                game_title=game_title,
                part_num=part_num,
                subtitle=eff_sub,
                creation_date=meta.get("creation_date", ""),
                is_movie=bool(meta.get("is_compilation", False)),
                chapters=meta.get("chapters") or [],
                keyframes=meta.get("keyframes") or [],
            )
            if baked_b and os.path.exists(baked_b):
                meta_b = dict(meta)
                meta_b["variant_b_distinct_collector"] = True
                res_b = compose_studio_thumbnail(baked_b, meta_b, variant="B")
                t_out_b = os.path.join(THUMB_DIR, f"thumb_variant_B_{game_clean}_Part_{part_num}.jpg")
                save_optimal_jpeg(res_b, t_out_b)
                with open(f"{t_out_b}.meta.json", "w", encoding="utf-8") as mf_b:
                    json.dump(
                        {
                            "game": game_title,
                            "part": str(part_num),
                            "subtitle": eff_sub,
                            "variant": "B",
                            "distinct_collector_poster": True,
                        },
                        mf_b,
                        indent=2,
                    )
                if os.path.exists(t_out_b):
                    _persist_distinct_variant_b_flag(game_title, part_num, t_out_b)
                    meta_b["variant_b_distinct_collector"] = True
                    ok_gen, reason_gen = is_valid_distinct_ab_pair(var_a, t_out_b, pkg=meta_b)
                    if ok_gen:
                        return t_out_b
                    print(f"⚠️ [CTR WATCHDOG] Generated Variant B did not clear distinctness gate: {reason_gen}")
        except Exception as e:
            print(f"[CTR WATCHDOG] On-demand distinct Variant B generation note: {e}")

    return None


def _read_thumb_cooldown_sec() -> float:
    cd_path = os.path.join(QUEUE_DIR, ".yt_thumb_cooldown.json")
    if not os.path.exists(cd_path):
        return 0.0
    try:
        with open(cd_path, "r") as cf:
            d = json.load(cf)
        rem = float(d.get("until_epoch", 0) or 0) - time.time()
        return max(0.0, rem)
    except Exception:
        return 0.0


def _evaluate_past_swaps(state: dict, stats_by_id: dict, now_utc: datetime) -> int:
    """Updates post-swap velocity & ROI lift percentage for swaps live >= 72h after deployment."""
    evaluated = 0
    for rec in state.get("swapped_videos", []):
        if rec.get("action") != "SWAP_DEPLOYED":
            continue
        if rec.get("post_swap_views_per_day") is not None:
            continue
        vid = rec.get("video_id")
        if vid not in stats_by_id:
            continue
        ts_str = rec.get("timestamp", "")
        if not ts_str:
            continue
        try:
            swap_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            hours_since = (now_utc - swap_dt).total_seconds() / 3600.0
        except Exception:
            continue
        if hours_since < 72.0:
            continue

        cur_views = int(stats_by_id[vid].get("viewCount", 0) or 0)
        pre_views = int(rec.get("views", 0) or 0)
        delta_views = max(0, cur_views - pre_views)
        post_vel = round(delta_views / (hours_since / 24.0), 2)
        pre_vel = float(rec.get("views_per_day", 0.0) or 0.0)
        lift_pct = round(((post_vel - pre_vel) / max(0.25, pre_vel)) * 100.0, 1)
        rec["post_swap_views_per_day"] = post_vel
        rec["velocity_lift_pct"] = lift_pct
        rec["post_swap_evaluated_at"] = now_utc.isoformat()
        evaluated += 1
    return evaluated


def _connect_watchdog_channel(ch_key: str, ledger):
    """Connects cleanly to the target YouTube channel with strict expected_channel_id verification."""
    from analytics_optimizer import get_services
    from channel_router import load_channels_config, is_channel_ready_for_upload
    from youtube_uploader import get_authenticated_service, verify_target_channel

    if ch_key == "main":
        for t_name, s in get_services():
            if not ledger.can_afford(t_name, "set_thumbnail"):
                continue
            try:
                verify_target_channel(s)
                resp = s.channels().list(mine=True, part="contentDetails").execute()
                items = resp.get("items", [])
                if items:
                    return s, t_name, items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
            except Exception:
                continue
        return None, None, None

    ready, _reason = is_channel_ready_for_upload(ch_key)
    if not ready:
        return None, None, None
    ch_cfg = (load_channels_config().get("channels") or {}).get(ch_key) or {}
    cid = str(ch_cfg.get("channel_id") or "").strip()
    ch_name = str(ch_cfg.get("name") or ch_key).strip()
    tok_rel = str(ch_cfg.get("token_file") or ((ch_cfg.get("tokens") or [""])[0])).strip()
    if not cid or not tok_rel:
        return None, None, None
    tok_path = tok_rel if os.path.isabs(tok_rel) else os.path.join(BASE_DIR, tok_rel)
    if not os.path.exists(tok_path):
        return None, None, None
    tok_name = os.path.basename(tok_path)
    if not ledger.can_afford(tok_name, "set_thumbnail"):
        return None, None, None
    try:
        s = get_authenticated_service(tok_path)
        verify_target_channel(s, expected_channel_id=cid, expected_label=ch_name)
        resp = s.channels().list(id=cid, part="contentDetails").execute()
        items = resp.get("items", [])
        if items:
            return s, tok_name, items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    except Exception:
        pass
    return None, None, None


def _check_channel_ctr(ch_key: str, service, active_token: str, uploads_id: str, state: dict, ledger, simulate=False, max_swaps=2):
    now_utc = datetime.now(timezone.utc)
    already_swapped = set(s.get("video_id") for s in state.get("swapped_videos", []))

    p_resp = service.playlistItems().list(
        playlistId=uploads_id,
        part="snippet,status",
        maxResults=40,
    ).execute()

    vid_ids = [
        it["snippet"]["resourceId"]["videoId"]
        for it in p_resp.get("items", [])
        if it.get("status", {}).get("privacyStatus") == "public"
    ]
    if not vid_ids:
        return []

    v_resp = service.videos().list(part="snippet,statistics", id=",".join(vid_ids[:40])).execute()
    video_items = v_resp.get("items", [])
    stats_by_id = {it["id"]: it.get("statistics", {}) for it in video_items}
    _evaluate_past_swaps(state, stats_by_id, now_utc)

    median_vel, eff_threshold = compute_dynamic_velocity_threshold(video_items, now_utc)
    print(
        f"\n[CTR WATCHDOG v3.0] [{ch_key}] Scanning {len(video_items)} recent videos "
        f"(Channel median: {median_vel:.2f} views/day | Dynamic threshold: < {eff_threshold:.2f} views/day)..."
    )

    actions = []
    thumb_cd = _read_thumb_cooldown_sec()

    for item in video_items:
        if len(actions) >= max_swaps:
            break
        vid_id = item["id"]
        if vid_id in already_swapped:
            continue
        snip = item.get("snippet", {})
        title = snip.get("title", "")
        t_low = title.lower()
        if any(k in t_low for k in ("#shorts", "#short", "ambience", "ambiance")):
            continue

        pub_str = snip.get("publishedAt", "")
        days_live = 0.0
        if pub_str:
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                days_live = (now_utc - pub_dt).total_seconds() / 86400.0
            except Exception:
                pass

        if days_live < 1.5 or days_live > 21.0:
            continue

        stats = item.get("statistics", {})
        views = int(stats.get("viewCount", 0) or 0)
        velocity = round(views / max(1.0, days_live), 2)

        underperforming = (
            (days_live >= 2.0 and velocity < eff_threshold)
            or (days_live >= 1.5 and (views == 0 or velocity < eff_threshold * 0.5))
        )
        if not underperforming:
            continue

        game_cand, part_num, ep_subtitle = _extract_game_and_part(title)
        if part_num is None:
            continue

        var_b = find_or_build_variant_b(
            game_cand,
            part_num,
            expected_subtitle=ep_subtitle,
            allow_generate=(not simulate),
        )
        if not (var_b and os.path.exists(var_b)):
            continue

        from youtube_studio_auditor import is_valid_distinct_ab_pair
        meta_cand = _locate_package_metadata(game_cand, part_num) or {"variant_b_distinct_collector": True}
        var_a_cand = _find_variant_a_path(game_cand, part_num, meta=meta_cand)
        ok_pair, reason_pair = is_valid_distinct_ab_pair(var_a_cand, var_b, pkg=meta_cand)
        if not ok_pair:
            print(
                f"🛑 [CTR WATCHDOG BLOCKED] [{ch_key}] Variant B '{var_b}' failed distinct A/B check for '{title}': "
                f"{reason_pair} — aborting swap!"
            )
            continue

        from thumbnail_critic import audit_thumbnail_integrity
        integrity = audit_thumbnail_integrity(
            var_b,
            expected_game=game_cand,
            expected_part=part_num,
            expected_subtitle=ep_subtitle,
            use_vision_llm=False,
        )
        if not integrity.get("passed", False):
            print(
                f"🛑 [CTR WATCHDOG BLOCKED] [{ch_key}] Variant B '{var_b}' failed Collector Poster integrity check for '{title}': "
                f"{integrity.get('issues')} — aborting swap!"
            )
            continue

        action = {
            "channel_key": ch_key,
            "video_id": vid_id,
            "title": title,
            "days_live": round(days_live, 1),
            "views": views,
            "views_per_day": velocity,
            "channel_median_velocity": median_vel,
            "effective_threshold": eff_threshold,
            "variant_b_path": var_b,
            "action": "SWAP_SIMULATED" if simulate else "SWAP_DEPLOYED",
            "timestamp": now_utc.isoformat(),
        }

        if not simulate:
            if thumb_cd > 0:
                from youtube_uploader import upsert_pending_thumbnail_sync
                upsert_pending_thumbnail_sync({
                    "video_id": vid_id,
                    "channel_key": ch_key,
                    "thumbnail_path": var_b,
                    "title": title,
                    "game_title": game_cand,
                    "part_num": part_num,
                    "source": "ctr_watchdog_ab_swap",
                    "queued_at": now_utc.isoformat(),
                }, base_dir=BASE_DIR)
                action["action"] = "SWAP_QUEUED_COOLDOWN"
                print(f"⏳ [A/B SWAP QUEUED] [{ch_key}] Thumb cooldown active ({int(thumb_cd)}s); queued Variant B for '{title}' ({vid_id}).")
            else:
                try:
                    media = MediaFileUpload(var_b, mimetype="image/jpeg", resumable=False)
                    service.thumbnails().set(videoId=vid_id, media_body=media).execute()
                    ledger.record_usage(active_token, "set_thumbnail")
                    print(f"🚀 [A/B SWAP DEPLOYED] [{ch_key}] Swapped verified Variant B onto '{title}' ({vid_id}) [{velocity} < {eff_threshold} views/day]")
                except Exception as e:
                    e_s = str(e)
                    if "uploadRateLimitExceeded" in e_s or "rateLimitExceeded" in e_s:
                        from youtube_uploader import upsert_pending_thumbnail_sync
                        upsert_pending_thumbnail_sync({
                            "video_id": vid_id,
                            "channel_key": ch_key,
                            "thumbnail_path": var_b,
                            "title": title,
                            "game_title": game_cand,
                            "part_num": part_num,
                            "source": "ctr_watchdog_ab_swap",
                            "queued_at": now_utc.isoformat(),
                        }, base_dir=BASE_DIR)
                        action["action"] = "SWAP_QUEUED_COOLDOWN"
                        print(f"⏳ [A/B SWAP QUEUED] [{ch_key}] Rate limit hit; queued Variant B onto pending_thumbnail_sync for '{title}' ({vid_id}).")
                    else:
                        print(f"[CTR WATCHDOG] [{ch_key}] Swap error on {vid_id}: {e}")
                        continue
        else:
            print(f"💡 [A/B CANDIDATE] [{ch_key}] Would swap Variant B onto '{title}' ({vid_id}) [{velocity} < {eff_threshold} views/day]")

        actions.append(action)
        state.setdefault("swapped_videos", []).append(action)

    if ch_key == "main":
        state["last_channel_median_velocity"] = median_vel
        state["last_effective_threshold"] = eff_threshold
    state.setdefault("by_channel", {})[ch_key] = {
        "median_velocity": median_vel,
        "effective_threshold": eff_threshold,
        "checked_at": now_utc.isoformat(),
    }
    return actions


def check_and_swap_underperforming_thumbnails(simulate=False, max_swaps=2, channels=("main", "mobile", "ambience")):
    """
    Scans recent public long-form uploads (1.5 to 21 days live) independently per channel,
    computes dynamic channel-median baseline thresholds, audits past swaps for lift ROI, and triggers
    Collector-Poster-verified Variant B swaps via QuotaLedger & pending_thumbnail_sync.
    """
    from quota_ledger import QuotaLedger

    ledger = QuotaLedger()
    state = load_watchdog_state()
    all_actions = []
    for ch_key in channels:
        service, active_token, uploads_id = _connect_watchdog_channel(ch_key, ledger)
        if not service or not uploads_id:
            if ch_key == "main":
                print("[CTR WATCHDOG] Could not connect to a quota-eligible main YouTube service.")
            continue
        ch_actions = _check_channel_ctr(
            ch_key, service, active_token, uploads_id, state, ledger, simulate=simulate, max_swaps=max_swaps
        )
        all_actions.extend(ch_actions)

    state["last_check"] = datetime.now(timezone.utc).isoformat()
    save_watchdog_state(state)
    print(f"[CTR WATCHDOG] Audit finished across {list(channels)}. Swaps recorded: {len(all_actions)}")
    return all_actions


if __name__ == "__main__":
    sim_mode = "--simulate" in sys.argv
    check_and_swap_underperforming_thumbnails(simulate=sim_mode)
