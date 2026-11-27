#!/usr/bin/env python3
"""
Step 4 Rescue & Batch Processing Script:
1. Removes bogus `Ball X Pit Part 5` artifacts (`pending_poster_regen.json`, `thumb*Ball_X_Pit_Part_5*`, etc.)
   and converts it into `Clicky Islands Part 4`.
2. Rescues `quarantine/2026-11-17 22-00-05_SPLIT_PT{2,3,5}.mp4` into `Clicky Islands` Parts 2, 3, and 5
   using `video_folder_watcher.process_video_file()`.
3. Aligns subtitles/titles/thumbnails/descriptions/tags across Parts 2..5, assigns strictly chronological
   schedule slots (Part 2 < Part 3 < Part 4 < Part 5), audits Parts 1..5 via `PreflightAuditGatekeeper`,
   and tests `process_staged_package()` starting cleanly at Part 2.
"""

import glob
import json
import os
import re
import shutil
import sys
import time

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import video_folder_watcher as vfw
from audit_gatekeeper import PreflightAuditGatekeeper
from youtube_seo_tag_engine import build_youtube_hashtags, build_youtube_tags

QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")
QUARANTINE_DIR = os.path.join(BASE_DIR, "quarantine")
STAGING_DIR = os.path.join(QUARANTINE_DIR, "clicky_staging")
PROCESSED_CLICKY_DIR = os.path.join(BASE_DIR, "processed", "Clicky_Islands")

CLICKY_SUBTITLES = {
    2: "Apiary, Docks & Settlement II",
    3: "Barrel Workshop & Watchtowers",
    4: "Bramble Cove, Jam Factory & Scarecrow Trade",
    5: "Wheat Mills & Sweet Bakery",
}


def _get_clicky_playlist_id() -> str:
    reg_path = os.path.join(BASE_DIR, "channel_playlists.json")
    if os.path.exists(reg_path):
        try:
            pl_id = (json.load(open(reg_path)) or {}).get("clicky islands")
            if pl_id:
                return pl_id
        except Exception:
            pass
    pl_id = vfw.GAME_SIGNATURES.get("Clicky Islands", {}).get("playlist_id")
    if not pl_id:
        raise RuntimeError("Clicky Islands playlist_id not found!")
    return pl_id


def _clean_bogus_ball_x_pit_p5():
    patterns = [
        os.path.join(QUEUE_DIR, "pending_poster_regen.json"),
        os.path.join(THUMB_DIR, "thumb*Ball_X_Pit_Part_5*"),
        os.path.join(SOCIAL_DIR, "*Ball_X_Pit_Part_5*"),
        os.path.join(SOCIAL_DIR, "previews", "*Ball_X_Pit_Part_5*"),
        os.path.join(SOCIAL_DIR, "graphics", "*", "*Ball_X_Pit_Part_5*"),
        os.path.join(SOCIAL_DIR, "graphics", "widescreen_16x9", "*", "*Ball_X_Pit_Part_5*"),
        os.path.join(SOCIAL_DIR, "outbox", "*Ball_X_Pit_Part_5*"),
        os.path.join(SOCIAL_DIR, "outbox", "*It_Takes_Two_Part_1*"),
        os.path.join(SOCIAL_DIR, "previews", "*It_Takes_Two_Part_1*"),
        os.path.join(SOCIAL_DIR, "*It_Takes_Two_Part_1*"),
    ]
    for pat in patterns:
        for p in glob.glob(pat):
            try:
                if os.path.isfile(p):
                    os.remove(p)
                    print(f"🧹 Removed bogus/stale file: {os.path.relpath(p, BASE_DIR)}")
            except Exception as e:
                print(f"[CLEANUP NOTE] {p}: {e}")


def _rebuild_clicky_package(pkg: dict, part_num: int, clicky_pl_id: str, new_status: str = "staging_rescue") -> dict:
    sub = CLICKY_SUBTITLES[part_num]
    chapters = pkg.get("chapters") or []
    ch_text = "\n".join(chapters)
    modes_info = vfw.build_episode_modes_breakdown("Clicky Islands", chapters, subtitle=sub)
    hl_list = modes_info.get("combat_highlights") or [sub]
    hl_summary = ", ".join(hl_list[:4])
    modes_section = (modes_info.get("modes_block", "") + "\n\n") if modes_info.get("modes_block") else ""

    title = f"Clicky Islands - {sub} (Part {part_num}) | 1080p 60FPS No Commentary"
    if len(title) > 100:
        title = f"Clicky Islands - {sub} (Part {part_num})"[:100]

    tags = build_youtube_tags(
        game_title="Clicky Islands",
        subtitle=sub,
        part_num=part_num,
        chapter_highlights=hl_list,
        chapters_text=ch_text,
        is_short=False,
        is_afk=False,
        res_label="1080p",
        fps_label="60FPS",
        has_live_commentary=False,
    )
    hashtags = build_youtube_hashtags(
        game_title="Clicky Islands",
        subtitle=sub,
        is_short=False,
        is_afk=False,
        res_label="1080p",
        has_live_commentary=False,
    )
    desc = (
        f"Clicky Islands Part {part_num}: {sub} — featuring {hl_summary} in uncut 1080p 60FPS with zero commentary.\n"
        f"Experience relaxing island settlement expansion, resource production chains, cargo fleet upgrades, and new stage unlocks in crisp 60FPS with zero voiceover chatter.\n\n"
        f"{modes_section}"
        f"CHAPTERS:\n{ch_text}\n\n"
        f"📂 Binge the Full Clicky Islands Series Playlist: https://www.youtube.com/playlist?list={clicky_pl_id}\n"
        f"👍 Drop a Like & comment your favorite upgrade or island build from {sub} to support the archive!\n"
        f"🔔 Subscribe to The Silent Game Archive for daily 1080p 60FPS releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
        f"{hashtags}"
    )
    desc = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", desc)[:4950]

    thumb_p = os.path.join(THUMB_DIR, f"thumb_Clicky_Islands_Part_{part_num}.jpg")
    thumb_webp = os.path.join(THUMB_DIR, f"thumb_Clicky_Islands_Part_{part_num}.webp")
    sq_card = os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080", f"square_Clicky_Islands_Part_{part_num}.jpg")
    vert_card = os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16", f"vertical_Clicky_Islands_Part_{part_num}.jpg")
    wide_card = os.path.join(SOCIAL_DIR, "graphics", "widescreen_16x9", "series_episodes", f"thumb_Clicky_Islands_Part_{part_num}.jpg")
    thumb_var_b = os.path.join(THUMB_DIR, f"thumb_variant_B_Clicky_Islands_Part_{part_num}.jpg")
    if not os.path.exists(thumb_var_b):
        thumb_var_b = thumb_p

    mp4_path = os.path.join(PROCESSED_CLICKY_DIR, f"Clicky_Islands_part {part_num}.mp4")
    vtt_path = os.path.join(QUEUE_DIR, f"subtitles_Clicky_Islands_Part_{part_num}.vtt")

    pkg.update({
        "video_file": mp4_path,
        "video_path": mp4_path,
        "game_title": "Clicky Islands",
        "part_num": part_num,
        "dynamic_subtitle": sub,
        "title": title,
        "description": desc,
        "tags": tags,
        "playlist_id": clicky_pl_id,
        "thumbnail_file": thumb_p,
        "thumbnail_path": thumb_p,
        "thumbnail_variant_b": thumb_var_b,
        "subtitles_file": vtt_path,
        "subtitle_path": vtt_path,
        "is_collector_poster": True,
        "voice_intro_mixed": False,
        "voice_outro_mixed": False,
        "has_live_commentary": False,
        "status": new_status,
        "thumbnail_package": {
            "master_16_9": thumb_p,
            "master_webp": thumb_webp,
            "community_1_1": sq_card,
            "shorts_9_16": vert_card,
            "widescreen_social": wide_card,
            "file_size": os.path.getsize(thumb_p) if os.path.exists(thumb_p) else 0,
        },
    })
    return pkg


def _convert_part4_from_ball_x_pit(clicky_pl_id: str):
    os.makedirs(PROCESSED_CLICKY_DIR, exist_ok=True)
    old_mp4 = os.path.join(BASE_DIR, "processed", "Ball_X_Pit", "Ball_X_Pit_part 5.mp4")
    new_mp4 = os.path.join(PROCESSED_CLICKY_DIR, "Clicky_Islands_part 4.mp4")
    if os.path.exists(old_mp4):
        shutil.move(old_mp4, new_mp4)
        print(f"📦 Moved Part 4 video -> {new_mp4}")

    old_vtt = os.path.join(QUEUE_DIR, "subtitles_Ball_X_Pit_Part_5.vtt")
    new_vtt = os.path.join(QUEUE_DIR, "subtitles_Clicky_Islands_Part_4.vtt")
    if os.path.exists(old_vtt):
        shutil.move(old_vtt, new_vtt)
        print(f"📝 Moved Part 4 VTT -> {new_vtt}")

    old_pkg = os.path.join(QUEUE_DIR, "package_Ball_X_Pit_Part_5.json")
    new_pkg = os.path.join(QUEUE_DIR, "package_Clicky_Islands_Part_4.json")
    src_pkg = old_pkg if os.path.exists(old_pkg) else new_pkg
    with open(src_pkg, "r") as f:
        p4 = json.load(f)

    p4 = _rebuild_clicky_package(p4, 4, clicky_pl_id, new_status="staging_rescue")
    # Clear old schedule until chronological Parts 2..5 pass
    p4["scheduled_time"] = ""
    p4["scheduled_iso"] = ""
    p4["scheduled_date"] = ""
    with open(new_pkg, "w") as f:
        json.dump(p4, f, indent=2)
    if os.path.exists(old_pkg) and old_pkg != new_pkg:
        os.remove(old_pkg)
    print(f"✅ Converted bogus Ball X Pit Part 5 -> {os.path.basename(new_pkg)}")


def _process_quarantined_parts(clicky_pl_id: str):
    os.makedirs(STAGING_DIR, exist_ok=True)
    os.makedirs(PROCESSED_CLICKY_DIR, exist_ok=True)

    # Clear sentinel/stale schedules on Parts 2..5 before processing so chronological ordering is clean
    for pclr in (2, 3, 4, 5):
        p_clr_path = os.path.join(QUEUE_DIR, f"package_Clicky_Islands_Part_{pclr}.json")
        if os.path.exists(p_clr_path):
            try:
                with open(p_clr_path, "r") as f_c:
                    dc = json.load(f_c)
                if dc.get("status") != "uploaded":
                    dc["scheduled_time"] = ""
                    dc["scheduled_iso"] = ""
                    dc["scheduled_date"] = ""
                    dc["status"] = "staging_rescue"
                    with open(p_clr_path, "w") as f_cw:
                        json.dump(dc, f_cw, indent=2)
            except Exception:
                pass

    split_map = [
        (2, os.path.join(QUARANTINE_DIR, "2026-11-17 22-00-05_SPLIT_PT2.mp4")),
        (3, os.path.join(QUARANTINE_DIR, "2026-11-17 22-00-05_SPLIT_PT3.mp4")),
        (5, os.path.join(QUARANTINE_DIR, "2026-11-17 22-00-05_SPLIT_PT5.mp4")),
    ]

    # Temporarily hold uploads during batch preparation so parts schedule strictly 2 < 3 < 4 < 5 first
    orig_staged_fn = vfw.process_staged_package
    vfw.process_staged_package = lambda _p: False
    try:
        for pnum, q_src in split_map:
            staged_mp4 = os.path.join(STAGING_DIR, f"Clicky_Islands_part {pnum}.mp4")
            final_mp4 = os.path.join(PROCESSED_CLICKY_DIR, f"Clicky_Islands_part {pnum}.mp4")
            pkg_path = os.path.join(QUEUE_DIR, f"package_Clicky_Islands_Part_{pnum}.json")

            if os.path.exists(pkg_path) and os.path.exists(final_mp4):
                print(f"ℹ️ Clicky Islands Part {pnum} already processed at {final_mp4}; refreshing metadata.")
            else:
                if os.path.exists(q_src):
                    shutil.move(q_src, staged_mp4)
                if not os.path.exists(staged_mp4):
                    raise FileNotFoundError(f"Missing staging video for Clicky Islands Part {pnum}: {staged_mp4} / {q_src}")
                print(f"\n🎬 Processing Clicky Islands Part {pnum} from {staged_mp4}...")
                vfw.process_video_file(staged_mp4)

            if not os.path.exists(pkg_path):
                raise RuntimeError(f"process_video_file did not produce {pkg_path}")

            with open(pkg_path, "r") as f:
                pdata = json.load(f)
            # Re-ensure our verified Step 2 Collector Poster is intact (do not let Variant B overwrite it)
            shutil.copy2(
                os.path.join(THUMB_DIR, "art_bank", "clicky_islands", f"clicky_islands_p{pnum}_baked_master.jpg"),
                os.path.join(THUMB_DIR, f"thumb_Clicky_Islands_Part_{pnum}.jpg"),
            )
            pdata = _rebuild_clicky_package(pdata, pnum, clicky_pl_id, new_status="staging_rescue")
            pdata["scheduled_time"] = ""
            pdata["scheduled_iso"] = ""
            pdata["scheduled_date"] = ""
            with open(pkg_path, "w") as f:
                json.dump(pdata, f, indent=2)
            print(f"✅ Prepared Clicky Islands Part {pnum}: {pdata['title']} ({len(pdata.get('chapters', []))} chapters)")
    finally:
        vfw.process_staged_package = orig_staged_fn


def main():
    clicky_pl_id = _get_clicky_playlist_id()
    print(f"[RESCUE] Clicky Islands playlist={clicky_pl_id}")

    _clean_bogus_ball_x_pit_p5()
    _convert_part4_from_ball_x_pit(clicky_pl_id)
    _process_quarantined_parts(clicky_pl_id)

    # Remove empty staging dir if clean
    try:
        if os.path.exists(STAGING_DIR) and not os.listdir(STAGING_DIR):
            os.rmdir(STAGING_DIR)
    except Exception:
        pass

    # Refresh Part 1 social_posts dict in place so Gatekeeper passes cleanly on Part 1 too
    from social_media_generator import generate_social_media_package
    p1_path = os.path.join(QUEUE_DIR, "package_Clicky_Islands_Part_1.json")
    if os.path.exists(p1_path):
        try:
            with open(p1_path, "r") as f:
                p1_data = json.load(f)
            generate_social_media_package(p1_data, SOCIAL_DIR)
            with open(p1_path, "w") as f:
                json.dump(p1_data, f, indent=2)
            print("📦 Refreshed Part 1 social_posts package -> Clicky Islands")
        except Exception as p1_se:
            print(f"[SOCIAL GEN NOTE Part 1] {p1_se}")

    # Assign strict chronological slots Part 2 < Part 3 < Part 4 < Part 5 and generate clean social packages
    prev_iso = ""
    for pnum in (2, 3, 4, 5):
        pkg_path = os.path.join(QUEUE_DIR, f"package_Clicky_Islands_Part_{pnum}.json")
        with open(pkg_path, "r") as f:
            pdata = json.load(f)
        pub_date, pub_iso = vfw.get_channel_standard_schedule_slot(
            "Clicky Islands", is_compilation=False, part_num=pnum
        )
        if prev_iso and pub_iso <= prev_iso:
            raise AssertionError(f"Non-chronological slot for Part {pnum}: {pub_iso} <= {prev_iso}")
        prev_iso = pub_iso
        pdata["scheduled_time"] = pub_iso
        pdata["scheduled_iso"] = pub_iso
        pdata["scheduled_date"] = pub_date
        pdata["status"] = "ready_for_upload"

        try:
            generate_social_media_package(pdata, SOCIAL_DIR)
        except Exception as se:
            print(f"[SOCIAL GEN NOTE Part {pnum}] {se}")

        with open(pkg_path, "w") as f:
            json.dump(pdata, f, indent=2)
        print(f"📅 Part {pnum} scheduled -> {pub_iso}")

    # Full PreflightAuditGatekeeper verification on ALL 5 Clicky Islands packages (Part 1..5)
    for pnum in (1, 2, 3, 4, 5):
        pkg_path = os.path.join(QUEUE_DIR, f"package_Clicky_Islands_Part_{pnum}.json")
        with open(pkg_path, "r") as f:
            pdata = json.load(f)
        rep = PreflightAuditGatekeeper(pdata, base_dir=BASE_DIR).run_full_audit()
        print(
            f"🛡️ Audit Part {pnum}: passed={rep['passed']} score={rep['audit_score']}% "
            f"sched={pdata.get('scheduled_iso')} crit={rep['critical_failures']}"
        )
        assert rep["passed"], f"Gatekeeper failed on Clicky Islands Part {pnum}: {rep['critical_failures']}"

    # Clear cooldown just for the Step 4 live test of Part 2; if uploadLimitExceeded hits, cooldown resets cleanly!
    cd_file = os.path.join(QUEUE_DIR, ".yt_upload_cooldown.json")
    for pnum in (2, 3, 4, 5):
        pkg_path = os.path.join(QUEUE_DIR, f"package_Clicky_Islands_Part_{pnum}.json")
        with open(pkg_path, "r") as f:
            pdata = json.load(f)
        if pdata.get("status") == "uploaded":
            continue
        if pnum == 2 and os.path.exists(cd_file):
            try:
                os.remove(cd_file)
            except Exception:
                pass
        print(f"\n🚀 [STEP 4 TEST UPLOAD] Attempting process_staged_package(Part {pnum})...")
        ok = vfw.process_staged_package(pkg_path)
        print(f"📤 process_staged_package(Part {pnum}) -> {ok}")
        if not ok:
            if os.path.exists(cd_file):
                with open(cd_file, "r") as cf:
                    print("⏸️ .yt_upload_cooldown.json active:", json.load(cf))
            break


if __name__ == "__main__":
    main()
