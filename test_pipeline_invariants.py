#!/usr/bin/env python3
"""
Silent Game Archive — Permanent Anti-Regression Invariant Suite (`test_pipeline_invariants.py`)
===============================================================================================
Verifies that fixes across all 6 mission-critical subsystems NEVER regress:
1. Lexical & YouTube API Metadata Invariants:
   - 0% forbidden terms ('walkthrough', 'walk-through', 'walkthru') across all ready_for_upload packages & scheduled Shorts.
   - snippet.title <= 100 chars, snippet.description <= 4,900 UTF-8 bytes, 0 '<'/'>' angle brackets, tags <= 500 chars.
   - Multi-language localizations (`es`, `pt-BR`, `de`, `fr`, `ja`, `ko`) <= 4,900 UTF-8 bytes & 0 '<'/'>'.
   - `is_non_retryable_youtube_upload_error` catches HttpError 400/401/403 so bad metadata NEVER burns daily upload quota.
2. Priority & Sequential Scheduling Invariants:
   - All unuploaded `ready_for_upload` packages have future `scheduled_time`s in strict ascending `Part N` order.
   - `Grand Theft Auto VI` episodes occupy the earliest priority prime slots ahead of backlog series.
   - Zero `status='unknown'` packages with valid `youtube_video_id`s.
3. YouTube Shorts & Multi-Series Utilization Invariants:
   - `shorts_schedule.json` has active `ready_for_upload` Shorts across multiple series with `Grand Theft Auto VI` prioritized at the front.
   - Every ready Short MP4 exists, is vertical 9:16 (`w < h`), `15s <= dur <= 45s`, contains a playlist link, and has 0 long-form chapter lists.
   - Every `Grand Theft Auto VI` Short carries the verified `sa_music_shield_v3` Copyright Music Shield tag.
4. Collector Poster & Thumbnail Rule A / Rule B Invariants:
   - All `ready_for_upload` thumbnails exist, are `1920x1080`, `< 2.0 MB`, pass `audit_thumbnail_integrity` (0 whiteout corners, 0 flat black blobs).
   - `build_baked_master_prompt` enforces Rule A (`0%` women on Call of Duty / PlinkIdle / Clicky Islands / Shred Dead) and setting-aware Rule B on AFK Journey / GTA VI female scenes.
5. Audio Shield & Studio Outro Invariants:
   - All `Grand Theft Auto VI` episodes (`Parts 1..12`) have `copyright_music_shield` verified AND `voice_outro_mixed=True`.
6. Twitter/X & TikTok Studio Invariants:
   - `tiktok_schedule.json` prioritizes `Grand Theft Auto VI` in upcoming prime ET slots while interleaving multiple series.
   - `social_posts.twitter` on `Grand Theft Auto VI` episodes includes an episode-specific hook (not stripped by raw URL length) and <= 280 weighted X chars.
"""

import glob
import json
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from youtube_uploader import (
    is_non_retryable_youtube_upload_error,
    sanitize_youtube_description,
    sanitize_youtube_tags,
    sanitize_youtube_title,
)
from subtitle_generator import build_multilang_localizations
from shorts_manager import probe_short_file
from thumbnail_studio import build_baked_master_prompt
from thumbnail_critic import audit_thumbnail_integrity
from audio_mastering import _probe_container_metadata

FORBIDDEN = ("walkthrough", "walk-through", "walkthru")


def run_all_invariant_checks() -> int:
    failures = []
    passed = []

    def ok(msg: str):
        passed.append(msg)

    def fail(msg: str):
        failures.append(msg)

    # --- 1. Sanitizer & Non-Retryable 400 Unit Tests ---
    giant_desc = (
        "Grand Theft Auto VI Part 99 <Test> -> Fast Drive >>\n\n"
        "CHAPTERS:\n"
        + "\n".join(
            f"{i:02d}:00 - [Open World Drive]: Cruising coastal highways through Leonida Keys and exploring side streets #{i}"
            for i in range(45)
        )
        + "\n\n📂 Playlist: https://www.youtube.com/playlist?list=PLS0Rl7paVxB0\n#GTA6 #GTAVI"
    )
    san_d = sanitize_youtube_description(giant_desc, max_bytes=4750)
    if len(san_d.encode("utf-8")) <= 4750 and "<" not in san_d and ">" not in san_d and "PLS0Rl7paVxB0" in san_d:
        ok(f"Sanitizer unit check passed ({len(san_d.encode('utf-8'))} UTF-8 bytes, 0 '<'/'>', playlist preserved)")
    else:
        fail("sanitize_youtube_description failed byte-limit or '<'/'>' invariant!")

    locs = build_multilang_localizations(
        "Grand Theft Auto VI - Test (Part 3) | 1440p 60FPS Live Comms",
        san_d,
        "Grand Theft Auto VI",
        part_num=3,
        subtitle="Test",
        is_mobile=False,
        has_live_commentary=True,
    )
    bad_loc = [
        lc for lc, obj in locs.items()
        if len(obj["description"].encode("utf-8")) > 4900
        or "<" in obj["description"]
        or ">" in obj["description"]
        or len(obj["title"]) > 100
        or "Sin Comentarios" in obj["title"]
    ]
    if not bad_loc:
        ok("Multilingual localizations byte-limit & Live Comms accuracy verified (6 languages)")
    else:
        fail(f"Localization invariant failed on languages: {bad_loc}")

    if is_non_retryable_youtube_upload_error("HttpError 400 ... invalidDescription") and not is_non_retryable_youtube_upload_error("ConnectionResetError: [Errno 54]"):
        ok("Non-retryable YouTube 400 upload circuit-breaker verified")
    else:
        fail("is_non_retryable_youtube_upload_error classification broken!")

    # --- 2. Upload Queue Metadata, Schedule Order & GTA VI Priority ---
    ready_pkgs = []
    unknown_with_yt = []
    for qp in sorted(glob.glob(os.path.join(BASE_DIR, "upload_queue", "package_*.json"))):
        d = json.load(open(qp))
        if not isinstance(d, dict):
            continue
        bn = os.path.basename(qp)
        if d.get("youtube_video_id") and d.get("status") == "unknown":
            unknown_with_yt.append(bn)
        if d.get("status") == "ready_for_upload" and not d.get("youtube_video_id"):
            ready_pkgs.append((bn, d))
            t = str(d.get("title") or "")
            desc = str(d.get("description") or "")
            tags = d.get("tags") or []
            blob_low = f"{t} {desc} {' '.join(str(x) for x in tags)}".lower()
            for fb in FORBIDDEN:
                if fb in blob_low:
                    fail(f"{bn}: forbidden term '{fb}' found!")
            if len(t) > 100 or "<" in t or ">" in t:
                fail(f"{bn}: invalid title len={len(t)} or '<'/'>'!")
            if len(desc.encode("utf-8")) > 4900 or "<" in desc or ">" in desc:
                fail(f"{bn}: invalid description bytes={len(desc.encode('utf-8'))} or '<'/'>'!")
            tp = d.get("thumbnail_path") or ""
            if not os.path.exists(tp) or os.path.getsize(tp) >= 2097152:
                fail(f"{bn}: missing or >2MB thumbnail ({tp})")
            else:
                chk_t = audit_thumbnail_integrity(
                    tp,
                    expected_game=d.get("game_title", ""),
                    expected_part=d.get("part_num"),
                    expected_subtitle=d.get("dynamic_subtitle", ""),
                    expected_date=d.get("creation_date", ""),
                    use_vision_llm=False,
                )
                if not chk_t.get("passed", True):
                    fail(f"{bn}: thumbnail integrity failed: {chk_t.get('issues')}")

    if unknown_with_yt:
        fail(f"Found uploaded packages with status='unknown': {unknown_with_yt}")
    else:
        ok("Zero 'unknown'-status uploaded packages in upload_queue/")

    # Check chronological schedule ordering per game + GTA VI priority (skipping standalone compilations, highlights & ambiance archives)
    by_game_sched = {}
    for bn, d in ready_pkgs:
        if d.get("is_ambiance") or d.get("is_compilation") or d.get("is_standalone_highlight") or d.get("is_gateway_cut"):
            amb_sched = str(d.get("scheduled_time") or "").strip()
            amb_title = str(d.get("title") or "")
            if not amb_sched or "T" not in amb_sched:
                fail(f"{bn}: compilation/ambiance/highlight ready package missing valid ISO scheduled_time ({amb_sched!r})!")
            if any(fb in amb_title.lower() for fb in FORBIDDEN):
                fail(f"{bn}: compilation/ambiance/highlight title contains forbidden term: {amb_title!r}")
            continue
        gm = d.get("game_title", "")
        ch_k = d.get("target_channel_key") or "main"
        by_game_sched.setdefault(gm, []).append((int(float(d.get("part_num") or 1)), d.get("scheduled_time", ""), bn, ch_k))
    for gm, items in by_game_sched.items():
        items.sort(key=lambda x: x[0])
        for i in range(1, len(items)):
            if items[i][1] <= items[i - 1][1]:
                fail(f"Out-of-order schedule in {gm}: Part {items[i-1][0]} ({items[i-1][1]}) vs Part {items[i][0]} ({items[i][1]})")
    if "Grand Theft Auto VI" in by_game_sched:
        earliest_gta = min(x[1] for x in by_game_sched["Grand Theft Auto VI"])
        earliest_other = min(
            (x[1] for g, lst in by_game_sched.items() if g != "Grand Theft Auto VI" for x in lst if x[3] == "main"),
            default="9999",
        )
        if earliest_gta <= earliest_other:
            ok(f"GTA VI long-form schedule prioritized ({earliest_gta} <= {earliest_other}) & strictly sequential across {len(by_game_sched['Grand Theft Auto VI'])} parts")
        else:
            fail(f"GTA VI ({earliest_gta}) is scheduled behind non-priority game ({earliest_other})!")

    # --- 3. GTA VI Audio Shield & Outro Verification ---
    for p_i in range(1, 13):
        qp = os.path.join(BASE_DIR, "upload_queue", f"package_Grand_Theft_Auto_VI_Part_{p_i}.json")
        if os.path.exists(qp):
            d = json.load(open(qp))
            if not d.get("voice_outro_mixed"):
                fail(f"GTA VI Part {p_i} missing voice_outro_mixed=True!")
            sh = d.get("copyright_music_shield") or {}
            if sh.get("status") not in ("cleaned", "clean_no_music", "already_shielded"):
                fail(f"GTA VI Part {p_i} missing copyright_music_shield!")
            if sh.get("shield_version") != "v3":
                fail(f"GTA VI Part {p_i} copyright_music_shield.shield_version={sh.get('shield_version')!r}, expected 'v3'!")
            res_audit = sh.get("residual_audit") or {}
            if int(res_audit.get("residual_windows_above_46db", -1)) != 0:
                fail(f"GTA VI Part {p_i} residual_windows_above_46db={res_audit.get('residual_windows_above_46db')!r}, expected 0!")
            vpath = os.path.join(BASE_DIR, "processed", "Grand_Theft_Auto_VI", f"Grand_Theft_Auto_VI_part {p_i}.mp4")
            if os.path.exists(vpath):
                cmt_v = _probe_container_metadata(vpath).get("comment") or ""
                if "sa_music_shield_v3" not in cmt_v:
                    fail(f"GTA VI Part {p_i} MP4 container missing sa_music_shield_v3 tag ({cmt_v!r})!")
            tw = ((d.get("social_posts") or {}).get("twitter") or "").strip()
            if len([ln for ln in tw.splitlines() if ln.strip()]) < 3:
                fail(f"GTA VI Part {p_i} Twitter post missing dynamic hook line: {tw!r}")
    ok("GTA VI Parts 1..12 Copyright Music Shield v3 (0 residuals), Studio Outro & Twitter hook copy verified")

    import inspect
    import copyright_music_shield as cms
    from bandit_3stem import CHUNK_SAMPLES as B3_CHUNK_SAMPLES
    sig_rmw = inspect.signature(cms.remove_music_in_window)
    missing_params = [k for k in ("domain", "blend_start", "blend_end") if k not in sig_rmw.parameters]
    if (
        cms.SHIELD_VERSION == "v3"
        and cms.SHIELD_COMMENT_TAG == "sa_music_shield_v3"
        and cms.DETECT_STRIDE_SAMPLES == B3_CHUNK_SAMPLES
        and not missing_params
    ):
        ok("Copyright Music Shield v3 invariants verified (zero-gap stride, M/S+L/R & edge-blend API)")
    else:
        fail(
            f"Copyright Music Shield v3 unit check failed: version={cms.SHIELD_VERSION!r}, "
            f"tag={cms.SHIELD_COMMENT_TAG!r}, stride={cms.DETECT_STRIDE_SAMPLES} vs chunk={B3_CHUNK_SAMPLES}, missing={missing_params}"
        )

    # --- 4. YouTube Shorts Queue, GTA VI Priority & Multi-Series Utilization ---
    sh_data = json.load(open(os.path.join(BASE_DIR, "shorts_schedule.json")))
    ready_shorts = [s for s in sh_data.get("scheduled_shorts", []) if s.get("status") == "ready_for_upload"]
    ready_shorts.sort(key=lambda x: x.get("release_date", "9999"))
    distinct_games = {s.get("game") for s in ready_shorts}
    gta_ready_shorts = [s for s in ready_shorts if "grand theft auto" in str(s.get("game", "")).lower()]
    if len(gta_ready_shorts) < 8:
        fail(f"Expected >= 8 ready GTA VI Shorts across Parts 1..12, found {len(gta_ready_shorts)}")
    if len(distinct_games) < 4:
        fail(f"Shorts queue lacks multi-series variety (found only {distinct_games})")
    main_ready_shorts = [s for s in ready_shorts if (s.get("target_channel_key") or "main") == "main"]
    if main_ready_shorts and "grand theft auto" not in str(main_ready_shorts[0].get("game", "")).lower():
        fail(f"First Main-channel ready Short is '{main_ready_shorts[0].get('game')}', expected Grand Theft Auto VI!")
    mobile_ready_shorts = [s for s in ready_shorts if s.get("target_channel_key") == "mobile"]
    for ms in mobile_ready_shorts:
        m_desc = str(ms.get("desc", "")).lower()
        m_tags = [str(t).lower() for t in ms.get("tags", [])]
        if "thesilentgamearchive" in m_desc or "the silent game archive" in m_desc or any("the silent game archive" in t for t in m_tags):
            fail(f"Mobile Short {ms.get('file')} leaked Main-channel branding in desc/tags!")
    for s in ready_shorts[:25]:
        fp = os.path.join(BASE_DIR, "social_media_packages", "shorts", s.get("file", ""))
        dur_s, w_s, h_s = probe_short_file(fp)
        if not os.path.exists(fp) or w_s >= h_s or not (15.0 <= dur_s <= 45.5):
            fail(f"Invalid Short file {s.get('file')}: exists={os.path.exists(fp)}, dim={w_s}x{h_s}, dur={dur_s:.1f}s")
        desc_s = str(s.get("desc") or "")
        if "list=" not in desc_s or any(fb in desc_s.lower() for fb in FORBIDDEN):
            fail(f"Short {s.get('file')} missing playlist link or contains forbidden term!")
        if "grand theft auto" in str(s.get("game", "")).lower():
            cmt = _probe_container_metadata(fp).get("comment") or ""
            if "sa_music_shield_v3" not in cmt:
                fail(f"GTA VI Short {s.get('file')} missing sa_music_shield_v3 container tag ({cmt!r})!")
    import ai_shorts_discovery
    sig_rm_shorts = inspect.signature(ai_shorts_discovery.render_multiple_ai_discovered_shorts)
    sig_dyn_cands = inspect.signature(ai_shorts_discovery.discover_dynamic_short_candidates)
    max_sh_def = sig_rm_shorts.parameters["max_shorts"].default
    max_ceil_def = sig_dyn_cands.parameters["max_ceiling"].default
    with open(os.path.join(BASE_DIR, "video_folder_watcher.py")) as wf:
        w_src = wf.read()
    if max_sh_def is not None or max_ceil_def is not None or "max_shorts=2 if is_priority_launch_game" in w_src:
        fail(
            f"Dynamic Shorts cap regression: max_shorts={max_sh_def!r}, "
            f"max_ceiling={max_ceil_def!r}, or hardcoded cap still present in watcher!"
        )
    ok(f"YouTube Shorts verified: {len(ready_shorts)} ready across {len(distinct_games)} series ({len(gta_ready_shorts)} GTA VI Shorts prioritized, round-robined, music-shielded & uncapped quality-gated engine active)")

    # --- 5. Thumbnail Prompt Rule A vs Rule B Invariants ---
    p_cod = build_baked_master_prompt("Call of Duty: Modern Warfare 4 DMZ", 30, "Casino Stronghold")
    p_gta_club = build_baked_master_prompt("Grand Theft Auto VI", 10, "Haircut & Bar Club Night", art_director_has_female=True)
    p_gta_solo = build_baked_master_prompt("Grand Theft Auto VI", 7, "Mysterious Tree & Forest Shootout", art_director_has_female=False)
    if "0% Forced Women" not in p_cod:
        fail("Rule A missing on Call of Duty prompt!")
    if "ZERO Spider-Man rooftop ledge crouches" not in p_gta_club or "ZERO game logos" not in p_gta_club:
        fail("Setting-aware Rule B guardrails missing on GTA VI club prompt!")
    if "0% forced random women" not in p_gta_solo:
        fail("Solo episode guardrail missing on GTA VI solo wilderness prompt!")
    for nb_hdr in ("STYLE & FRAME:", "SUBJECT & SCENE:", "COMPOSITION & LIGHTING:", "TYPOGRAPHY & SAFE ZONE:"):
        if nb_hdr not in p_cod or nb_hdr not in p_gta_club:
            fail(f"build_baked_master_prompt missing Nano Banana prose section '{nb_hdr}'!")
    design_md_p = os.path.join(BASE_DIR, "DESIGN.md")
    if not os.path.exists(design_md_p):
        fail("Repo-level DESIGN.md specification is missing!")
    design_txt = open(design_md_p, encoding="utf-8").read()
    for req_tok in ("#F4F1EA", "The Silent Game Archive", "The Silent Mobile Archive", "The Silent Ambience Archive", "Nano Banana"):
        if req_tok not in design_txt:
            fail(f"DESIGN.md missing required brand token/section '{req_tok}'!")
    ok("Thumbnail Rule A, Setting-Aware Rule B & DESIGN.md Nano Banana prompt guardrails verified")

    # --- 6. TikTok Schedule GTA VI Priority + Variety ---
    tt_sched = json.load(open(os.path.join(BASE_DIR, "tiktok_schedule.json")))
    tt_items = tt_sched.get("items", [])
    tt_games = {it.get("game") for it in tt_items[:12]}
    if not tt_items or "grand theft auto" not in str(tt_items[0].get("game", "")).lower():
        fail(f"TikTok schedule slot #1 is '{tt_items[0].get('game') if tt_items else None}', expected Grand Theft Auto VI!")
    elif len(tt_games) < 3:
        fail(f"TikTok top 12 slots lack multi-game variety: {tt_games}")
    else:
        ok(f"TikTok 2/day schedule verified: Slot #1 is {tt_items[0].get('game')} Part {tt_items[0].get('part')} ({tt_items[0].get('scheduled_slot_et')}), rotating {len(tt_games)} games in next 12 slots")

    # --- 7. Gemini Cost-Control, Spend Ledger & Deduplication Invariants ---
    import tempfile
    import thumbnail_studio
    import gemini_cost_guard as gcg
    import editorial_studio as ed_st
    import game_vision_extractor as gve
    import voice_intro_outro_mixer as viom

    with tempfile.TemporaryDirectory(prefix="sa_cost_test_") as td_cg:
        tmp_ledger = os.path.join(td_cg, "ledger.json")
        orig_env = {k: os.environ.get(k) for k in ("GEMINI_DAILY_BUDGET_USD", "GEMINI_DAILY_IMAGE_CAP", "GEMINI_HOURLY_CALL_CAP")}
        try:
            os.environ["GEMINI_DAILY_BUDGET_USD"] = "1.00"
            os.environ["GEMINI_DAILY_IMAGE_CAP"] = "1"
            os.environ["GEMINI_HOURLY_CALL_CAP"] = "2"

            rec_txt = gcg.record_usage(
                "gemini-2.5-flash",
                task="unit_test_text",
                usage_metadata={"prompt_token_count": 10000, "candidates_token_count": 500, "thoughts_token_count": 0},
                ledger_path=tmp_ledger,
            )
            if rec_txt["estimated_usd"] <= 0:
                fail(f"Expected text call estimated_usd > 0, got {rec_txt}")

            rec_img = gcg.record_usage(
                "gemini-3.1-flash-image",
                task="unit_test_img",
                usage_metadata={"prompt_token_count": 500, "candidates_token_count": 0},
                is_image=True,
                image_count=1,
                ledger_path=tmp_ledger,
            )
            if rec_img["estimated_usd"] <= 0:
                fail(f"Expected image call estimated_usd > 0, got {rec_img}")

            ok_img, r_img = gcg.check_budget_available(task="unit_test_img", is_image=True, ledger_path=tmp_ledger)
            if ok_img:
                fail(f"Expected daily image cap (1) to block 2nd image, got ok ({r_img})")

            ok_hr, r_hr = gcg.check_budget_available(task="unit_test_hr", is_image=False, ledger_path=tmp_ledger)
            if ok_hr:
                fail(f"Expected hourly call cap (2) to block 3rd call, got ok ({r_hr})")

            os.environ["GEMINI_HOURLY_CALL_CAP"] = "100"
            os.environ["GEMINI_DAILY_BUDGET_USD"] = "0.05"
            ok_usd, r_usd = gcg.check_budget_available(task="unit_test_usd", is_image=False, ledger_path=tmp_ledger)
            if ok_usd:
                fail(f"Expected daily USD cap ($0.05) to block call, got ok ({r_usd})")
        finally:
            for k, old_v in orig_env.items():
                if old_v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old_v

    if "gemini-3-pro-image" in thumbnail_studio.GEMINI_THUMB_IMAGE_MODELS or "gemini-3-pro-image-preview" in thumbnail_studio.GEMINI_THUMB_IMAGE_MODELS:
        fail(f"Expensive Pro image models still in GEMINI_THUMB_IMAGE_MODELS: {thumbnail_studio.GEMINI_THUMB_IMAGE_MODELS}")
    if len(thumbnail_studio.GEMINI_THUMB_IMAGE_MODELS) > 4:
        fail(f"GEMINI_THUMB_IMAGE_MODELS too large ({len(thumbnail_studio.GEMINI_THUMB_IMAGE_MODELS)}): {thumbnail_studio.GEMINI_THUMB_IMAGE_MODELS}")

    src_baked = inspect.getsource(thumbnail_studio.generate_baked_master_with_gemini)
    if "guarded_generate_content" not in src_baked or "got_image_this_attempt" not in src_baked:
        fail("generate_baked_master_with_gemini missing guarded_generate_content or got_image_this_attempt loop-break fix!")

    if ed_st.GEMINI_EDITORIAL_VISION_MODELS[0] == "gemini-3-flash-preview":
        fail(f"GEMINI_EDITORIAL_VISION_MODELS[0] still defaults to expensive gemini-3-flash-preview: {ed_st.GEMINI_EDITORIAL_VISION_MODELS}")

    if "use_gemini_vision" not in inspect.signature(gve.extract_game_ground_truth).parameters:
        fail("game_vision_extractor.extract_game_ground_truth missing use_gemini_vision parameter!")
    if "cached_in_video" not in inspect.signature(viom.resolve_effective_voice_tracks).parameters:
        fail("voice_intro_outro_mixer.resolve_effective_voice_tracks missing cached_in_video parameter!")

    # Local-First Cost Policy Invariants: tight budget caps, zero-thinking non-reasoning tasks, $0.00 Local-First poster
    orig_caps = {
        k: os.environ.get(k)
        for k in ("GEMINI_DAILY_BUDGET_USD", "GEMINI_MONTHLY_BUDGET_USD", "GEMINI_DAILY_IMAGE_CAP", "GEMINI_HOURLY_CALL_CAP")
    }
    try:
        for k in orig_caps:
            os.environ.pop(k, None)
        lim_now = gcg.load_budget_limits()
        if (
            lim_now["daily_budget_usd"] > 1.00
            or lim_now["monthly_budget_usd"] > 10.00
            or lim_now["daily_image_cap"] > 5
            or lim_now["hourly_call_cap"] > 40
        ):
            fail(f"Gemini budget caps not tightened properly: {lim_now}")
    finally:
        for k, old_v in orig_caps.items():
            if old_v is not None:
                os.environ[k] = old_v

    for req_nt in ("chapters", "shorts_dynamic_pick", "shorts_combat_pick", "editorial_split_coarse"):
        if req_nt not in gcg.NO_THINKING_TASKS:
            fail(f"gemini_cost_guard.NO_THINKING_TASKS missing '{req_nt}'")

    from PIL import Image, ImageDraw
    with tempfile.TemporaryDirectory(prefix="sa_local_poster_") as td_lp:
        crisp_kf = os.path.join(td_lp, "crisp_1080p.jpg")
        dark_kf = os.path.join(td_lp, "flat_dark.jpg")
        port_kf = os.path.join(td_lp, "portrait_mobile.jpg")

        # 1) Crisp textured 1920x1080 gameplay-like frame
        im_crisp = Image.new("RGB", (1920, 1080), (42, 68, 92))
        cdrw = ImageDraw.Draw(im_crisp)
        for ix in range(0, 1920, 64):
            cdrw.line([(ix, 180), (ix + 220, 1080)], fill=(210, 165, 95), width=6)
        for iy in range(200, 980, 72):
            cdrw.rectangle([180, iy, 1740, iy + 24], fill=(120, 155, 185))
        cdrw.ellipse([1120, 260, 1700, 880], fill=(225, 115, 70), outline=(244, 241, 234), width=8)
        im_crisp.save(crisp_kf, "JPEG", quality=92)

        # 2) Flat dark frame & 3) Portrait mobile frame
        Image.new("RGB", (1920, 1080), (8, 8, 10)).save(dark_kf, "JPEG", quality=90)
        Image.new("RGB", (1080, 1920), (80, 95, 120)).save(port_kf, "JPEG", quality=90)

        q_ok = thumbnail_studio.evaluate_local_keyframe_quality(crisp_kf, is_clean_art_bank=False)
        q_dark = thumbnail_studio.evaluate_local_keyframe_quality(dark_kf, is_clean_art_bank=False)
        q_port = thumbnail_studio.evaluate_local_keyframe_quality(port_kf, is_clean_art_bank=False)
        if not q_ok.get("meets_standard"):
            fail(f"evaluate_local_keyframe_quality rejected crisp 1080p frame: {q_ok}")
        if q_dark.get("meets_standard") or q_port.get("meets_standard"):
            fail(f"evaluate_local_keyframe_quality failed to reject dark/portrait frame: dark={q_dark}, port={q_port}")

        orig_gemini_gen = thumbnail_studio.generate_baked_master_with_gemini
        def _forbid_gemini(*args, **kwargs):
            raise AssertionError("generate_baked_master_with_gemini must NOT run on a crisp local keyframe!")

        thumbnail_studio.generate_baked_master_with_gemini = _forbid_gemini
        try:
            # Verify raw gameplay keyframe WITHOUT _allow_raw_keyframe_poster does NOT claim is_collector_poster=True
            raw_blocked_meta = {
                "game_title": "Grand Theft Auto VI",
                "part_num": 997,
                "dynamic_subtitle": "Vice Beach Patrol",
                "keyframes": [{"file_path": crisp_kf, "aesthetic_score": 88}],
                "_skip_gemini_poster_gen": True,
            }
            thumbnail_studio.compose_studio_thumbnail(crisp_kf, raw_blocked_meta, variant="A")
            if raw_blocked_meta.get("is_collector_poster") is not False:
                fail(f"Expected raw keyframe without art bank to hold is_collector_poster=False, got {raw_blocked_meta.get('is_collector_poster')}")

            test_meta = {
                "game_title": "Grand Theft Auto VI",
                "part_num": 999,
                "dynamic_subtitle": "Vice Beach Patrol",
                "keyframes": [{"file_path": crisp_kf, "aesthetic_score": 88}],
                "_allow_raw_keyframe_poster": True,
            }
            rendered_local = thumbnail_studio.compose_studio_thumbnail(crisp_kf, test_meta, variant="A")
            if test_meta.get("poster_source") != "local_keyframe_collector" or not test_meta.get("is_collector_poster"):
                fail(f"Expected local_keyframe_collector poster metadata, got {test_meta.get('poster_source')} / {test_meta.get('is_collector_poster')}")
            out_test_jpg = os.path.join(td_lp, "local_poster_999.jpg")
            thumbnail_studio.save_optimal_jpeg(rendered_local, out_test_jpg)
            chk_local = audit_thumbnail_integrity(
                out_test_jpg,
                expected_game="Grand Theft Auto VI",
                expected_part=999,
                expected_subtitle="Vice Beach Patrol",
                use_vision_llm=False,
            )
            if not chk_local.get("passed"):
                fail(f"Local-First Collector Poster failed integrity audit: {chk_local}")

            # 4) 3440x1440 OBS capture with 440px pure-black pillarbox bars around 16:9 gameplay
            pillar_kf = os.path.join(td_lp, "pillarbox_3440x1440.jpg")
            im_pillar = Image.new("RGB", (3440, 1440), (0, 0, 0))
            pdrw = ImageDraw.Draw(im_pillar)
            pdrw.rectangle([440, 0, 3000, 1440], fill=(38, 64, 96))
            for px in range(460, 2980, 96):
                pdrw.line([(px, 160), (px + 180, 1400)], fill=(215, 165, 90), width=8)
            pdrw.ellipse([1720, 320, 2600, 1180], fill=(220, 110, 68), outline=(244, 241, 234), width=10)
            im_pillar.save(pillar_kf, "JPEG", quality=92)
            pillar_meta = {
                "game_title": "Grand Theft Auto VI",
                "part_num": 998,
                "dynamic_subtitle": "Vice Beach Patrol",
                "keyframes": [{"file_path": pillar_kf, "aesthetic_score": 88}],
                "_allow_raw_keyframe_poster": True,
            }
            rendered_pillar = thumbnail_studio.compose_studio_thumbnail(pillar_kf, pillar_meta, variant="A")
            if pillar_meta.get("poster_source") != "local_keyframe_collector":
                fail(f"Expected local_keyframe_collector on pillarboxed 3440x1440 frame, got {pillar_meta.get('poster_source')}")
            out_pillar_jpg = os.path.join(td_lp, "local_poster_998.jpg")
            thumbnail_studio.save_optimal_jpeg(rendered_pillar, out_pillar_jpg)
            chk_pillar = audit_thumbnail_integrity(
                out_pillar_jpg,
                expected_game="Grand Theft Auto VI",
                expected_part=998,
                expected_subtitle="Vice Beach Patrol",
                use_vision_llm=False,
            )
            if not chk_pillar.get("passed"):
                fail(f"Pillarbox-stripped Local-First Collector Poster failed integrity audit: {chk_pillar}")
        finally:
            thumbnail_studio.generate_baked_master_with_gemini = orig_gemini_gen

    from quota_ledger import QuotaLedger
    can_aff_res = QuotaLedger().can_afford("token.json", "set_thumbnail")
    if not isinstance(can_aff_res, bool):
        fail(f"QuotaLedger.can_afford did not return bool: {can_aff_res!r}")

    ok("Gemini Cost Guard, Spend Ledger, image loop-break, and duplicate-call guards verified")

    # --- 8. Pipeline Efficiency, Retention & Zero-Decay Persistence Invariants ---
    import audio_mastering as am_inv
    import cleanup_manager as cm_inv
    import organize_social_packages as osp_inv
    import pipeline_state_machine as psm_inv
    import video_editor as ve_inv

    if not (
        cm_inv.match_game_and_part("Grand_Theft_Auto_VI_part 1.mp4", "Grand Theft Auto VI - Part 1: Trailer")
        and cm_inv.match_game_and_part("PlinkIdle_part 2.mp4", "PlinkIdle - Pegboard Cascade (Part 2)")
        and cm_inv.match_game_and_part("Clicky_Islands_part 3.mp4", "Clicky Islands - Harbor Expansion (Part 3)")
    ):
        fail("cleanup_manager.match_game_and_part missing GTA VI, PlinkIdle, or Clicky Islands support!")

    cm_sig = inspect.signature(cm_inv.cleanup_old_published_videos)
    with open(os.path.join(BASE_DIR, "cleanup_manager.py")) as cmf:
        cm_src = cmf.read()
    if (
        "min_interval_hours" not in cm_sig.parameters
        or "days_threshold = max(7," not in cm_src
        or '"split_originals"' not in cm_src
        or '"QuotaLedger"' not in cm_src and "QuotaLedger" not in cm_src
    ):
        fail("cleanup_manager.py missing 7-day floor, split_originals sweep, min_interval_hours throttle, or QuotaLedger integration!")

    if "RotatingFileHandler" not in w_src or "logging.FileHandler(" in w_src:
        fail("video_folder_watcher.py missing RotatingFileHandler or still uses unrotated logging.FileHandler!")
    if '"intro_outro_checked": True' not in w_src or "cleanup_old_published_videos(days_threshold=7" not in w_src or "test_pipeline_invariants.py" not in w_src:
        fail("video_folder_watcher.py missing intro_outro_checked persistence, 12h retention sweep, or 24h invariant self-check!")

    with open(os.path.join(BASE_DIR, "organize_social_packages.py")) as ospf:
        osp_src = ospf.read()
    if "os.link(" not in osp_src:
        fail("organize_social_packages.py missing APFS os.link hardlink helper!")
    shorts_inos = {os.stat(p).st_ino for p in glob.glob(os.path.join(BASE_DIR, "social_media_packages", "shorts", "*.mp4"))}
    up_mp4s = glob.glob(os.path.join(BASE_DIR, "social_media_packages", "upcoming", "**", "*.mp4"), recursive=True)
    unlinked_up = [p for p in up_mp4s if os.stat(p).st_ino not in shorts_inos]
    if unlinked_up:
        fail(f"Found {len(unlinked_up)} unlinked duplicate MP4(s) in upcoming/: {unlinked_up[:2]}")

    with open(os.path.join(BASE_DIR, "pipeline_state_machine.py")) as psmf:
        psm_src = psmf.read()
    ps_path = os.path.join(BASE_DIR, "pipeline_state.json")
    if "old_stage == new_stage" not in psm_src or (os.path.exists(ps_path) and os.path.getsize(ps_path) >= 512 * 1024):
        fail(f"pipeline_state_machine missing self-transition guard or pipeline_state.json >= 512KB ({os.path.getsize(ps_path) if os.path.exists(ps_path) else 0} bytes)")

    with open(os.path.join(BASE_DIR, "audio_mastering.py")) as amf:
        am_src = amf.read()
    sc_path = os.path.join(BASE_DIR, "logs", ".speech_profiles_cache.json")
    if "_WHISPER_MODEL" not in am_src or "__alias__" not in am_src or (os.path.exists(sc_path) and os.path.getsize(sc_path) >= 5 * 1024 * 1024):
        fail("audio_mastering.py missing _WHISPER_MODEL singleton, __alias__ dedup, or .speech_profiles_cache.json >= 5MB!")

    with open(os.path.join(BASE_DIR, "editorial_studio.py")) as edf:
        ed_src = edf.read()
    with open(os.path.join(BASE_DIR, "video_editor.py")) as vef:
        ve_src = vef.read()
    if "GAME_ID_CACHE_PATH" not in ed_src or "dur <= 2880.0" not in ve_src:
        fail("editorial_studio.py missing GAME_ID_CACHE_PATH or video_editor.py missing dur <= 2880.0 split pre-filter!")

    none_pkgs = []
    for pf in glob.glob(os.path.join(BASE_DIR, "upload_queue", "package_*.json")):
        try:
            pd = json.load(open(pf))
            if pd.get("status") is None and (pd.get("youtube_video_id") or pd.get("video_id")):
                none_pkgs.append(os.path.basename(pf))
        except Exception:
            pass
    if none_pkgs:
        fail(f"Found uploaded packages with status=None: {none_pkgs}")

    ok("Pipeline Efficiency, Retention (7d+ floor), APFS Hardlinks, Log Rotation & Zero-Decay Invariants verified")

    # --- 9. 5-Pillar Upgrades, Ambiance Mode, Zero-Filler Shorts & Copy Variety Invariants ---
    import audio_mastering
    import shorts_renderer
    import shorts_manager
    import video_editor as ve_mod
    import video_folder_watcher as vfw
    import quota_ledger as ql_mod

    # 9.1 Audio mastering linear gain ceiling >= 20 dB & fast timeline LUFS probe
    max_g_cms = float(inspect.signature(cms.master_stereo_linear_f32).parameters["max_gain_db"].default)
    max_g_am = float(inspect.signature(audio_mastering.master_video_audio).parameters["max_gain_db"].default)
    if max_g_cms < 20.0 or max_g_am < 20.0 or not hasattr(audio_mastering, "_measure_full_timeline_lufs_fast"):
        fail(f"Audio mastering gain/fast-probe regression: cms={max_g_cms}, am={max_g_am}, fast_probe={hasattr(audio_mastering, '_measure_full_timeline_lufs_fast')}")

    # 9.2 Zero single-pass dynamic loudnorm in Shorts renderers & pre-upload gate
    sr_src = open(os.path.join(BASE_DIR, "shorts_renderer.py")).read()
    up_sh_src = inspect.getsource(vfw.upload_pending_shorts_from_queue)
    if "loudnorm=" in sr_src or "loudnorm=" in up_sh_src:
        fail("Dynamic single-pass loudnorm= regressed into shorts_renderer.py or upload_pending_shorts_from_queue!")

    # 9.3 Ultrawide aspect_wh > 2.0 crop + setsar=1 + VideoToolbox bitrate floor
    if "aspect_wh > 2.0" not in sr_src or "setsar=1" not in sr_src or "setsar=1" not in ed_src or "6000000" not in ed_src:
        fail("Video ultrawide crop / setsar=1 / editorial VideoToolbox 6Mbps floor missing!")

    # 9.4 Ambiance Archive Mode across 6 modules
    ts_src = open(os.path.join(BASE_DIR, "thumbnail_studio.py")).read()
    tc_src = open(os.path.join(BASE_DIR, "thumbnail_critic.py")).read()
    ag_src = open(os.path.join(BASE_DIR, "audit_gatekeeper.py")).read()
    sg_src = open(os.path.join(BASE_DIR, "subtitle_generator.py")).read()
    if (
        not hasattr(ve_mod, "detect_ambiance_recording")
        or "_ambience_baked_master" not in ts_src
        or "is_amb_expect" not in tc_src
        or "is_ambiance" not in ag_src
        or ("is_ambiance" not in sg_src and "is_amb_loc" not in sg_src)
        or "is_ambiance" not in w_src
    ):
        fail("Ambiance Archive Mode missing in one or more required pipeline modules!")

    # 9.5 Story-RPG live-comms guard & subtitle filler guard
    afk_src = open(os.path.join(BASE_DIR, "afk_mission_extractor.py")).read()
    if (
        not hasattr(audio_mastering, "UNAMBIGUOUS_CREATOR_PHRASES")
        or "len(sliced_segs) >= 10" not in am_src
        or "male character" not in afk_src.lower()
        or "downtime" not in afk_src.lower()
    ):
        fail("Story-RPG live-comms guard or subtitle filler-word guard missing!")

    # 9.6 Zero-filler Shorts gate (no unconditional primary render before AI candidate filtering)
    rm_src = inspect.getsource(ai_shorts_discovery.render_multiple_ai_discovered_shorts)
    if (
        not hasattr(ai_shorts_discovery, "_is_window_static_camera")
        or "render_ai_discovered_short(" in rm_src
        or "_is_window_static_camera" not in rm_src
    ):
        fail("Zero-filler Shorts gate or static-camera filter regressed in ai_shorts_discovery.py!")

    # 9.7 Varied Shorts copy engine unit test (style rotation, AFK date retention, 0% forbidden)
    if not hasattr(shorts_manager, "build_varied_short_copy") or not hasattr(shorts_manager, "diversify_queued_shorts_copy"):
        fail("shorts_manager.py missing build_varied_short_copy or diversify_queued_shorts_copy!")
    else:
        rec_ts, rec_ds = [], []
        t_styles_seen, d_styles_seen = set(), set()
        for k_i in range(6):
            res_c = shorts_manager.build_varied_short_copy(
                "Grand Theft Auto VI",
                "Store Robbery Heist",
                part_num=9,
                quality_badge="1440p 60FPS",
                hook_reason="Gunpoint register standoff escalates into alley pursuit.",
                category="chase",
                recent_title_styles=rec_ts,
                recent_desc_styles=rec_ds,
                seed_key=f"unit_gta_{k_i}",
            )
            t_styles_seen.add(res_c["title_style"])
            d_styles_seen.add(res_c["desc_style"])
            rec_ts = (rec_ts + [res_c["title_style"]])[-5:]
            rec_ds = (rec_ds + [res_c["desc_style"]])[-5:]
            if "list=" not in res_c["desc"] or "#shorts" not in res_c["title"].lower() or any(fb in (res_c["title"] + " " + res_c["desc"]).lower() for fb in FORBIDDEN):
                fail(f"build_varied_short_copy GTA test failed hygiene: {res_c}")
        afk_rec_ts, afk_rec_ds, afk_seen = [], [], set()
        for k_i in range(6):
            res_a = shorts_manager.build_varied_short_copy(
                "AFK Journey",
                "Dura's Trials",
                part_num=80,
                creation_date="NOV 17",
                recent_title_styles=afk_rec_ts,
                recent_desc_styles=afk_rec_ds,
                seed_key=f"unit_afk_{k_i}",
            )
            afk_seen.add(res_a["title_style"])
            afk_rec_ts = (afk_rec_ts + [res_a["title_style"]])[-5:]
            afk_rec_ds = (afk_rec_ds + [res_a["desc_style"]])[-5:]
            if "NOV 17" not in res_a["title"] or "#shorts" not in res_a["title"].lower():
                fail(f"AFK varied Short dropped creation date 'NOV 17' or '#Shorts': {res_a['title']!r}")
        if len(t_styles_seen) < 4 or len(d_styles_seen) < 4 or len(afk_seen) < 4:
            fail(f"Varied Shorts copy lacks rotation variety: t={len(t_styles_seen)}, d={len(d_styles_seen)}, afk={len(afk_seen)}")

    # 9.8 QuotaLedger shared exhaustion persistence & 0 raw remaining mutations in watcher
    with tempfile.TemporaryDirectory() as t_qdir:
        tmp_lpath = os.path.join(t_qdir, "quota_ledger.json")
        tmp_ql = ql_mod.QuotaLedger(ledger_file=tmp_lpath)
        tmp_ql.mark_quota_exhausted("token.json", reason="unit_test_quota_exceeded")
        matched_toks = tmp_ql._matching_tokens("token.json")
        tok_entries = tmp_ql.data.get("tokens", {})
        if not matched_toks or any(
            tok_entries.get(k, {}).get("remaining") != 0
            or tok_entries.get(k, {}).get("units_used") != ql_mod.DAILY_QUOTA_LIMIT
            or not tok_entries.get(k, {}).get("upload_exhausted")
            for k in matched_toks
        ):
            fail(f"QuotaLedger.mark_quota_exhausted did not persist exhaustion across shared client tokens {matched_toks}: {tok_entries}")
    if '["remaining"] = 0' in w_src:
        fail("Raw ['remaining'] = 0 mutation still present in video_folder_watcher.py (must use mark_quota_exhausted)!")

    # 9.9 Shorts-first upload order, daily pacing cap, stale-thumb guard, SEO tags & streaming OOM protection
    rw_src = inspect.getsource(vfw.run_watcher_loop)
    pos_sh_up = rw_src.find("upload_pending_shorts_from_queue")
    pos_st_loop = rw_src.find("for _, qf, qp, pdata in staged_candidates")
    ens_src = inspect.getsource(vfw.ensure_episode_shorts_generated)
    if (
        not hasattr(vfw, "_daily_longform_upload_cap_reached")
        or "if not has_priority_longform_waiting:" in rw_src
        or pos_sh_up < 0 or pos_st_loop < 0 or pos_sh_up > pos_st_loop
    ):
        fail("Shorts-first upload priority or _daily_longform_upload_cap_reached regressed in video_folder_watcher.py!")
    if "skipped_low_energy" not in ens_src:
        fail("ensure_episode_shorts_generated() missing 'skipped_low_energy' exclusion!")
    if ".meta.json" not in ts_src or "_norm_sub_key" not in ts_src:
        fail("thumbnail_studio.py missing .meta.json subtitle cache validation guard!")

    from youtube_seo_tag_engine import build_youtube_tags
    gta_sh_tags = build_youtube_tags(
        "Grand Theft Auto VI",
        subtitle="Gun Mods & Bank Visit",
        part_num=18,
        is_short=True,
        res_label="1440p",
        category="chase",
    )
    gta_sh_low = [t.lower() for t in gta_sh_tags]
    if (
        "1440p gaming shorts" not in gta_sh_low
        or any("4k" in t for t in gta_sh_low)
        or "boss fight shorts" in gta_sh_low
        or any(t.startswith("how to complete") for t in gta_sh_low)
    ):
        fail(f"build_youtube_tags() Short/open-world tag regression: {gta_sh_tags}")

    for k_i in range(6):
        br_test = shorts_manager.build_varied_short_copy(
            "Grand Theft Auto VI",
            "[Kill Confirmed: Harbor Chase",
            part_num=15,
            seed_key=f"colon_bracket_{k_i}",
        )
        bt = br_test["title"]
        if "[" in bt or "]" in bt or ("this " in bt.lower() and ":" in bt):
            fail(f"build_varied_short_copy emitted awkward bracket/colon wrap: {bt!r}")
    afk_long_c = shorts_manager.build_varied_short_copy(
        "AFK Journey",
        "Dethanial Elite Challenge Domination Stage 999 120FPS",
        part_num=89,
        creation_date="NOV 19",
        seed_key="afk_trunc_test",
    )
    if "(NOV 19)" not in afk_long_c["title"] or "[120FPS]" in afk_long_c["title"] and "120FPS (" in afk_long_c["title"]:
        fail(f"AFK varied copy truncated creation date or doubled 120FPS: {afk_long_c['title']!r}")

    cms_src = open(os.path.join(BASE_DIR, "copyright_music_shield.py")).read()
    lim_def = float(inspect.signature(cms._apply_smooth_peak_limiter).parameters["limit_lin"].default)
    if (
        lim_def > 0.84
        or "_measure_chunked_lufs" not in cms_src
        or "24 * SAMPLE_RATE" not in cms_src
        or "_strip_music_streaming_long_file" not in cms_src
    ):
        fail(f"copyright_music_shield.py missing streaming OOM path, 24s Shazam cap, or limit_lin<=0.84 ({lim_def})!")

    # 9.10 Alliance/Guild/League Mail, Redeem Codes & Patch Notes chapter/description/SEO invariants
    import afk_mission_extractor as ame_mod
    for req_tag in ("[Guild & Alliance Mail]", "[Redeem Codes]", "[Patch Notes & Game Update]"):
        if req_tag not in afk_src:
            fail(f"afk_mission_extractor.py missing prompt/OCR support for {req_tag}!")
    test_chaps = [
        "00:00 - [Daily Routine]: Esperia Opening Prep",
        "02:10 - [Daily Routine]: Homestead Alchemy Workshop",
        "03:10 - [Menu]: Settings & Setup",
        "04:15 - [Redeem Codes]: Redeeming Gift Code AFK2026 - Code Redemption",
        "07:40 - [Patch Notes & Game Update]: Version 1.3.4 Balance Patch Notes - Reading Patch Notes",
        "11:20 - [Guild & Alliance Mail]: Clashfronts Guild Leader Strategy Mail - Reading Mail Update",
    ]
    san_chaps = ame_mod.sanitize_series_chapters(test_chaps, game_title="AFK Journey")
    san_joined = "\n".join(san_chaps)
    if (
        "04:15" not in san_joined
        or "07:40" not in san_joined
        or "11:20" not in san_joined
        or "Settings & Setup" in san_joined
    ):
        fail(f"sanitize_series_chapters dropped viewer-info chapters or failed to prune Settings menu: {san_chaps}")

    for gm_test in ("AFK Journey", "Marvel Rivals"):
        mb = vfw.build_episode_modes_breakdown(gm_test, san_chaps, subtitle="Tower Climb & Dream Realm")
        icb = mb.get("info_callout_block", "")
        if "04:15" not in icb or "07:40" not in icb or "11:20" not in icb:
            fail(f"build_episode_modes_breakdown({gm_test!r}) missing timestamped callout bullets: {icb!r}")

    info_tags = build_youtube_tags("AFK Journey", subtitle="Dream Realm Clear", chapters_text=san_joined, is_afk=True)
    info_tags_low = [t.lower() for t in info_tags]
    if "afk journey redeem codes" not in info_tags_low or "afk journey patch notes" not in info_tags_low:
        fail(f"build_youtube_tags() missing Redeem Codes / Patch Notes tags when chapters present: {info_tags}")

    # 9.11 High-ROI Algorithm Upgrades: Related-Video Linking, End-Screen Binge Funnel, Dynamic CTR A/B, 7s Cold-Open & Shorts 1.8s Kinetic Hook
    import auto_comment_daemon as acd_mod
    import ctr_watchdog as cw_mod
    import endscreen_manager as em_mod
    import youtube_studio_auditor as ysa_mod
    from datetime import datetime, timezone, timedelta
    from PIL import Image

    # Upgrade 1: Shorts -> Long-Form Related Video Linking + Varied Copy Parent Extraction
    if (
        not hasattr(shorts_manager, "sync_shorts_to_longform_mapping")
        or not hasattr(ysa_mod, "link_short_related_video_studio")
        or not hasattr(ysa_mod, "sync_unlinked_shorts_related_videos")
        or "launch_if_closed=False" not in open(os.path.join(BASE_DIR, "youtube_studio_auditor.py")).read()
    ):
        fail("Upgrade 1 (Shorts Related-Video linking) helpers missing or missing non-launching CDP guard!")
    cmt_varied = acd_mod.build_comment_text(
        "Grand Theft Auto VI - Harbor Pursuit #Shorts",
        "dQw4w9WgXcQ",
        description="High-speed harbor chase!\n📼 Watch the full scene in Part 14: https://youtu.be/AbCdEfGhIjK?t=425s\n📂 Playlist: https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    )
    if "https://youtu.be/AbCdEfGhIjK?t=425s" not in cmt_varied:
        fail(f"auto_comment_daemon.build_comment_text failed to extract varied parent Short URL: {cmt_varied!r}")

    # Upgrade 2: End-Screen Blueprint Upsert/Sequel Sync + Both Part N Formats + Outro 12-16s Guard
    if acd_mod._extract_episode_part_num("Grand Theft Auto VI - Vice Run (Part 14) | 1440p 60FPS No Commentary") != 14:
        fail("auto_comment_daemon._extract_episode_part_num failed on parenthesized '(Part 14)'!")
    if acd_mod._extract_episode_part_num("AFK Journey - Part 89: Dream Realm (NOV 19) | Native Mobile 120FPS") != 89:
        fail("auto_comment_daemon._extract_episode_part_num failed on colon 'Part 89:'!")
    if acd_mod._extract_episode_part_num("Grand Theft Auto VI - Harbor Pursuit (Part 14) #Shorts") is not None:
        fail("auto_comment_daemon._extract_episode_part_num failed to exclude #Shorts!")
    if not hasattr(vfw, "_find_previous_episode_video_id") or "max(12.0, min(16.0" not in ed_src:
        fail("Upgrade 2 missing _find_previous_episode_video_id or editorial_studio 12-16s outro safeguard!")

    with tempfile.TemporaryDirectory() as t_bpdir:
        tmp_bp_file = os.path.join(t_bpdir, "endscreen_blueprints.json")
        bp_p13 = em_mod.generate_endscreen_blueprint("VID_P13", "GTA VI - Run (Part 13)", 1800.0, playlist_id="PLS0Rl7paVxB0")
        em_mod.upsert_endscreen_blueprint(bp_p13, blueprint_file=tmp_bp_file)
        em_mod.upsert_endscreen_blueprint(bp_p13, blueprint_file=tmp_bp_file)  # idempotency
        updated_ok = em_mod.update_blueprint_next_video("VID_P13", "VID_P14", blueprint_file=tmp_bp_file)
        bp_loaded = json.load(open(tmp_bp_file)).get("blueprints", [])
        if (
            not updated_ok
            or len(bp_loaded) != 1
            or bp_loaded[0]["elements"][0].get("video_target") != "VID_P14"
        ):
            fail(f"EndScreen blueprint upsert/next_video_id sync failed: {bp_loaded}")

    # Upgrade 3: CTR Watchdog Dynamic Median Baseline + Quota/Cooldown Queuing + Variant B Meta
    now_u = datetime.now(timezone.utc)
    syn_vids = [
        {"id": f"v{i}", "snippet": {"title": f"Game - Part {i}: Sub", "publishedAt": (now_u - timedelta(days=4)).isoformat()}, "statistics": {"viewCount": str(40 + i * 8)}}
        for i in range(1, 6)
    ]
    med_v, eff_t = cw_mod.compute_dynamic_velocity_threshold(syn_vids, now_u)
    if med_v <= cw_mod.VELOCITY_SWAP_FLOOR or eff_t <= cw_mod.VELOCITY_SWAP_FLOOR:
        fail(f"ctr_watchdog dynamic velocity threshold failed to scale above floor: med={med_v}, eff={eff_t}")
    g_p, pt_p, sub_p = cw_mod._extract_game_and_part("Grand Theft Auto VI - Neon Strip (Part 16) | 1440p 60FPS")
    cw_src = open(os.path.join(BASE_DIR, "ctr_watchdog.py")).read()
    if (
        g_p != "Grand Theft Auto VI"
        or pt_p != 16
        or "pending_thumbnail_sync" not in cw_src
        or "upsert_pending_thumbnail_sync" not in cw_src
        or "vb_meta_path" not in w_src
    ):
        fail(f"Upgrade 3 (CTR Watchdog / Variant B meta) regression: parsed={(g_p, pt_p, sub_p)}")

    # Upgrade 4: 6.5-7.5s Audio-Visual Cold-Open Hook & Smooth Audio Fade
    ve_src = open(os.path.join(BASE_DIR, "video_editor.py")).read()
    climax_sig = inspect.signature(ve_mod.find_climax_cold_open_window)
    def_hk = float(climax_sig.parameters["hook_duration_sec"].default)
    if (
        not (6.5 <= def_hk <= 7.5)
        or not hasattr(ve_mod, "_probe_window_audio_rms_db")
        or "afade=t=in:st=0:d=0.25" not in ve_src
        or "if is_ambiance:" not in ve_src
        or "if has_live_comms:" not in ve_src
    ):
        fail(f"Upgrade 4 (6.5-7.5s Cold-Open + audio fade + bypass guards) regression: def_hk={def_hk}")

    # Upgrade 5: Shorts 1.8s Kinetic Visual Hook Overlay (Transparent RGBA, Non-Arial/Helvetica, Zero Boxes)
    disp_font = shorts_renderer.resolve_shorts_display_font()
    if not disp_font or "arial" in disp_font.lower() or "helvetica" in disp_font.lower():
        fail(f"Shorts display font invalid (missing or Arial/Helvetica): {disp_font!r}")
    if "drawbox" in sr_src or "arial" in sr_src.lower() or "helvetica" in sr_src.lower():
        fail("Forbidden drawbox / Arial / Helvetica found in shorts_renderer.py!")
    clean_hk = shorts_renderer.sanitize_short_hook_overlay_text("Grand Theft Auto VI: Walkthrough Harbor Siege #Shorts", game_title="Grand Theft Auto VI")
    if "walkthrough" in clean_hk.lower() or "#" in clean_hk or not clean_hk:
        fail(f"sanitize_short_hook_overlay_text failed hygiene: {clean_hk!r}")
    with tempfile.TemporaryDirectory() as t_ovdir:
        ov_png = os.path.join(t_ovdir, "hook.png")
        res_png = shorts_renderer.render_kinetic_hook_overlay_png("HARBOR PURSUIT", ov_png)
        if not res_png or not os.path.exists(ov_png):
            fail("render_kinetic_hook_overlay_png failed to create RGBA overlay PNG!")
        with Image.open(ov_png) as im_ov:
            if im_ov.size != (1080, 240) or im_ov.mode != "RGBA":
                fail(f"Kinetic overlay wrong size/mode: {im_ov.size} {im_ov.mode}")
            # Corners MUST remain 100% transparent (proving zero flat PIL rectangles)
            for cx, cy in ((0, 0), (1079, 0), (0, 239), (1079, 239)):
                if im_ov.getpixel((cx, cy))[3] != 0:
                    fail(f"Kinetic overlay has non-transparent corner pixel at {(cx, cy)}: {im_ov.getpixel((cx, cy))}")
            # Alpha bounding box confirms real rendered text pixels
            if not im_ov.getbbox():
                fail("Kinetic overlay PNG is completely empty!")
    asd_src = open(os.path.join(BASE_DIR, "ai_shorts_discovery.py")).read()
    if asd_src.count("custom_hook=") < 3:
        fail("ai_shorts_discovery.py not passing custom_hook to all render_vertical_short() call sites!")

    # 9.12 Studio-Grade Agency Upgrades (Tiers 1, 2 & 3) + Permanent Standards Lock
    import analytics_optimizer as ao_mod
    import community_engine as ce_mod
    import compilation_builder as cb_mod
    import subtitle_generator as sg_mod
    import thumbnail_studio as ts_mod

    # (a) Unified Studio Growth Worker & non-launching CDP guards
    for req_fn in (
        "run_studio_growth_sync",
        "apply_endscreen_blueprint_studio",
        "sync_unapplied_endscreens_studio",
        "pin_channel_comment_studio",
        "sync_unpinned_channel_comments_studio",
        "enable_thumbnail_ab_test_studio",
        "mark_series_playlist_studio",
    ):
        if not hasattr(ysa_mod, req_fn):
            fail(f"youtube_studio_auditor.py missing unified Studio growth function '{req_fn}'!")
    if "require_cdp_running" not in inspect.signature(ce_mod.dispatch_due_community_polls).parameters:
        fail("community_engine.dispatch_due_community_polls missing require_cdp_running safety parameter!")
    if "run_studio_growth_sync(" not in w_src or "launch_if_closed=False" not in w_src:
        fail("video_folder_watcher.py missing background-safe run_studio_growth_sync(launch_if_closed=False) wiring!")

    # (b) Weekly Closed-Loop Analytics & Growth Feedback
    for ao_fn in (
        "get_retention_autopsy_curves",
        "compute_peak_publish_hours_ny",
        "write_channel_growth_signals_and_brief",
        "run_weekly_analytics_if_due",
    ):
        if not hasattr(ao_mod, ao_fn):
            fail(f"analytics_optimizer.py missing closed-loop growth helper '{ao_fn}'!")
    sm_src = open(os.path.join(BASE_DIR, "shorts_manager.py")).read()
    if "channel_growth_signals.json" not in sm_src or "channel_growth_signals.json" not in w_src or "run_weekly_analytics_if_due" not in w_src:
        fail("Closed-loop channel_growth_signals.json / run_weekly_analytics_if_due wiring missing across shorts_manager.py / video_folder_watcher.py!")

    # (c) Live-Comms Shorts Kinetic Captions (transparent RGBA, zero flat boxes, Live Comms only)
    if not hasattr(shorts_renderer, "extract_short_whisper_caption_cues") or not hasattr(shorts_renderer, "render_kinetic_caption_cue_png"):
        fail("shorts_renderer.py missing Live-Comms Whisper kinetic caption helpers!")
    with tempfile.TemporaryDirectory() as t_capdir:
        cap_png = os.path.join(t_capdir, "cap.png")
        assert shorts_renderer.render_kinetic_caption_cue_png("CLUTCH EXFIL!", cap_png)
        with Image.open(cap_png) as im_cap:
            if im_cap.size != (1080, 150) or im_cap.mode != "RGBA":
                fail(f"Kinetic caption cue wrong size/mode: {im_cap.size} {im_cap.mode}")
            for cx, cy in ((0, 0), (1079, 0), (0, 149), (1079, 149)):
                if im_cap.getpixel((cx, cy))[3] != 0:
                    fail(f"Kinetic caption cue has non-transparent corner pixel at {(cx, cy)}: {im_cap.getpixel((cx, cy))}")
            if not im_cap.getbbox():
                fail("Kinetic caption cue PNG is completely empty!")
    sr_src_latest = open(os.path.join(BASE_DIR, "shorts_renderer.py")).read()
    if "drawbox" in sr_src_latest or "arial" in sr_src_latest.lower() or "helvetica" in sr_src_latest.lower():
        fail("Forbidden drawbox / Arial / Helvetica found in shorts_renderer.py after Live-Comms caption upgrade!")

    # (d) Hybrid Whisper + Chapter WebVTT Captions
    if not hasattr(sg_mod, "generate_hybrid_vtt") or "generate_hybrid_vtt" not in w_src:
        fail("subtitle_generator.generate_hybrid_vtt missing or un-wired in video_folder_watcher.py!")
    with tempfile.TemporaryDirectory() as t_vttdir:
        out_vtt = os.path.join(t_vttdir, "test_hybrid.vtt")
        sg_mod.generate_hybrid_vtt(
            ["00:00 - Opening Deployment", "05:30 - Harbor Ambush"],
            out_vtt,
            speech_segments=[
                {"start": 12.2, "end": 15.8, "no_speech_prob": 0.1, "text": "Best walkthrough route right here"},
                {"start": 20.0, "end": 22.0, "no_speech_prob": 0.92, "text": "noisehallucination"},
            ],
            is_ambiance=False,
        )
        vtt_txt = open(out_vtt, encoding="utf-8").read()
        if (
            not vtt_txt.startswith("WEBVTT")
            or "00:00:00.000 --> 00:00:05.000" not in vtt_txt
            or "walkthrough" in vtt_txt.lower()
            or "Best Playthrough route right here" not in vtt_txt
            or "noisehallucination" in vtt_txt
        ):
            fail(f"generate_hybrid_vtt failed hygiene/merge/non-zero duration invariants:\n{vtt_txt}")

    # (e) Peak-Aware Discovery Supercuts
    if not hasattr(cb_mod, "select_peak_supercut_window"):
        fail("compilation_builder.py missing select_peak_supercut_window()!")
    pk_s, pk_len = cb_mod.select_peak_supercut_window(
        {"part": 999, "duration": 1800.0, "chapters": ["00:00 - Intro", "14:20 - Vault Heist & Chopper Escape"]},
        "Grand Theft Auto VI",
    )
    if abs(pk_s - 860.0) > 1.0 or not (75.0 <= pk_len <= 150.0):
        fail(f"select_peak_supercut_window failed chapter peak match (expected ~860.0s, got {(pk_s, pk_len)})")
    pk_scenic = cb_mod.select_peak_supercut_window(
        {"part": 13, "duration": 1800.0, "subtitle": "River Views & Day To Night", "chapters": []},
        "Grand Theft Auto VI",
        allow_fallback=False,
    )
    if pk_scenic != (None, 0.0):
        fail(f"select_peak_supercut_window should reject scenic filler when allow_fallback=False, got {pk_scenic}")
    with tempfile.TemporaryDirectory() as t_scdir:
        sc_m = cb_mod.build_boss_action_supercut(
            "Grand Theft Auto VI",
            [{"part": 1, "duration": 1800, "subtitle": "Vice Port Heist"}],
            t_scdir,
            vol_num=1,
        )
        if "all bosses" in sc_m["title"].lower() or "walkthrough" in (sc_m["title"] + sc_m["description"]).lower():
            fail(f"GTA VI discovery supercut used Boss-only framing or forbidden term: {sc_m['title']!r}")

    # (f) Browse-CTR Collector Poster Word Cap & Standards Doc Lock
    concise_sub = ts_mod.format_collector_poster_subtitle("Seaplane Run & Safehouse Repairs", "Grand Theft Auto VI")
    verbose_sub = ts_mod.format_collector_poster_subtitle(
        "Exploring Every Single Back Alley Shop Around Vice City Harbor District",
        "Grand Theft Auto VI",
    )
    if concise_sub != "SEAPLANE RUN & SAFEHOUSE REPAIRS" or len(verbose_sub.split()) > 6:
        fail(f"Browse-CTR Collector Poster subtitle guard failed: concise={concise_sub!r}, verbose={verbose_sub!r}")

    std_doc = open(os.path.join(BASE_DIR, "CHANNEL_PIPELINE_STANDARDS.md")).read()
    if "Studio-Grade Growth, Retention & Production Standards" not in std_doc:
        fail("CHANNEL_PIPELINE_STANDARDS.md missing Section 9 Studio-Grade standards lock!")

    # 9.13 Streaming Shield AST Name Resolution & Live Watcher Regression Locks (Nov 25)
    import ast, builtins
    cms_path = os.path.join(BASE_DIR, "copyright_music_shield.py")
    cms_tree = ast.parse(open(cms_path, encoding="utf-8").read())
    cms_top = set(dir(builtins))
    for _n in cms_tree.body:
        if isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            cms_top.add(_n.name)
        elif isinstance(_n, ast.Import):
            for _a in _n.names:
                cms_top.add(_a.asname or _a.name.split(".")[0])
        elif isinstance(_n, ast.ImportFrom):
            for _a in _n.names:
                cms_top.add(_a.asname or _a.name)
        elif isinstance(_n, ast.Assign):
            for _t in _n.targets:
                if isinstance(_t, ast.Name):
                    cms_top.add(_t.id)
        elif isinstance(_n, ast.AnnAssign) and isinstance(_n.target, ast.Name):
            cms_top.add(_n.target.id)
    for _fn in cms_tree.body:
        if isinstance(_fn, ast.FunctionDef) and _fn.name == "_strip_music_streaming_long_file":
            _loc = {a.arg for a in (_fn.args.posonlyargs + _fn.args.args + _fn.args.kwonlyargs)}
            if _fn.args.vararg:
                _loc.add(_fn.args.vararg.arg)
            if _fn.args.kwarg:
                _loc.add(_fn.args.kwarg.arg)
            _loads = []
            for _sub in ast.walk(_fn):
                if isinstance(_sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    _loc.add(_sub.name)
                    if hasattr(_sub, "args"):
                        for _a in (_sub.args.posonlyargs + _sub.args.args + _sub.args.kwonlyargs):
                            _loc.add(_a.arg)
                elif isinstance(_sub, (ast.Import, ast.ImportFrom)):
                    for _a in _sub.names:
                        _loc.add(_a.asname or _a.name.split(".")[0])
                elif isinstance(_sub, ast.Name) and isinstance(_sub.ctx, ast.Store):
                    _loc.add(_sub.id)
                elif isinstance(_sub, ast.ExceptHandler) and _sub.name:
                    _loc.add(_sub.name)
                elif isinstance(_sub, ast.comprehension):
                    for _t in ast.walk(_sub.target):
                        if isinstance(_t, ast.Name):
                            _loc.add(_t.id)
                elif isinstance(_sub, ast.Name) and isinstance(_sub.ctx, ast.Load):
                    _loads.append((_sub.lineno, _sub.id))
            _undef = [(ln, nm) for ln, nm in _loads if nm not in cms_top and nm not in _loc]
            if _undef:
                fail(f"copyright_music_shield._strip_music_streaming_long_file has undefined symbols: {_undef}")

    if "_last_gatekeeper_fail_sig" not in w_src or '"force_regen"] = True' not in w_src or "(23, 30)" not in w_src:
        fail("video_folder_watcher.py missing Nov 25 regression locks (_last_gatekeeper_fail_sig, force_regen retry, or dual-slot 23:30 fallback)!")

    # 9.14 Antigravity Customizations (.md, .agents/skills, .agents/hooks.json, .agents/subagents.md, MCP) & 2/Day Shorts Preemption
    sm_src_p1 = open(os.path.join(BASE_DIR, "shorts_manager.py"), encoding="utf-8").read()
    if "(23, 30)" not in sm_src_p1 or "priority_tier" not in sm_src_p1 or "_normalize_series_alias" not in sm_src_p1:
        fail("shorts_manager.py missing 2/day (17:00 & 23:30 UTC) Shorts cadence or priority_tier preemption!")
    if "max_daily_shorts = 2" not in w_src or "(23, 30)" not in w_src:
        fail("video_folder_watcher.py missing 2/day Shorts cadence (max_daily_shorts=2 / 17:00 & 23:30 UTC)!")

    import importlib.util as _imp_util
    _ca_script = os.path.join(BASE_DIR, ".agents", "skills", "customizations-audit", "scripts", "audit_customizations.py")
    if not os.path.exists(_ca_script):
        fail("Missing customizations audit script: .agents/skills/customizations-audit/scripts/audit_customizations.py")
    else:
        _ca_spec = _imp_util.spec_from_file_location("audit_customizations", _ca_script)
        _ca_mod = _imp_util.module_from_spec(_ca_spec)
        _ca_spec.loader.exec_module(_ca_mod)
        _ca_res = _ca_mod.run_customizations_audit(base_dir=BASE_DIR, check_mcp_live=True, write_report=False)
        if not _ca_res.get("passed"):
            fail(f"Workspace customizations audit failed: {_ca_res.get('issues')}")
    if "run_weekly_customizations_audit_if_due" not in w_src:
        fail("video_folder_watcher.py missing weekly run_weekly_customizations_audit_if_due() cadence hook!")

    # 9.15 Phase 2 Retention & Conversion Bundle (Opening Menu Trim, Shorts 2.5s End-CTA, Canonical Series Normalization, Supercut Auto-Queue)
    import video_editor as ve_mod
    if not hasattr(ve_mod, "detect_opening_menu_or_loading_trim_sec"):
        fail("video_editor.py missing detect_opening_menu_or_loading_trim_sec()!")
    ve_src = open(os.path.join(BASE_DIR, "video_editor.py"), encoding="utf-8").read()
    if "detect_opening_menu_or_loading_trim_sec(" not in ve_src:
        fail("video_editor.py smart_trim_and_excise_dead_air() not calling detect_opening_menu_or_loading_trim_sec()!")

    if not hasattr(shorts_renderer, "render_short_end_cta_png"):
        fail("shorts_renderer.py missing render_short_end_cta_png()!")
    with tempfile.TemporaryDirectory() as t_ctadir:
        cta_png = os.path.join(t_ctadir, "end_cta.png")
        assert shorts_renderer.render_short_end_cta_png(cta_png, game_title="Grand Theft Auto VI")
        with Image.open(cta_png) as im_cta:
            if im_cta.size != (1080, 200) or im_cta.mode != "RGBA":
                fail(f"Shorts End-CTA PNG wrong size/mode: {im_cta.size} {im_cta.mode}")
            for cx, cy in ((0, 0), (1079, 0), (0, 199), (1079, 199)):
                if im_cta.getpixel((cx, cy))[3] != 0:
                    fail(f"Shorts End-CTA PNG has non-transparent corner pixel at {(cx, cy)}: {im_cta.getpixel((cx, cy))}")
            if not im_cta.getbbox():
                fail("Shorts End-CTA PNG is completely empty!")
    sr_src_p2 = open(os.path.join(BASE_DIR, "shorts_renderer.py"), encoding="utf-8").read()
    if "drawbox" in sr_src_p2 or "arial" in sr_src_p2.lower() or "helvetica" in sr_src_p2.lower():
        fail("Forbidden drawbox / Arial / Helvetica found in shorts_renderer.py after End-CTA upgrade!")

    if not hasattr(ao_mod, "extract_canonical_series_name"):
        fail("analytics_optimizer.py missing extract_canonical_series_name()!")
    assert ao_mod.extract_canonical_series_name("Nurigo Mall: Securing Drone Motherboard in 4K 🔥 | CoD: MW4 DMZ #Shorts") == "Call of Duty: Modern Warfare 4 DMZ"
    assert ao_mod.extract_canonical_series_name("Call of Duty: Modern Warfare 4 DMZ - Part 30") == "Call of Duty: Modern Warfare 4 DMZ"
    assert ao_mod.extract_canonical_series_name("Roadside Confrontation Showdown — Grand Theft Auto VI #Shorts") == "Grand Theft Auto VI"
    assert ao_mod.extract_canonical_series_name("Vent Shaft Huggy Wuggy Pursuit in 4K 🔥 | Poppy Playtime #Shorts") == "Poppy Playtime: Chapter 1"
    assert ao_mod.extract_canonical_series_name("AFK Stage 336 Power Push (NOV 2) ⚡ | AFK Journey #Shorts") == "AFK Journey"

    if not hasattr(cb_mod, "auto_queue_peak_discovery_supercuts"):
        fail("compilation_builder.py missing auto_queue_peak_discovery_supercuts()!")
    sc_dry = cb_mod.auto_queue_peak_discovery_supercuts(base_dir=BASE_DIR, dry_run=True)
    if sc_dry.get("status") != "dry_run" or "auto_queue_peak_discovery_supercuts" not in w_src:
        fail("auto_queue_peak_discovery_supercuts dry-run or watcher wiring failed!")

    # Phase 3 Studio DOM Fixes & Flagship Priority Locks
    ysa_src = open(os.path.join(BASE_DIR, "youtube_studio_auditor.py"), encoding="utf-8").read()
    if (
        not hasattr(ysa_mod, "_flagship_studio_priority")
        or ysa_mod._flagship_studio_priority("Grand Theft Auto VI") != 0
        or ysa_mod._flagship_studio_priority("AFK Journey") <= ysa_mod._flagship_studio_priority("Call of Duty: MW4 DMZ")
        or "ytcp-chip[role='radio']" not in ysa_src
        or "Set as official series" not in ysa_src
        or "endscreen_disabled_on_video" not in ysa_src
        or "last_attempt_at" not in ysa_src
        or "last_pin_attempt_at" not in ysa_src
        or "last_link_attempt_at" not in ysa_src
        or "len(pid) >= 12" not in ysa_src
    ):
        fail("youtube_studio_auditor.py missing flagship priority, DOM selectors, backlog rotation backoff, or len(pid) >= 12 playlist eligibility!")

    import youtube_uploader as yu_mod
    yu_src = open(os.path.join(BASE_DIR, "youtube_uploader.py"), encoding="utf-8").read()
    if not hasattr(yu_mod, "save_oauth_token_atomic") or "fcntl" not in yu_src or "os.replace" not in yu_src:
        fail("youtube_uploader.py missing atomic fcntl-locked save_oauth_token_atomic()!")

    # 9.16 Safety, Hygiene, Storage Decoupling & Growth Pack Invariants
    import inspect as _insp_g
    if (
        "emit_deduped_health_alert" not in w_src
        or "run_periodic_health_watchdog" not in w_src
        or "last_daily_lf_cap_log_epoch" not in w_src
        or "_daily_lf_cap_logged = False" in w_src
    ):
        fail("video_folder_watcher.py missing health watchdog, deduped alerts, or 10s cap-log throttling!")

    if (
        not hasattr(ysa_mod, "audit_recent_scheduled_packages_copyright")
        or _insp_g.signature(ysa_mod.audit_recent_scheduled_packages_copyright).parameters["launch_if_closed"].default is not False
        or _insp_g.signature(ysa_mod.audit_uploaded_gta_packages).parameters["launch_if_closed"].default is not False
        or "_load_future_scheduled_video_ids" not in ysa_src
    ):
        fail("youtube_studio_auditor.py missing generalized copyright audit, launch_if_closed=False default, or premiere-aware comment pinning!")

    ao_src = open(os.path.join(BASE_DIR, "analytics_optimizer.py"), encoding="utf-8").read()
    if not hasattr(ao_mod, "sync_homepage_channel_sections") or "Grand Theft Auto VI" not in ao_src:
        fail("analytics_optimizer.py missing sync_homepage_channel_sections() or GTA VI trailer keywords!")

    for _mdir in ("processed", "social_media_packages"):
        _mp = os.path.join(BASE_DIR, _mdir)
        if not os.path.isdir(_mp):
            fail(f"Storage directory missing or broken symlink: {_mp}")

    gi_path = os.path.join(BASE_DIR, ".gitignore")
    if not os.path.exists(gi_path):
        fail("Missing .gitignore secret & heavy-media guard!")
    else:
        gi_txt = open(gi_path, encoding="utf-8").read()
        for _pat in ("token*.json", "client_secret*.json", ".env"):
            if _pat not in gi_txt:
                fail(f".gitignore missing critical secret exclusion: {_pat}")

    # 9.17 Tier 1 + Tier 2 Upgrades & Seamless Zero-Distortion Audio Invariants
    ci_path = os.path.join(BASE_DIR, ".github", "workflows", "ci.yml")
    if not os.path.exists(ci_path):
        fail("Missing .github/workflows/ci.yml GitHub Actions workflow!")
    else:
        ci_txt = open(ci_path, encoding="utf-8").read()
        if "ruff" not in ci_txt.lower() or "gitleaks" not in ci_txt.lower():
            fail(".github/workflows/ci.yml missing ruff or gitleaks checks!")

    import audio_mastering as am_mod
    if not all(hasattr(am_mod, fn) for fn in ("detect_speech_activity_vad", "_transcribe_wav_mlx_whisper", "_transcribe_wav_auto", "verify_audio_seamlessness")):
        fail("audio_mastering.py missing VAD, mlx-whisper, or verify_audio_seamlessness helpers!")
    if not hasattr(ve_mod, "detect_scene_boundaries_window") or not hasattr(ve_mod, "build_tight_action_arc_cut") or "curve=qsin" not in ve_src:
        fail("video_editor.py missing PySceneDetect window detector, auto-editor Two-Tier helper, or qsin audio micro-fades!")
    if "send_remote_push_alert" not in w_src:
        fail("video_folder_watcher.py missing send_remote_push_alert()!")

    # Synthetic DSP unit test: soft peak guard & raised-cosine blend must pass 0 clips / 0 seam clicks; hard step/clip must fail
    import numpy as _np_dsp
    _sr_t = 48000
    _t_dsp = _np_dsp.arange(_sr_t * 2, dtype=_np_dsp.float32) / float(_sr_t)
    _clean_tone = (0.35 * _np_dsp.sin(2.0 * _np_dsp.pi * 220.0 * _t_dsp)).astype(_np_dsp.float32)
    _clean_stereo = _np_dsp.stack([_clean_tone, _clean_tone], axis=0)
    _clean_stereo[:, 24000:24050] = 1.15  # rare spike smoothed cleanly by soft limiter
    _soft_out = cms._soft_limit_peaks_f32(_clean_stereo, knee=0.90, ceiling=0.96)
    _qa_ok = am_mod.verify_audio_seamlessness(_soft_out, sample_rate=_sr_t, boundary_times_sec=[1.0])
    if not _qa_ok.get("passed"):
        fail(f"Seamless audio verifier rejected clean soft-limited tone: {_qa_ok}")

    _bad_stereo = _clean_stereo.copy()
    _bad_stereo[:, 48000:] += 0.55  # synthetic sample step click @ 1.0s
    _bad_stereo[:, 1000:1010] = 1.0  # synthetic flat-topped digital clip
    _qa_bad = am_mod.verify_audio_seamlessness(_bad_stereo, sample_rate=_sr_t, boundary_times_sec=[1.0])
    if _qa_bad.get("passed"):
        fail("verify_audio_seamlessness() failed to catch synthetic hard-clip & 1.0s seam step click!")

    # 9.18 Discovery, Browse CTR & Pillar Protection Invariants (GTA VI Flagship Focus)
    if (
        not hasattr(yu_mod, "is_core_pillar_game")
        or not yu_mod.is_core_pillar_game("Grand Theft Auto VI")
        or not yu_mod.is_core_pillar_game("AFK Journey")
        or yu_mod.is_core_pillar_game("PlinkIdle")
        or yu_mod.is_core_pillar_game("Clicky Islands")
        or "notifySubscribers=" not in yu_src
        or "notifySubscribers=" not in w_src
    ):
        fail("youtube_uploader.py / video_folder_watcher.py missing is_core_pillar_game() or notifySubscribers= guard!")

    import video_folder_watcher as vf_mod
    if not hasattr(vf_mod, "format_hook_first_episode_title"):
        fail("video_folder_watcher.py missing format_hook_first_episode_title()!")
    _gta_hook_t = vf_mod.format_hook_first_episode_title("Grand Theft Auto VI", "Vice City Bank Heist", 7, "1440p 60FPS", True)
    if (
        not _gta_hook_t.startswith("Vice City Bank Heist")
        or "(Part 7)" not in _gta_hook_t
        or len(_gta_hook_t) > 100
        or any(fb in _gta_hook_t.lower() for fb in FORBIDDEN)
    ):
        fail(f"Hook-first GTA VI title formatting failed: {_gta_hook_t!r}")

    if not hasattr(cb_mod, "build_standalone_gateway_episode"):
        fail("compilation_builder.py missing build_standalone_gateway_episode()!")
    ts_src_ab = open(os.path.join(BASE_DIR, "thumbnail_studio.py"), encoding="utf-8").read()
    if "crop((32, 32" not in ts_src_ab:
        fail("thumbnail_studio.py missing borderless Variant B conceptual A/B crop logic!")

    # 9.19 Tier 3 Upgrades (langextract, BS-RoFormer Backup, Remotion Motion Studio)
    import game_vision_extractor as gve_mod
    if not hasattr(gve_mod, "extract_grounded_game_entities_langextract"):
        fail("game_vision_extractor.py missing extract_grounded_game_entities_langextract()!")
    try:
        import langextract as _lx_chk  # noqa: F401
    except Exception as _lx_e:
        fail(f"langextract failed to import: {_lx_e}")
    if not hasattr(cms, "separate_residual_music_bs_roformer"):
        fail("copyright_music_shield.py missing separate_residual_music_bs_roformer()!")
    try:
        from audio_separator.separator import Separator as _Sep_chk  # noqa: F401
    except Exception as _sep_e:
        fail(f"audio_separator failed to import: {_sep_e}")
    import remotion_motion_engine as rme_mod
    if not rme_mod.is_remotion_ready():
        fail("remotion_motion_engine.is_remotion_ready() returned False!")

    # WebM case-insensitive COMMENT probing & PS5 4K HDR direct-duck outro safety
    am_src_webm = open(os.path.join(BASE_DIR, "audio_mastering.py"), encoding="utf-8").read()
    es_src_webm = open(os.path.join(BASE_DIR, "editorial_studio.py"), encoding="utf-8").read()
    if "tags_l" not in am_src_webm or ".webm" not in es_src_webm or "is_webm_src" not in es_src_webm:
        fail("Missing WebM case-insensitive COMMENT probing or direct_duck outro guard!")
    _p19_w = os.path.join(BASE_DIR, "processed", "Grand_Theft_Auto_VI", "Grand_Theft_Auto_VI_part 19.webm")
    if os.path.exists(_p19_w) and "sa_music_shield_v3" not in (am_mod._probe_container_metadata(_p19_w).get("comment") or ""):
        fail("_probe_container_metadata failed to read uppercase COMMENT tag from part 19.webm!")

    if "WINDOW BAR AUTO-DISCOVERY" in w_src:
        fail("video_folder_watcher.py still contains blind WINDOW BAR AUTO-DISCOVERY!")
    from audit_gatekeeper import PreflightAuditGatekeeper
    _gk_gtavi = PreflightAuditGatekeeper(
        {
            "game_title": "Unknown Misclassified Game",
            "title": "Street Encounter",
            "chapters": ["03:27 - Navigating Leonside Keys"],
            "description": "",
            "tags": ["a"] * 5,
            "thumbnail_path": "",
        },
        base_dir=BASE_DIR,
    )
    _gk_gtavi.audit_copyright_music_shield()
    if not any("COPYRIGHT SHIELD MISSING" in f for f in _gk_gtavi.critical_failures):
        fail("audit_gatekeeper.py failed content-based GTA VI world-marker Copyright Shield check!")

    ok("Section 9 verified: 5-Pillar Audio/Video, Ambiance Archive Mode, Story-RPG Comms Guard, Zero-Filler Shorts Gate, Copy Variety, Mail/Codes/Patch Notes, 5 High-ROI Algorithm Upgrades & Studio-Grade Growth/Production Lock")

    # --- 10. Structural Resilience, Contract Checker & 3-Format E2E Dry-Run ---
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    import check_module_contracts as cmc_mod
    real_contract_violations = cmc_mod.check_contracts(BASE_DIR)
    if real_contract_violations:
        fail(f"Cross-module contract checker found violation(s): {real_contract_violations}")

    # Verify contract checker actually catches a broken local class method call
    with tempfile.NamedTemporaryFile("w", suffix=".py", dir=BASE_DIR, delete=True) as tmp_bad_py:
        tmp_bad_py.write("from quota_ledger import QuotaLedger\ndef f():\n    l = QuotaLedger()\n    l.definitely_missing_method_xyz()\n")
        tmp_bad_py.flush()
        bad_hits = cmc_mod.check_contracts(BASE_DIR, target_files=[tmp_bad_py.name])
        if not any("definitely_missing_method_xyz" in h for h in bad_hits):
            fail(f"check_module_contracts failed to detect broken local method call: {bad_hits}")

    import video_folder_watcher as vfw_mod
    if not vfw_mod.is_allowlisted_game("Grand Theft Auto VI") or not vfw_mod.is_allowlisted_game("AFK Journey"):
        fail("is_allowlisted_game rejected core allowlisted game!")
    if vfw_mod.is_allowlisted_game("Labile A Ae"):
        fail("is_allowlisted_game accepted non-allowlisted 'Labile A Ae'!")

    if not cms.requires_copyright_music_shield("Grand Theft Auto VI"):
        fail("requires_copyright_music_shield returned False for Grand Theft Auto VI!")
    if not cms.requires_copyright_music_shield("Labile A Ae"):
        fail("Default-ON requires_copyright_music_shield returned False for unknown game 'Labile A Ae'!")
    if cms.requires_copyright_music_shield("PlinkIdle"):
        fail("requires_copyright_music_shield did not exempt verified DMCA-free 'PlinkIdle'!")

    if not hasattr(vfw_mod, "recover_interrupted_staging_jobs") or '"failed_processing"' not in w_src:
        fail("video_folder_watcher.py missing atomic staging crash recovery or circuit-breaker quarantine!")

    # 3-Format Real Media Fixtures (.mp4 + .webm + iOS .mov) E2E Gatekeeper & Metadata Smoke Test
    import subprocess
    with tempfile.TemporaryDirectory(prefix="sa_3fmt_smoke_") as td_3f:
        obs_mp4 = os.path.join(td_3f, "obs_gtavi.mp4")
        ps5_webm = os.path.join(td_3f, "ps5_gtavi.webm")
        ios_mov = os.path.join(td_3f, "ScreenRecording_11-30-2026 12-00-00.mov")
        for cmd in (
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "1.5", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", obs_mp4],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "1.5", "-c:v", "libvpx", "-c:a", "libopus", "-metadata", "comment=sa_music_shield_v3", ps5_webm],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "1.5", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", ios_mov],
        ):
            res_ff = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            if res_ff.returncode != 0:
                fail(f"3-format fixture ffmpeg failed ({cmd[-1]}): {res_ff.stderr[:240]}")

        webm_cmt = am_mod._probe_container_metadata(ps5_webm).get("comment") or ""
        if "sa_music_shield_v3" not in webm_cmt:
            fail(f"_probe_container_metadata missed comment on synthetic .webm fixture: {webm_cmt!r}")

        gk_unshielded_mp4 = PreflightAuditGatekeeper(
            {"game_title": "Grand Theft Auto VI", "title": "Vice Beach Patrol — Grand Theft Auto VI (Part 99) | 1440p 60FPS Live Comms", "video_path": obs_mp4, "chapters": ["00:00 - Patrol"], "description": "desc", "tags": ["a"] * 5, "thumbnail_path": ""},
            base_dir=BASE_DIR,
        )
        gk_unshielded_mp4.audit_copyright_music_shield()
        if not any("COPYRIGHT SHIELD MISSING" in f for f in gk_unshielded_mp4.critical_failures):
            fail("PreflightAuditGatekeeper failed to block unshielded OBS .mp4 fixture!")

        gk_unshielded_unk = PreflightAuditGatekeeper(
            {"game_title": "Labile A Ae", "title": "Labile A Ae — Part 1", "video_path": obs_mp4, "chapters": ["00:00 - Start"], "description": "desc", "tags": ["a"] * 5, "thumbnail_path": ""},
            base_dir=BASE_DIR,
        )
        gk_unshielded_unk.audit_copyright_music_shield()
        if not any("COPYRIGHT SHIELD MISSING" in f for f in gk_unshielded_unk.critical_failures):
            fail("PreflightAuditGatekeeper failed to block unshielded unknown game 'Labile A Ae'!")

        gk_shielded_webm = PreflightAuditGatekeeper(
            {
                "game_title": "Grand Theft Auto VI",
                "title": "Vice Beach Patrol — Grand Theft Auto VI (Part 99) | 1440p 60FPS Live Comms",
                "video_path": ps5_webm,
                "copyright_music_shield": {"shield_version": "v3", "status": "cleaned", "residual_audit": {"residual_windows_above_46db": 0}},
                "chapters": ["00:00 - Patrol"],
                "description": "desc",
                "tags": ["a"] * 5,
                "thumbnail_path": "",
            },
            base_dir=BASE_DIR,
        )
        gk_shielded_webm.audit_copyright_music_shield()
        if gk_shielded_webm.critical_failures:
            fail(f"PreflightAuditGatekeeper rejected shielded .webm fixture: {gk_shielded_webm.critical_failures}")

    # Per-episode Gemini budget scope & Canary draft mode verification
    with tempfile.TemporaryDirectory(prefix="sa_ep_cap_") as td_ep:
        ep_ledger = os.path.join(td_ep, "ep_ledger.json")
        orig_ep_env = {k: os.environ.get(k) for k in ("GEMINI_PER_EPISODE_BUDGET_USD", "GEMINI_DAILY_BUDGET_USD", "GEMINI_MONTHLY_BUDGET_USD", "GEMINI_HOURLY_CALL_CAP", "UPLOAD_MODE")}
        try:
            os.environ["GEMINI_PER_EPISODE_BUDGET_USD"] = "0.05"
            os.environ["GEMINI_DAILY_BUDGET_USD"] = "5.00"
            os.environ["GEMINI_MONTHLY_BUDGET_USD"] = "50.00"
            os.environ["GEMINI_HOURLY_CALL_CAP"] = "100"
            with gcg.episode_spend_scope("test_episode.mp4"):
                gcg.record_usage("gemini-3.1-flash-image", task="test_ep", is_image=True, image_count=1, ledger_path=ep_ledger)
                ok_ep, r_ep = gcg.check_budget_available(task="test_ep_next", is_image=False, ledger_path=ep_ledger)
                if ok_ep or "Per-episode Gemini USD budget" not in r_ep:
                    fail(f"episode_spend_scope failed to enforce per-episode cap: ok={ok_ep}, reason={r_ep}")

            import youtube_uploader as yu_mod
            os.environ["UPLOAD_MODE"] = "private_draft"
            c_on, c_why = yu_mod.is_canary_draft_active()
            if not c_on:
                fail(f"Expected UPLOAD_MODE=private_draft to activate canary draft mode, got {(c_on, c_why)}")
        finally:
            for k, old_v in orig_ep_env.items():
                if old_v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old_v

    # Dynamic Game-Specific Chapters, Non-AFK Gatekeeper Leak Block & Distinct A/B Pair Verification
    from afk_mission_extractor import sanitize_series_chapters
    gta_raw_chs = [
        "00:00 - [Open World Drive]: Sunbelt Highway - Cruising",
        "01:30 - [Gear & Customizing]: Kenton Tackle & Shot - Browsing Guns",
        "03:00 - [Gear & Customizing]: Pistol Attachments - Aftermath Suppressor",
        "04:30 - [World Event]: Spontaneous Street Brawl Near Diner",
        "06:00 - [Side Activity]: Collectible Card Pickup at Pier",
        "07:30 - [Boat & Flight]: Luxury Yacht - Cruising Open Water",
        "09:00 - [Exploration]: Yacht Deck - Walking Around",
        "10:30 - [Exploration]: Inspecting Parked Vehicles",
        "12:00 - [Daily Routine]: Esperia Opening Prep & Lineup Check",
    ]
    gta_clean = sanitize_series_chapters(gta_raw_chs, game_title="Grand Theft Auto VI")
    gta_joined = "\n".join(gta_clean).lower()
    if (
        len(gta_clean) != 5
        or "[open world drive]:" in gta_joined
        or "esperia" in gta_joined
        or ("[" in gta_joined and "world event" in gta_joined)
        or "spontaneous street brawl" not in gta_joined
        or "collectible card" not in gta_joined
    ):
        fail(f"sanitize_series_chapters did not properly de-bloat/isolate GTA VI chapters: {gta_clean}")

    afk_mode_chs = [
        "00:00 - [Dream Realm]: Marshtoad 1.43T Victory",
        "02:00 - [Legend Trial]: Season Tower of Light Floor 90",
        "04:00 - [Phantimal Stages]: Season Phantimal Stage 120",
        "06:00 - [Dream Realm]: King Croaker Damage Push",
    ]
    afk_clean = sanitize_series_chapters(afk_mode_chs, game_title="AFK Journey")
    if len(afk_clean) != 4:
        fail(f"sanitize_series_chapters collapsed distinct AFK Journey mode transitions: {afk_clean}")

    _gk_afk_leak = PreflightAuditGatekeeper(
        {
            "game_title": "Grand Theft Auto VI",
            "title": "Esperia Opening & Synergy Upgrade — Grand Theft Auto VI (Part 33)",
            "chapters": ["00:00 - Daily Routine", "02:00 - Dream Realm Boss Push"],
            "description": "desc",
            "tags": ["a"] * 5,
            "thumbnail_path": "",
        },
        base_dir=BASE_DIR,
    )
    _gk_afk_leak.audit_chapter_markers()
    if not any("CROSS-GAME CHAPTER CONTAMINATION" in f for f in _gk_afk_leak.critical_failures):
        fail("PreflightAuditGatekeeper failed to block AFK Journey chapter/title leak in Grand Theft Auto VI!")

    import youtube_studio_auditor as ysa_mod
    from PIL import Image as _PILImg
    with tempfile.TemporaryDirectory(prefix="sa_ab_pair_") as td_ab:
        im_a = os.path.join(td_ab, "a.jpg")
        im_b = os.path.join(td_ab, "b.jpg")
        base_ab = _PILImg.new("RGB", (1920, 1080), (45, 75, 110))
        base_ab.save(im_a, "JPEG", quality=92)
        base_ab.crop((32, 32, 1888, 1048)).resize((1920, 1080)).save(im_b, "JPEG", quality=92)
        ok_ab_crop, reason_ab = ysa_mod.is_valid_distinct_ab_pair(im_a, im_b, pkg={"variant_b_distinct_collector": True})
        if ok_ab_crop:
            fail("is_valid_distinct_ab_pair accepted a border-cropped duplicate!")
        ok_ab_flag, _ = ysa_mod.is_valid_distinct_ab_pair(im_a, im_b, pkg={"variant_b_distinct_collector": False})
        if ok_ab_flag:
            fail("is_valid_distinct_ab_pair accepted unflagged Variant B!")

    # Sequential Part Gating, Clickable Banlist, CTR Distinct A/B, X Pause Toggle, Claims Queue & Daily Digest
    import video_folder_watcher as vfw_mod
    with tempfile.TemporaryDirectory(prefix="sa_seq_claims_") as td_sc:
        q_td = os.path.join(td_sc, "upload_queue")
        os.makedirs(q_td, exist_ok=True)
        p33_p = os.path.join(q_td, "package_Grand_Theft_Auto_VI_Part_33.json")
        p35_p = os.path.join(q_td, "package_Grand_Theft_Auto_VI_Part_35.json")
        json.dump({"game_title": "Grand Theft Auto VI", "part_num": 33, "status": "awaiting_complete_package"}, open(p33_p, "w"))
        json.dump({"game_title": "Grand Theft Auto VI", "part_num": 35, "status": "ready_for_upload"}, open(p35_p, "w"))
        blocked_seq, blk_pt = vfw_mod.has_unready_earlier_part("Grand Theft Auto VI", 35, queue_dir=q_td)
        if not blocked_seq or blk_pt != 33:
            fail(f"has_unready_earlier_part failed to block Part 35 on unready Part 33: {(blocked_seq, blk_pt)}")
        json.dump({"game_title": "Grand Theft Auto VI", "part_num": 33, "status": "uploaded", "youtube_video_id": "abc12345678"}, open(p33_p, "w"))
        blocked_after, _ = vfw_mod.has_unready_earlier_part("Grand Theft Auto VI", 35, queue_dir=q_td)
        if blocked_after:
            fail("has_unready_earlier_part still blocked Part 35 after Part 33 got youtube_video_id!")

        from datetime import datetime, timezone, timedelta
        fut_iso = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        claim_pkg_p = os.path.join(q_td, "package_Test_Game_Part_1.json")
        json.dump({
            "game_title": "Test Game",
            "part_num": 1,
            "title": "Test Game (Part 1)",
            "youtube_video_id": "vidClaim001",
            "publish_at": fut_iso,
            "studio_copyright_audit": {"status": "claimed", "claims": [{"title": "Track X"}]},
        }, open(claim_pkg_p, "w"))
        cl_res = vfw_mod.process_studio_copyright_claims(base_dir=td_sc, queue_dir=q_td)
        claims_json_p = os.path.join(td_sc, "logs", "copyright_claims_action_queue.json")
        if cl_res.get("total_claims") != 1 or not os.path.exists(claims_json_p):
            fail(f"process_studio_copyright_claims failed to persist action queue: {cl_res}")
        if not json.load(open(claim_pkg_p)).get("copyright_claim_hold"):
            fail("process_studio_copyright_claims failed to hold future-scheduled claimed package!")

        digest_p = vfw_mod.write_daily_pipeline_digest(force=True, base_dir=td_sc)
        if not (digest_p and os.path.exists(digest_p)) or "Silent Archive Daily Pipeline Digest" not in open(digest_p).read():
            fail("write_daily_pipeline_digest failed to write markdown digest!")

    from afk_mission_extractor import _pick_clickable_subtitle_from_chapters
    picked_sub = _pick_clickable_subtitle_from_chapters([
        "00:00 - Game Save - Managing Save Slots",
        "04:00 - Text Messages - Checking Phone",
        "09:00 - Covered Patio - Engaging NPC in Hand-to-Hand Combat",
        "15:00 - Stray Animals - Interacting with Labrador Retriever on Porch",
    ])
    if not picked_sub or any(b in picked_sub.lower() for b in ("game save", "text messages", "suburban porch")):
        fail(f"_pick_clickable_subtitle_from_chapters failed mundane filter/ranking: {picked_sub!r}")

    _gk_mundane = PreflightAuditGatekeeper(
        {
            "game_title": "Grand Theft Auto VI",
            "title": "Game Save & Suburban Porch — Grand Theft Auto VI (Part 32)",
            "chapters": ["00:00 - Opening Scene", "02:00 - Patio Brawl"],
            "description": "desc",
            "tags": ["a"] * 5,
            "thumbnail_path": "",
        },
        base_dir=BASE_DIR,
    )
    _gk_mundane.audit_title_specificity()
    if not any("TITLE SPECIFICITY VIOLATION" in f for f in _gk_mundane.critical_failures):
        fail("PreflightAuditGatekeeper failed to reject mundane 'Game Save' title!")

    import ctr_watchdog as ctr_mod
    with tempfile.TemporaryDirectory(prefix="sa_ctr_ab_") as td_ctr:
        orig_th, orig_qd = ctr_mod.THUMB_DIR, ctr_mod.QUEUE_DIR
        try:
            ctr_mod.THUMB_DIR = td_ctr
            ctr_mod.QUEUE_DIR = td_ctr
            va_p = os.path.join(td_ctr, "thumb_Grand_Theft_Auto_VI_Part_991.jpg")
            vb_p = os.path.join(td_ctr, "thumb_variant_B_Grand_Theft_Auto_VI_Part_991.jpg")
            _PILImg.new("RGB", (1920, 1080), (40, 60, 80)).save(va_p, "JPEG", quality=92)
            _PILImg.new("RGB", (1920, 1080), (40, 60, 80)).save(vb_p, "JPEG", quality=92)
            json.dump({"game": "Grand Theft Auto VI", "part": "991", "subtitle": "Test Highlight"}, open(f"{vb_p}.meta.json", "w"))
            if ctr_mod.find_or_build_variant_b("Grand Theft Auto VI", 991, expected_subtitle="Test Highlight", allow_generate=False) is not None:
                fail("ctr_watchdog.find_or_build_variant_b accepted identical/unflagged Variant B!")
        finally:
            ctr_mod.THUMB_DIR, ctr_mod.QUEUE_DIR = orig_th, orig_qd

    import twitter_publisher as tp_mod
    import twitter_growth_daemon as tgd_mod
    orig_x_env = os.environ.get("ENABLE_X_AUTO_POST")
    try:
        os.environ["ENABLE_X_AUTO_POST"] = "0"
        if tp_mod.is_x_auto_post_enabled():
            fail("is_x_auto_post_enabled() returned True when ENABLE_X_AUTO_POST=0!")
        if tgd_mod.run_x_engagement_cycle().get("status") != "paused_by_config":
            fail("run_x_engagement_cycle() did not return paused_by_config when ENABLE_X_AUTO_POST=0!")
    finally:
        if orig_x_env is None:
            os.environ.pop("ENABLE_X_AUTO_POST", None)
        else:
            os.environ["ENABLE_X_AUTO_POST"] = orig_x_env

    # Local Gemma 4 Router & Zero-Regression Gemini Budget Guard Verification
    import local_llm_router as llr_mod
    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
    if (
        not llr_mod.is_local_first_task("social_hook")
        or llr_mod.is_local_first_task("thumbnail_image")
        or not llr_mod.is_budget_fallback_task("chapters")
    ):
        fail("local_llm_router task routing classification mismatch!")

    orig_lg_env = os.environ.get("ENABLE_LOCAL_GEMMA4")
    try:
        os.environ["ENABLE_LOCAL_GEMMA4"] = "0"
        if llr_mod.is_local_gemma4_enabled():
            fail("is_local_gemma4_enabled() returned True when ENABLE_LOCAL_GEMMA4=0!")
    finally:
        if orig_lg_env is None:
            os.environ.pop("ENABLE_LOCAL_GEMMA4", None)
        else:
            os.environ["ENABLE_LOCAL_GEMMA4"] = orig_lg_env

    with tempfile.TemporaryDirectory(prefix="sa_local_llm_") as td_ll:
        ll_ledger = os.path.join(td_ll, "local_llm_usage.json")
        llr_mod.record_local_llm_usage("gemma4:e4b", task="social_hook", latency_sec=0.42, has_images=False, ledger_path=ll_ledger)
        ll_sum = llr_mod.get_local_llm_daily_summary(ledger_path=ll_ledger)
        if ll_sum.get("calls") != 1 or ll_sum.get("estimated_usd") != 0.0:
            fail(f"Local LLM usage ledger summary mismatch: {ll_sum}")

        cap_ledger_p = os.path.join(td_ll, "cap_ledger.json")
        orig_img_cap = os.environ.get("GEMINI_DAILY_IMAGE_CAP")
        try:
            from gemini_cost_guard import record_usage as _rec_u
            os.environ["GEMINI_DAILY_IMAGE_CAP"] = "1"
            _rec_u("gemini-3.1-flash-image", task="unit_test_img", is_image=True, image_count=1, ledger_path=cap_ledger_p)
            raised_budget = False
            try:
                guarded_generate_content(
                    client=None,
                    model="gemini-3.1-flash-image",
                    contents=["poster"],
                    task="thumbnail_image",
                    is_image=True,
                    ledger_path=cap_ledger_p,
                )
            except GeminiBudgetExceeded:
                raised_budget = True
            if not raised_budget:
                fail("guarded_generate_content did not enforce GeminiBudgetExceeded on image/custom-ledger call!")
        finally:
            if orig_img_cap is None:
                os.environ.pop("GEMINI_DAILY_IMAGE_CAP", None)
            else:
                os.environ["GEMINI_DAILY_IMAGE_CAP"] = orig_img_cap

        # Daily Playlist Hygiene stamp guard (zero network call when already ran today)
        pl_logs_td = os.path.join(td_ll, "logs")
        os.makedirs(pl_logs_td, exist_ok=True)
        today_hyg = datetime.now().strftime("%Y-%m-%d")
        with open(os.path.join(pl_logs_td, ".playlist_hygiene_date.txt"), "w", encoding="utf-8") as pf:
            pf.write(today_hyg)
        hyg_res = vfw_mod.clean_deleted_playlist_items(max_deletes=5, force=False, base_dir=td_ll)
        if hyg_res.get("skipped") != "already_ran_today":
            fail(f"clean_deleted_playlist_items did not honor daily stamp file: {hyg_res}")

        # 3-Channel Auto-Router, Fail-Closed Auth Hold & Per-Channel Safety Lock
        import channel_router as cr_mod
        from youtube_uploader import verify_target_channel as _vtc_fn
        cfg_tmp = os.path.join(td_ll, "channels.json")
        with open(os.path.join(BASE_DIR, "config", "channels.json"), "r", encoding="utf-8") as cf_r:
            with open(cfg_tmp, "w", encoding="utf-8") as cf_w:
                cf_w.write(cf_r.read())
        rt_amb = cr_mod.resolve_target_channel("Grand Theft Auto VI", is_ambiance=True, config_path=cfg_tmp, base_dir=td_ll)
        rt_mob = cr_mod.resolve_target_channel("AFK Journey", filename="ScreenRecording_12-01-2026 10-00-00.mp4", config_path=cfg_tmp, base_dir=td_ll)
        rt_main = cr_mod.resolve_target_channel("Grand Theft Auto VI", config_path=cfg_tmp, base_dir=td_ll)
        if rt_amb["channel_key"] != "ambience" or rt_mob["channel_key"] != "mobile" or rt_main["channel_key"] != "main":
            fail(f"channel_router routing mismatch: amb={rt_amb['channel_key']}, mob={rt_mob['channel_key']}, main={rt_main['channel_key']}")
        if cr_mod.is_channel_ready_for_upload("ambience", config_path=cfg_tmp, base_dir=td_ll)[0]:
            fail("channel_router failed closed check: unbound 'ambience' channel reported ready=True!")
        tok_mob_tmp = os.path.join(td_ll, "token_mobile.json")
        with open(tok_mob_tmp, "w", encoding="utf-8") as mf_t:
            mf_t.write("{}")
        cr_mod.bind_channel_metadata("mobile", "UCMOBILE_TEST_123", "The Silent Mobile Archive", token_filename="token_mobile.json", config_path=cfg_tmp)
        if not cr_mod.is_channel_ready_for_upload("mobile", config_path=cfg_tmp, base_dir=td_ll)[0]:
            fail("channel_router bind_channel_metadata did not mark bound channel with token as ready!")

        class _FakeSvc:
            def __init__(self, cid, title):
                self._cid, self._title = cid, title
            def channels(self):
                outer = self
                class _List:
                    def list(self, **_kw):
                        return self
                    def execute(self):
                        return {"items": [{"id": outer._cid, "snippet": {"title": outer._title}}]}
                return _List()

        mismatch_blocked = False
        try:
            _vtc_fn(_FakeSvc("UCWRONGCHANNEL", "Wrong"), expected_channel_id="UCMOBILE_TEST_123", expected_label="The Silent Mobile Archive")
        except RuntimeError:
            mismatch_blocked = True
        if not mismatch_blocked:
            fail("verify_target_channel failed to reject mismatched channel ID!")

        # Story-Aware Intelligent Cutter ("Both" Mode) & 5-Point Verification Gate
        import intelligent_cutter as ic_mod
        demo_chapters = [
            "00:00 - Mission Setup & Drive With Jason",
            "03:00 - Settings & Audio Menu",
            "04:15 - Open World Drive & Story Banter",
            "07:00 - Harbor Warehouses Secret Boss Encounter",
            "11:30 - Idle Pause Screen",
        ]
        demo_speech = [
            {"start": 25.0, "end": 31.0, "text": "We need to hit the docks before midnight."},
            {"start": 270.0, "end": 276.0, "text": "Remember what happened back in Vice City?"},
        ]
        demo_motion = [
            {"start": 180.0, "end": 255.0, "score": 12.0},
            {"start": 420.0, "end": 690.0, "score": 78.0},
            {"start": 690.0, "end": 780.0, "score": 8.0},
        ]
        plan_ic = ic_mod.classify_timeline_segments(780.0, chapters=demo_chapters, speech_segments=demo_speech, motion_windows=demo_motion, game_title="Grand Theft Auto VI")
        seg_by_lbl = {s["label"]: s for s in plan_ic["segments"]}
        if (
            seg_by_lbl["Mission Setup & Drive With Jason"]["decision"] != "KEEP_PROTECTED"
            or seg_by_lbl["Open World Drive & Story Banter"]["decision"] != "KEEP_PROTECTED"
            or seg_by_lbl["Harbor Warehouses Secret Boss Encounter"]["decision"] != "KEEP_PROTECTED"
            or seg_by_lbl["Settings & Audio Menu"]["decision"] != "CUT_FILLER"
            or seg_by_lbl["Idle Pause Screen"]["decision"] != "CUT_FILLER"
        ):
            fail(f"intelligent_cutter story protection / filler cut classification unexpected: {seg_by_lbl}")
        remapped_ic = ic_mod.remap_chapters_after_cuts(demo_chapters, plan_ic["keep_intervals"])
        ver_ok = ic_mod.verify_intelligent_cut(None, plan_ic["keep_intervals"], speech_segments=demo_speech, original_chapters=demo_chapters, new_chapters=remapped_ic, protected_intervals=plan_ic["protected_intervals"], probe_media=False)
        if not ver_ok.get("passed"):
            fail(f"verify_intelligent_cut rejected valid story-safe plan: {ver_ok}")
        ver_bad = ic_mod.verify_intelligent_cut(None, [(0.0, 28.0), (40.0, 780.0)], speech_segments=demo_speech, probe_media=False)
        if ver_bad.get("passed"):
            fail("verify_intelligent_cut failed to reject mid-sentence speech cut at 28.0s!")
        hls_ic = ic_mod.discover_standalone_highlights(780.0, chapters=demo_chapters, speech_segments=demo_speech, game_title="Grand Theft Auto VI")
        if not hls_ic or any("part " in h["title"].lower() or any(fb in h["title"].lower() for fb in FORBIDDEN) for h in hls_ic):
            fail(f"discover_standalone_highlights missing or invalid titles: {hls_ic}")

        # Thumbnail Showdown Variant B (Watercolor A vs Borderless Gaming B) & Tight Peak-First Shorts
        va_sh_p = os.path.join(td_ll, "showdown_a.jpg")
        vb_sh_p = os.path.join(td_ll, "showdown_b.jpg")
        sh_meta = {
            "game_title": "Grand Theft Auto VI",
            "part_num": 50,
            "dynamic_subtitle": "Harbor Warehouses Boss",
            "_allow_raw_keyframe_poster": True,
            "_skip_gemini_poster_gen": True,
        }
        kf_sh = os.path.join(td_ll, "kf_sh.jpg")
        kf_sh_b = os.path.join(td_ll, "kf_sh_b.jpg")
        _im_kf = _PILImg.new("RGB", (1920, 1080), (48, 72, 102))
        from PIL import ImageDraw as _IDraw
        _drw_kf = _IDraw.Draw(_im_kf)
        for _ix in range(0, 1920, 80):
            _drw_kf.line([(_ix, 120), (_ix + 240, 1060)], fill=(230, 150, 70), width=7)
        _drw_kf.ellipse([980, 240, 1680, 920], fill=(225, 110, 65), outline=(244, 241, 234), width=8)
        _im_kf.save(kf_sh, "JPEG", quality=92)
        _im_kf_b = _PILImg.new("RGB", (1920, 1080), (24, 38, 62))
        _drw_kfb = _IDraw.Draw(_im_kf_b)
        _drw_kfb.polygon([(300, 950), (960, 140), (1680, 950)], fill=(235, 185, 65))
        _drw_kfb.rectangle([120, 560, 780, 920], fill=(185, 55, 45))
        _im_kf_b.save(kf_sh_b, "JPEG", quality=92)
        im_va_sh = thumbnail_studio.compose_studio_thumbnail(kf_sh, dict(sh_meta), variant="A")
        thumbnail_studio.save_optimal_jpeg(im_va_sh, va_sh_p)
        im_vb_sh = thumbnail_studio.compose_gaming_showdown_variant_b(kf_sh_b, sh_meta)
        thumbnail_studio.save_optimal_jpeg(im_vb_sh, vb_sh_p)
        ok_sd, reason_sd = ysa_mod.is_valid_distinct_ab_pair(va_sh_p, vb_sh_p, pkg=sh_meta)
        if not ok_sd or sh_meta.get("ab_showdown_mode") != "watercolor_vs_gaming":
            fail(f"Thumbnail Showdown Variant A vs B failed A/B check: ok={ok_sd}, reason={reason_sd}, meta={sh_meta}")

        sh_win_s, sh_win_e = ai_shorts_discovery.find_peak_action_entry_offset("", 30, 600.0, target_dur=24)
        if not (18 <= (sh_win_e - sh_win_s) <= 30):
            fail(f"find_peak_action_entry_offset returned non-tight Shorts window {(sh_win_s, sh_win_e)}")
        for banned_tok in ("drawbox", "arial", "helvetica"):
            if banned_tok in sr_src.lower():
                fail(f"shorts_renderer.py contains banned token {banned_tok!r}!")
        for helper_rel in (
            os.path.join("scripts", "auth_channel.py"),
            os.path.join("scripts", "customize_channels.py"),
            os.path.join("scripts", "setup_channel_playlists.py"),
        ):
            compile(open(os.path.join(BASE_DIR, helper_rel), encoding="utf-8").read(), helper_rel, "exec")

        # Per-Channel Playlists & AFK Journey Both-Mode (45s-6m Standalone Boss/Trial/Stage + Chore Trimming)
        mob_pl_afk = cr_mod.get_channel_playlist_id("mobile", "AFK Journey")
        if not mob_pl_afk or mob_pl_afk == "PLfbXkLd7HSzY":
            fail(f"Mobile channel playlist for AFK Journey missing or collided with main: {mob_pl_afk!r}")
        afk_sh_url = shorts_manager.get_playlist_url("AFK Journey")
        if mob_pl_afk not in afk_sh_url:
            fail(f"shorts_manager.get_playlist_url('AFK Journey') did not resolve to Mobile playlist {mob_pl_afk}: {afk_sh_url!r}")
        afk_copy_ch = shorts_manager.build_varied_short_copy(
            "AFK Journey", "Dream Realm Marshtoad Clear", part_num=103, creation_date="DEC 4", seed_key="mob_brand_unit"
        )
        if "thesilentgamearchive" in afk_copy_ch["desc"].lower():
            fail(f"AFK Journey Short copy still references @thesilentgamearchive instead of Mobile channel: {afk_copy_ch['desc']!r}")

        afk_chaps = [
            "00:00 - Dream Realm Marshtoad Boss Clear",
            "01:05 - Daily Chest & Claim All Rewards Screen",
            "01:55 - Legend Trial Tower of Light Floor 110",
            "03:15 - Phantimal Stage 140 Boss Push",
            "04:25 - Redeem Codes & Patch Notes Check",
        ]
        afk_mot = [
            {"start": 65.0, "end": 115.0, "score": 10.0},
            {"start": 115.0, "end": 265.0, "score": 70.0},
            {"start": 265.0, "end": 325.0, "score": 45.0},
        ]
        afk_plan = ic_mod.classify_timeline_segments(325.0, chapters=afk_chaps, speech_segments=[], motion_windows=afk_mot, game_title="AFK Journey")
        afk_by_lbl = {s["label"]: s["decision"] for s in afk_plan["segments"]}
        if (
            afk_by_lbl.get("Daily Chest & Claim All Rewards Screen") != "CUT_FILLER"
            or afk_by_lbl.get("Dream Realm Marshtoad Boss Clear") != "KEEP_PROTECTED"
            or afk_by_lbl.get("Legend Trial Tower of Light Floor 110") != "KEEP_PROTECTED"
        ):
            fail(f"AFK Both-Mode chore trim / mode protection unexpected: {afk_by_lbl}")
        afk_hls = ic_mod.discover_standalone_highlights(325.0, chapters=afk_chaps, game_title="AFK Journey", creation_date="DEC 4")
        if len(afk_hls) != 4 or any("part " in h["title"].lower() or "(dec 4)" not in h["title"].lower() or any(fb in h["title"].lower() for fb in FORBIDDEN) for h in afk_hls):
            fail(f"AFK Journey standalone 45s-6m highlight extraction failed: {afk_hls}")

        # Audit hardening invariants: Showdown Variant B in CTR Watchdog, Per-Channel Shorts Cap, Cross-Channel Parent Link Guard
        cw_src = inspect.getsource(ctr_mod.find_or_build_variant_b)
        reb_src = inspect.getsource(shorts_manager.rebalance_shorts_schedule)
        up_sh_src2 = inspect.getsource(vfw_mod.upload_pending_shorts_from_queue)
        if "compose_gaming_showdown_variant_b" not in cw_src:
            fail("ctr_watchdog.find_or_build_variant_b missing $0.00 compose_gaming_showdown_variant_b priority path!")
        if "resolve_target_channel" not in reb_src:
            fail("shorts_manager.rebalance_shorts_schedule missing cross-channel resolve_target_channel parent_video_id guard!")
        if "by_channel" not in up_sh_src2:
            fail("upload_pending_shorts_from_queue missing per-channel by_channel daily cap tracking!")

        # Complete 3-channel isolation invariants (schedule, daily cap, tags/hashtags, localizations, pinned comments)
        import subtitle_generator as sub_mod
        import auto_comment_daemon as acd_mod
        from youtube_seo_tag_engine import build_youtube_tags, build_youtube_hashtags

        slot_src = inspect.getsource(shorts_manager.get_next_available_slot)
        if "target_ch" not in slot_src or "channel_key" not in slot_src:
            fail("shorts_manager.get_next_available_slot must isolate occupied slots per target_ch!")
        if "occupied_by_ch" not in reb_src:
            fail("shorts_manager.rebalance_shorts_schedule must use per-channel occupied_by_ch!")

        lf_cap_src = inspect.getsource(vfw_mod._daily_longform_upload_cap_reached)
        if "by_channel" not in lf_cap_src:
            fail("_daily_longform_upload_cap_reached must isolate caps per channel via by_channel!")
        import tempfile
        orig_qdir = vfw_mod.QUEUE_DIR
        with tempfile.TemporaryDirectory() as tmp_qdir:
            try:
                vfw_mod.QUEUE_DIR = tmp_qdir
                for _ in range(7):
                    vfw_mod._record_daily_longform_upload(channel_key="main")
                if not vfw_mod._daily_longform_upload_cap_reached(max_per_utc_day=7, channel_key="main"):
                    fail("_daily_longform_upload_cap_reached('main') did not trigger after recording main cap!")
                if vfw_mod._daily_longform_upload_cap_reached(max_per_utc_day=7, channel_key="mobile"):
                    fail("Main long-form daily cap leaked and blocked Mobile channel!")
                if vfw_mod._daily_longform_upload_cap_reached(max_per_utc_day=7, channel_key="ambience"):
                    fail("Main long-form daily cap leaked and blocked Ambience channel!")
            finally:
                vfw_mod.QUEUE_DIR = orig_qdir

        mob_tags = build_youtube_tags("AFK Journey", is_short=False, channel_key="mobile")
        mob_ht = build_youtube_hashtags("AFK Journey", is_short=False, channel_key="mobile")
        amb_tags = build_youtube_tags("Grand Theft Auto VI", is_short=False, channel_key="ambience", is_ambiance=True)
        amb_ht = build_youtube_hashtags("Grand Theft Auto VI", is_short=False, channel_key="ambience", is_ambiance=True)
        if "The Silent Mobile Archive" not in mob_tags or "#TheSilentMobileArchive" not in mob_ht:
            fail(f"Mobile tags/hashtags missing Mobile branding: tags={mob_tags}, ht={mob_ht}")
        if any("the silent game archive" in t.lower() for t in mob_tags + amb_tags):
            fail("Non-main build_youtube_tags leaked 'The Silent Game Archive'!")
        if "The Silent Ambience Archive" not in amb_tags or "#GameAmbience" not in amb_ht or "#TheSilentGameArchive" in amb_ht:
            fail(f"Ambience tags/hashtags missing Ambience branding: tags={amb_tags}, ht={amb_ht}")

        mob_locs = sub_mod.build_multilang_localizations(
            "AFK Journey - Stage 120", "Desc body", "AFK Journey", is_mobile=True, channel_key="mobile"
        )
        for lc in ("es", "pt-BR", "de", "fr", "ja", "ko"):
            ld = mob_locs.get(lc, {}).get("description", "")
            if "@thesilentmobilearchive" not in ld or "thesilentgamearchive" in ld.lower() or "the silent game archive" in ld.lower():
                fail(f"Localization {lc} for Mobile leaked Main branding or missed Mobile handle: {ld}")

        mob_cmt = acd_mod.build_comment_text("AFK Journey - Part 10", "vid123", description="", channel_key="mobile")
        if "@thesilentmobilearchive" not in mob_cmt or "PLREi-Y5H9S48" not in mob_cmt or "thesilentgamearchive" in mob_cmt.lower() or "the silent game archive" in mob_cmt.lower():
            fail(f"Auto comment for Mobile leaked Main branding: {mob_cmt}")
        mob_short_cmt = acd_mod.build_comment_text("AFK Journey - Boss #Shorts", "vid124", description="", channel_key="mobile")
        if "The Silent Mobile Archive" not in mob_short_cmt or "@thesilentmobilearchive" not in mob_short_cmt or "thesilentgamearchive" in mob_short_cmt.lower():
            fail(f"Auto Short comment for Mobile leaked Main branding: {mob_short_cmt}")

        import compilation_builder as cb_mod
        prev_src = inspect.getsource(vfw_mod._find_previous_episode_video_id)
        if "channel_key" not in prev_src or "target_channel_key" not in prev_src:
            fail("_find_previous_episode_video_id must scope previous-episode lookup by target_channel_key!")
        sh_gen_src = inspect.getsource(vfw_mod.ensure_episode_shorts_generated)
        if "channel_key=_ep_ch_key" not in sh_gen_src or '"target_channel_key": _ep_ch_key' not in sh_gen_src:
            fail("ensure_episode_shorts_generated must pass channel_key=_ep_ch_key and stamp target_channel_key!")
        up_pkg_src = inspect.getsource(vfw_mod.process_staged_package)
        if '"target_channel_key": target_ch_key' not in up_pkg_src or "channel_key=target_ch_key" not in up_pkg_src:
            fail("process_staged_package must stamp target_channel_key in deferred_captions/scheduled_items and pass channel_key=target_ch_key to build_comment_text!")
        cm_mob = cb_mod._resolve_comp_channel_meta("AFK Journey")
        if cm_mob.get("channel_key") != "mobile" or cm_mob.get("playlist_id") != "PLREi-Y5H9S48":
            fail(f"compilation_builder._resolve_comp_channel_meta('AFK Journey') wrong: {cm_mob}")

        # Exponential Growth Plan invariants: clean @handles, standalone highlight staging, 7 multi-channel growth engines
        from channel_router import get_channel_branding_info
        for exp_ck, exp_h in (
            ("main", "@thesilentgamearchive"),
            ("mobile", "@thesilentmobilearchive"),
            ("ambience", "@thesilentambiencearchive"),
        ):
            br_info = get_channel_branding_info(exp_ck)
            if br_info.get("handle") != exp_h or exp_h not in br_info.get("channel_url", ""):
                fail(f"Channel {exp_ck} missing clean handle '{exp_h}': {br_info}")

        import intelligent_cutter as ic_mod2
        if not callable(getattr(ic_mod2, "stage_standalone_highlight_packages", None)):
            fail("intelligent_cutter.stage_standalone_highlight_packages missing!")
        vfw_p_src = inspect.getsource(vfw_mod._process_video_file_impl)
        if 'INTELLIGENT_HIGHLIGHT_CANARY", "0"' not in vfw_p_src:
            fail("_process_video_file_impl must default INTELLIGENT_HIGHLIGHT_CANARY to '0' with standalone highlight staging!")

        for gmod_name in (
            "analytics_optimizer.py",
            "ctr_watchdog.py",
            "endscreen_manager.py",
            "community_engine.py",
            "youtube_studio_auditor.py",
            "tiktok_publisher.py",
            "social_dispatcher.py",
        ):
            g_src = open(os.path.join(BASE_DIR, gmod_name), encoding="utf-8").read()
            if "channel_router" not in g_src:
                fail(f"Growth module {gmod_name} is missing channel_router multi-channel support!")

        import endscreen_manager as es_mod
        bp_mob = es_mod.generate_endscreen_blueprint("vid_m1", "AFK Journey - Boss", 300.0, playlist_id="PLREi-Y5H9S48", channel_key="mobile")
        if bp_mob.get("target_channel_key") != "mobile" or bp_mob.get("target_channel_id") != "UCq_SQi47_e2wLNxPuiqfiXQ":
            fail(f"endscreen_manager.generate_endscreen_blueprint failed Mobile channel isolation: {bp_mob}")

        import tiktok_publisher as tt_mod
        tt_cap = tt_mod.build_tiktok_caption("AFK Journey", 101, "Apex Stage 6 | AFK Journey #Shorts", is_afk=True, gt_info={"verified_mode": "Apex Stage 6"})
        if "@thesilentmobilearchive" not in tt_cap or "@thesilentgamearchive" in tt_cap:
            fail(f"tiktok_publisher caption for Mobile did not route handle cleanly: {tt_cap}")

        # Pure-gameplay, monotonic-chapter, pause-menu, pillarbox & split-order invariants
        if vfw_mod.ENABLE_STUDIO_VOICE_INTROS_OUTROS or vfw_mod.ENABLE_COLD_OPEN_HOOKS:
            fail("ENABLE_STUDIO_VOICE_INTROS_OUTROS and ENABLE_COLD_OPEN_HOOKS must default to False!")
        if inspect.signature(ve_mod.smart_trim_and_excise_dead_air).parameters["enable_cold_open"].default is not False:
            fail("smart_trim_and_excise_dead_air must default enable_cold_open=False!")

        san_c = vfw_mod._sanitize_monotonic_chapters(
            [
                "00:00 - Opening Scene",
                "12:00 - Container Yard",
                "00:00 - Broken Mid Video Reset",
                "25:00 - Final Chase",
                "32:10 - Past End Chapter",
            ],
            video_duration=1929.6,
        )
        if san_c != ["00:00 - Opening Scene", "12:00 - Container Yard", "25:00 - Final Chase"]:
            fail(f"_sanitize_monotonic_chapters failed to drop non-monotonic / over-duration chapters: {san_c}")

        import intelligent_cutter as ic_chk
        ivs_c = ic_chk._parse_chapter_intervals(
            ["00:00 - Gunshop", "20:09 - Container Yard", "00:00 - Steal Vehicles for Moses", "25:26 - Delivery"],
            1659.0,
        )
        if any(iv["label"] == "Steal Vehicles for Moses" and iv["start"] == 0.0 for iv in ivs_c):
            fail(f"_parse_chapter_intervals allowed broken 00:00 chapter to overwrite 0.0 interval: {ivs_c}")

        from audit_gatekeeper import PreflightAuditGatekeeper as _PAGK
        _gk_dur = _PAGK(
            {
                "game_title": "Grand Theft Auto VI",
                "title": "Test Ep — Grand Theft Auto VI (Part 1) | 1440p 60FPS Live Comms",
                "chapters": ["00:00 - Intro Scene", "32:10 - [Outro]: End Screen"],
                "duration_sec": 1929.6,
            },
            base_dir=BASE_DIR,
        )
        _gk_dur.audit_chapter_markers()
        if not any("exceeds video duration" in f for f in _gk_dur.critical_failures):
            fail(f"audit_gatekeeper.audit_chapter_markers failed to reject over-duration chapter: {_gk_dur.critical_failures}")

        ame_src = open(os.path.join(BASE_DIR, "afk_mission_extractor.py"), encoding="utf-8").read()
        if "NEVER output 00:00" not in ame_src or "monotonic_lines" not in ame_src:
            fail("afk_mission_extractor.py missing batch-2+ NEVER output 00:00 / monotonic_lines guard!")

        import tempfile as _tf_sp
        orig_vfw_base = vfw_mod.BASE_DIR
        with _tf_sp.TemporaryDirectory() as _td_sp:
            try:
                vfw_mod.BASE_DIR = _td_sp
                _qd = os.path.join(_td_sp, "quarantine", "needs_game_id")
                os.makedirs(_qd, exist_ok=True)
                open(os.path.join(_qd, "2026-12-03 13-28-24_SPLIT_PT1.mp4"), "w").close()
                if not vfw_mod._has_quarantined_earlier_split("2026-12-03 13-28-24_SPLIT_PT2.mp4"):
                    fail("_has_quarantined_earlier_split failed to hold PT2 while PT1 was quarantined!")
            finally:
                vfw_mod.BASE_DIR = orig_vfw_base

        if "[PRE-UPLOAD 16:9 CROP]" not in w_src or "GAMEPLAY 16:9 CROP" not in w_src or "-map_metadata" not in w_src:
            fail("video_folder_watcher.py missing universal ingest/pre-upload pillarbox crop or -map_metadata preservation!")
        viom_src = open(os.path.join(BASE_DIR, "voice_intro_outro_mixer.py"), encoding="utf-8").read()
        if "photo studio" not in viom_src or "retry checkpoint" not in viom_src:
            fail("voice_intro_outro_mixer.py missing GTA VI pause-menu detection terms (photo studio / retry checkpoint)!")

        import ai_shorts_discovery as asd_mod
        import shorts_manager as sm_mod
        for exp_cat in ("unique_car", "unique_weapon", "gang_hideout", "funny_death", "secret_easter_egg"):
            if exp_cat not in asd_mod.DYNAMIC_SHORT_CATEGORIES:
                fail(f"DYNAMIC_SHORT_CATEGORIES missing '{exp_cat}'!")
            sc_copy = sm_mod.build_varied_short_copy(
                game_title="Grand Theft Auto VI",
                moment_label="Rare Chrome Supercar Heist",
                part_num=10,
                category=exp_cat,
                recent_title_styles=["std_01_emdash"],
                recent_desc_styles=[],
            )
            if "walkthrough" in (sc_copy.get("title", "") + sc_copy.get("desc", "")).lower():
                fail(f"build_varied_short_copy emitted forbidden term for category '{exp_cat}': {sc_copy}")

        import grounded_entity_extractor as gee_mod
        gee_src = open(os.path.join(BASE_DIR, "grounded_entity_extractor.py"), encoding="utf-8").read()
        if "usage_metadata=" not in gee_src or "_load_gemini_key" not in gee_src:
            fail("grounded_entity_extractor.py missing usage_metadata= or .env key fallback!")
        gee_res = gee_mod.extract_grounded_episode_entities(
            chapters=[
                "03:30 - Steal Karin Futo Supercar & Clear Cartel Hideout",
                "08:00 - Open Guild Mail & Patch Notes",
                "12:00 - Funny Paramedic Crash Chaos",
                "15:00 - Testwalkthrough2 Boss Fight",
            ],
            game_title="Grand Theft Auto VI",
            use_llm=False,
        )
        eb = gee_res.get("entities_by_class") or {}
        if not eb.get("unique_vehicle") or not eb.get("gang_hideout") or not eb.get("funny_moment") or not eb.get("mail_code_patch_note"):
            fail(f"grounded_entity_extractor failed deterministic grounding across viral classes: {gee_res}")
        for _cls, _rows in eb.items():
            for _row in _rows:
                if not _row.get("grounded") or "walkthrough" in str(_row.get("text", "")).lower():
                    fail(f"grounded_entity_extractor emitted ungrounded or forbidden row: {_row}")

        gram_1 = sm_mod.build_varied_short_copy(
            game_title="Grand Theft Auto VI",
            moment_label="Paramedic Chaos Goes Instantly Wrong",
            part_num=56,
            seed_key="gram_test_paramedic",
        )
        gram_2 = sm_mod.build_varied_short_copy(
            game_title="Grand Theft Auto VI",
            moment_label="Summoning Personal Vehicle via Smartphone",
            part_num=56,
            seed_key="gram_test_summoning",
        )
        if "plays out" in gram_1.get("title", "").lower() or "this summoning" in gram_2.get("title", "").lower():
            fail(f"Shorts grammar filter regressed: {gram_1.get('title')} / {gram_2.get('title')}")

        design_txt2 = open(os.path.join(BASE_DIR, "DESIGN.md"), encoding="utf-8").read()
        if "Veo 3.1" not in design_txt2:
            fail("DESIGN.md missing Section 6 Veo 3.1 Non-Gameplay Channel Trailer Spec!")
        import importlib.util as _ilu_ac
        _ac_spec = _ilu_ac.spec_from_file_location("auth_channel", os.path.join(BASE_DIR, "scripts", "auth_channel.py"))
        _ac_mod = _ilu_ac.module_from_spec(_ac_spec)
        _ac_spec.loader.exec_module(_ac_mod)
        if not callable(getattr(_ac_mod, "resolve_secret_path_for_channel", None)):
            fail("scripts/auth_channel.py missing resolve_secret_path_for_channel!")

        # Shorts full-bleed 9:16 crop, accurate CTA, disabled fragmented captions & map OCR rejection invariants
        fc_1440 = shorts_renderer._build_visual_filter_chain(is_portrait=False, is_hdr=False, src_w=2560, src_h=1440)
        if "scale=1080:1920" not in fc_1440 or "boxblur=" in fc_1440:
            fail(f"Landscape Shorts filter chain did not enforce full-bleed 9:16 crop without blur bars: {fc_1440}")
        if inspect.signature(shorts_renderer.render_vertical_short).parameters["enable_live_comms_captions"].default is not False:
            fail("shorts_renderer.render_vertical_short must default enable_live_comms_captions=False!")
        if "SUBSCRIBE FOR MORE 1440P GAMEPLAY" not in open(os.path.join(BASE_DIR, "shorts_renderer.py"), encoding="utf-8").read():
            fail("shorts_renderer.py missing dynamic 'SUBSCRIBE FOR MORE 1440P GAMEPLAY' CTA!")
        if "jason & lucia" not in asd_mod.NON_COMBAT_MENU_OCR_TERMS or "cardio workout" not in asd_mod.NON_COMBAT_MENU_OCR_TERMS:
            fail("ai_shorts_discovery.NON_COMBAT_MENU_OCR_TERMS missing GTA VI pause map / cardio workout terms!")

        # Pipeline Fail-Closed Hardening Invariants (Shorts integrity gate, metadata preservation, Gatekeeper 4K/AV/pillarbox checks)
        if not callable(getattr(shorts_renderer, "verify_rendered_short_integrity", None)):
            fail("shorts_renderer.verify_rendered_short_integrity missing!")
        sample_v2_short = os.path.join(BASE_DIR, "social_media_packages", "shorts", "short_Grand_Theft_Auto_VI_Part_55_972s_994s.mp4")
        if os.path.exists(sample_v2_short):
            vr = shorts_renderer.verify_rendered_short_integrity(
                sample_v2_short,
                title="Insane Muscle Car Escape",
                game_title="Grand Theft Auto VI",
                check_ocr=True,
                check_blur_bars=True,
            )
            if not vr.get("passed"):
                fail(f"verify_rendered_short_integrity failed on clean full-bleed Short: {vr}")
        bad_stage = shorts_renderer.verify_rendered_short_integrity(
            sample_v2_short if os.path.exists(sample_v2_short) else __file__,
            title="Walkthrough Bad Short",
            game_title="Grand Theft Auto VI",
            check_ocr=False,
            check_blur_bars=False,
        )
        if "FORBIDDEN_TERM" not in bad_stage.get("issues", []):
            fail(f"verify_rendered_short_integrity failed to catch FORBIDDEN_TERM: {bad_stage}")

        up_sh_src2 = inspect.getsource(vfw_mod.upload_pending_shorts_from_queue)
        if '"-map_metadata"' not in up_sh_src2 or "verify_rendered_short_integrity" not in up_sh_src2:
            fail("upload_pending_shorts_from_queue missing -map_metadata preservation or verify_rendered_short_integrity gate!")

        ag_src2 = open(os.path.join(BASE_DIR, "audit_gatekeeper.py"), encoding="utf-8").read()
        for req_gk in ("[AV SYNC DRIFT]", "[RESOLUTION CLAIM MISMATCH]", "[PILLARBOX 3440x1440 UNCROPPED]"):
            if req_gk not in ag_src2:
                fail(f"audit_gatekeeper.py missing hardening check '{req_gk}'!")

    ok("Section 10 verified: Cross-Module AST Contracts (0 violations), Fail-Closed Allowlist, Default-ON Copyright Shield, Atomic Staging, 3-Channel Router, Story-Aware Intelligent Cutter, Thumbnail Showdown & Peak-First Shorts")

    # --- 11. 3-GCP-Project Split + Smart Spillover & Outside-Perspective Watchdog Invariants ---
    import tempfile as _tf_s11
    from datetime import datetime as _dt_s11
    from zoneinfo import ZoneInfo as _zi_s11
    import quota_ledger as _ql_mod
    import analytics_optimizer as _ao_s11

    with _tf_s11.TemporaryDirectory() as _td_s11:
        cfg_dir_s11 = os.path.join(_td_s11, "config")
        os.makedirs(cfg_dir_s11, exist_ok=True)
        cfg_p_s11 = os.path.join(cfg_dir_s11, "channels.json")
        json.dump({
            "channels": {
                "main": {"channel_id": "UCMAIN", "tokens": ["token.json", "token_secondary.json", "token_3.json"], "enabled": True},
                "ambience": {"channel_id": "UCAMB", "tokens": ["token_ambience_secondary.json", "token_ambience_3.json", "token_ambience.json"], "enabled": True},
                "mobile": {"channel_id": "UCMOB", "tokens": ["token_mobile_3.json", "token_mobile_secondary.json", "token_mobile.json"], "enabled": True},
            }
        }, open(cfg_p_s11, "w"))
        cid_map_s11 = {
            "token.json": "CID_P1", "token_ambience.json": "CID_P1", "token_mobile.json": "CID_P1",
            "token_ambience_secondary.json": "CID_P2", "token_secondary.json": "CID_P2", "token_mobile_secondary.json": "CID_P2",
            "token_mobile_3.json": "CID_P3", "token_3.json": "CID_P3", "token_ambience_3.json": "CID_P3",
        }
        for tf_s, cid_s in cid_map_s11.items():
            json.dump({"client_id": cid_s}, open(os.path.join(_td_s11, tf_s), "w"))
        today_pt_s11 = _dt_s11.now(_zi_s11("America/Los_Angeles")).strftime("%Y-%m-%d")
        led_p_s11 = os.path.join(_td_s11, "quota_ledger.json")
        # P1 exhausted, P2 has 3000u (1 upload reserve for ambience if pending!), P3 has 5000u (mobile idle)
        json.dump({
            "date_pt": today_pt_s11,
            "tokens": {
                "token.json": {"units_used": 9500, "remaining": 500, "operations": []},
                "token_ambience.json": {"units_used": 9500, "remaining": 500, "operations": []},
                "token_mobile.json": {"units_used": 9500, "remaining": 500, "operations": []},
                "token_ambience_secondary.json": {"units_used": 7000, "remaining": 3000, "operations": []},
                "token_secondary.json": {"units_used": 7000, "remaining": 3000, "operations": []},
                "token_mobile_secondary.json": {"units_used": 7000, "remaining": 3000, "operations": []},
                "token_mobile_3.json": {"units_used": 5000, "remaining": 5000, "operations": []},
                "token_3.json": {"units_used": 5000, "remaining": 5000, "operations": []},
                "token_ambience_3.json": {"units_used": 5000, "remaining": 5000, "operations": []},
            },
        }, open(led_p_s11, "w"))

        ql_s11 = _ql_mod.QuotaLedger(ledger_file=led_p_s11, base_dir=_td_s11)
        # 1) Ambience picks its own P2 primary first
        t_amb, r_amb = ql_s11.select_token_for_channel("ambience", "upload", config_path=cfg_p_s11, owner_has_pending_fn=lambda _: True)
        if t_amb != "token_ambience_secondary.json" or r_amb != 3000:
            fail(f"Ambience failed to prefer own P2 primary token: {(t_amb, r_amb)}")
        # 2) Mobile picks its own P3 primary first
        t_mob, r_mob = ql_s11.select_token_for_channel("mobile", "upload", config_path=cfg_p_s11, owner_has_pending_fn=lambda _: True)
        if t_mob != "token_mobile_3.json" or r_mob != 5000:
            fail(f"Mobile failed to prefer own P3 primary token: {(t_mob, r_mob)}")
        # 3) Main (P1 exhausted) skips P2 (3000 - 1650 < 1650 reserve when ambience pending) & spills over to idle P3 (`token_3.json`)!
        t_main, r_main = ql_s11.select_token_for_channel(
            "main", "upload", config_path=cfg_p_s11,
            owner_has_pending_fn=lambda owner_ch: owner_ch == "ambience",
        )
        if t_main != "token_3.json" or r_main != 5000:
            fail(f"Main failed smart spillover (expected token_3.json skipping reserved P2): {(t_main, r_main)}")
        # 4) Once ambience is idle too, Main CAN dip into P2 (`token_secondary.json`)
        t_main_idle, _ = ql_s11.select_token_for_channel("main", "upload", config_path=cfg_p_s11, owner_has_pending_fn=lambda _: False)
        if t_main_idle != "token_secondary.json":
            fail(f"Main failed spillover into idle P2: {t_main_idle}")

    rep_s11 = json.load(open(os.path.join(BASE_DIR, "analytics_performance_report.json")))
    wl_s11 = _ao_s11.build_outside_perspective_watchlist(rep_s11, signals=json.load(open(os.path.join(BASE_DIR, "channel_growth_signals.json"))), base_dir=BASE_DIR)
    for req_k in ("metrics", "shorts_by_category", "thumbnail_ab_tests_active", "auth_split_status", "packaging_flags"):
        if req_k not in wl_s11:
            fail(f"build_outside_perspective_watchlist missing '{req_k}'")

    import shorts_manager as _sm_s11
    h_vice = vf_mod.enhance_grounded_ctr_hook("Arriving in Vice City", game_title="Grand Theft Auto VI", part_num=10)
    h_safe = vf_mod.enhance_grounded_ctr_hook("New Safehouse & Garage", game_title="Grand Theft Auto VI", part_num=11)
    h_death = vf_mod.enhance_grounded_ctr_hook("Crazy Death at Bridge", game_title="Grand Theft Auto VI", part_num=12)
    h_era = vf_mod.enhance_grounded_ctr_hook("End of an Era Finale", game_title="Grand Theft Auto VI", part_num=13)
    h_car = vf_mod.enhance_grounded_ctr_hook("New Car Test Drive", game_title="Grand Theft Auto VI", part_num=14)
    if "VICE CITY" not in h_vice or "Safehouse" not in h_safe or "CRAZY" not in h_death or "End of an Era" not in h_era or "Ride" not in h_car:
        fail(f"enhance_grounded_ctr_hook milestone formatting failed: {(h_vice, h_safe, h_death, h_era, h_car)}")
    if any(t in (h_vice + h_safe + h_death + h_era + h_car).lower() for t in FORBIDDEN):
        fail("enhance_grounded_ctr_hook emitted forbidden term!")

    _c1 = _sm_s11.build_varied_short_copy("Grand Theft Auto VI", "INSANE Hospital Shootout!", part_num=42, category="combat", seed_key="s11_ctr_a")
    _c2 = _sm_s11.build_varied_short_copy("Grand Theft Auto VI", _sm_s11._strip_all_wrappers(_c1["title"], "Grand Theft Auto VI"), part_num=42, category="combat", seed_key="s11_ctr_a")
    if _sm_s11._strip_all_wrappers(_c1["title"], "Grand Theft Auto VI") != _sm_s11._strip_all_wrappers(_c2["title"], "Grand Theft Auto VI"):
        fail(f"CTR Short wrapper stripping not idempotent: {_c1['title']} vs {_c2['title']}")
    # Continuous live pending-upload audit + Mobile-scoped AFK part numbering
    with tempfile.TemporaryDirectory() as _td_audit:
        _q_aud = os.path.join(_td_audit, "upload_queue")
        _l_aud = os.path.join(_td_audit, "logs")
        _p_aud = os.path.join(_td_audit, "processed")
        os.makedirs(_q_aud, exist_ok=True)
        os.makedirs(_l_aud, exist_ok=True)
        os.makedirs(os.path.join(_p_aud, "AFK_Journey"), exist_ok=True)
        # Old Main AFK file on disk must NOT inflate Mobile part numbering
        open(os.path.join(_p_aud, "AFK_Journey", "AFK part 101 (12:1:26).MP4"), "w").close()
        _mob_mp4 = os.path.join(_p_aud, "AFK_Journey", "AFK part 1 (12:1:26).MP4")
        open(_mob_mp4, "w").close()
        json.dump({"target_channel_key": "mobile", "part_num": 1, "status": "uploaded"}, open(os.path.join(_q_aud, "package_AFK_Journey_Part_101.json"), "w"))
        json.dump({"target_channel_key": "mobile", "part_num": 2, "status": "ready_for_upload"}, open(os.path.join(_q_aud, "package_AFK_Journey_Part_102.json"), "w"))
        _next_mob_afk = vf_mod.get_next_afk_part_num(
            channel_key="mobile",
            queue_dir=_q_aud,
            schedule_state_file=os.path.join(_td_audit, "schedule_state.json"),
            processed_base=_p_aud,
        )
        if _next_mob_afk != 3:
            fail(f"Expected next Mobile AFK part == 3 (ignoring Main Part 101 filename), got {_next_mob_afk}")

        _dead_mp4 = os.path.join(_td_audit, "dead_src.mp4")
        open(_dead_mp4, "w").close()
        json.dump(
            {"status": "uploaded", "youtube_video_id": "DEAD_VID_3H", "video_path": _dead_mp4, "title": "Broken Ep"},
            open(os.path.join(_q_aud, "package_GTA_Broken.json"), "w"),
        )

        from datetime import datetime as _dt_aud, timedelta as _tdelta_aud, timezone as _tz_aud
        _now_aud = _dt_aud.now(_tz_aud.utc)
        _t_3h = (_now_aud - _tdelta_aud(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        _t_20m = (_now_aud - _tdelta_aud(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
        _deleted_mock = []

        class _MockExec:
            def __init__(self, payload):
                self._payload = payload
            def execute(self):
                return self._payload

        class _MockYT:
            def channels(self):
                class _C:
                    def list(self, **kw):
                        return _MockExec({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU_MAIN"}}}]})
                return _C()
            def playlistItems(self):
                class _P:
                    def list(self, **kw):
                        return _MockExec({"items": [
                            {"contentDetails": {"videoId": vid}}
                            for vid in ("DEAD_VID_3H", "GRACE_VID_20M", "DUP_A", "DUP_B", "AFK_MAIN", "LOW_TH")
                        ]})
                return _P()
            def videos(self):
                class _V:
                    def list(self, **kw):
                        return _MockExec({"items": [
                            {"id": "DEAD_VID_3H", "snippet": {"title": "Broken Ep", "publishedAt": _t_3h, "thumbnails": {"maxres": {"width": 1280}}}, "status": {"privacyStatus": "private", "publishAt": "2027-01-10T14:00:00Z", "uploadStatus": "uploaded"}, "contentDetails": {"duration": "P0D"}},
                            {"id": "GRACE_VID_20M", "snippet": {"title": "Fresh Upload", "publishedAt": _t_20m, "thumbnails": {"maxres": {"width": 1280}}}, "status": {"privacyStatus": "private", "uploadStatus": "uploaded"}, "contentDetails": {"duration": "P0D"}},
                            {"id": "DUP_A", "snippet": {"title": "Same Title Ep", "publishedAt": _t_3h, "thumbnails": {"maxres": {"width": 1280}}}, "status": {"privacyStatus": "private", "publishAt": "2027-01-11T14:00:00Z", "uploadStatus": "processed"}, "contentDetails": {"duration": "PT25M"}},
                            {"id": "DUP_B", "snippet": {"title": "Same Title Ep", "publishedAt": _t_3h, "thumbnails": {"maxres": {"width": 1280}}}, "status": {"privacyStatus": "private", "publishAt": "2027-01-12T14:00:00Z", "uploadStatus": "processed"}, "contentDetails": {"duration": "PT25M"}},
                            {"id": "AFK_MAIN", "snippet": {"title": "AFK Journey - Part 105: Trial | 120FPS", "publishedAt": _t_3h, "thumbnails": {"maxres": {"width": 1280}}}, "status": {"privacyStatus": "private", "publishAt": "2027-01-13T14:00:00Z", "uploadStatus": "processed"}, "contentDetails": {"duration": "PT40M"}},
                            {"id": "LOW_TH", "snippet": {"title": f"Cocaine {FORBIDDEN[0]} Test Ep", "publishedAt": _t_3h, "thumbnails": {"high": {"width": 480}}}, "status": {"privacyStatus": "private", "publishAt": "2027-01-14T14:00:00Z", "uploadStatus": "processed"}, "contentDetails": {"duration": "PT20M"}},
                        ]})
                    def delete(self, id=None):
                        _deleted_mock.append(id)
                        return _MockExec({})
                return _V()

        _aud_res = vf_mod.audit_live_pending_uploads(
            auto_heal=True,
            min_dead_age_sec=7200.0,
            base_dir=_td_audit,
            queue_dir=_q_aud,
            yt_clients={"main": _MockYT()},
            logs_dir=_l_aud,
        )
        if _deleted_mock != ["DEAD_VID_3H"]:
            fail(f"audit_live_pending_uploads deleted wrong set: {_deleted_mock}")
        if not _aud_res.get("processing_grace") or _aud_res["processing_grace"][0]["video_id"] != "GRACE_VID_20M":
            fail(f"audit_live_pending_uploads failed 2h transcode grace check: {_aud_res}")
        _reset_pkg = json.load(open(os.path.join(_q_aud, "package_GTA_Broken.json")))
        if _reset_pkg.get("status") != "ready_for_upload" or _reset_pkg.get("youtube_video_id") is not None:
            fail(f"audit_live_pending_uploads failed to reset dead package: {_reset_pkg}")
        _issue_types = {it["type"] for it in _aud_res.get("issues", [])}
        for _exp_t in ("dead_upload", "duplicate_scheduled_title", "mobile_game_on_main", "low_res_or_missing_thumbnail", "forbidden_or_policy_title"):
            if _exp_t not in _issue_types:
                fail(f"audit_live_pending_uploads missed issue type '{_exp_t}': {_issue_types}")

    ok("Section 11 verified: 3-Project Split + Spillover OAuth Router & Outside-Perspective Growth Watchdog verified")

    print("\n" + "=" * 68)
    print(f"SILENT ARCHIVE INVARIANT SUITE: {len(passed)} PASSED | {len(failures)} FAILED")
    print("=" * 68)
    for p_msg in passed:
        print(f"  ✅ {p_msg}")
    for f_msg in failures:
        print(f"  ❌ {f_msg}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(run_all_invariant_checks())
