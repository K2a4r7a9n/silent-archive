#!/usr/bin/env python3
"""
Repairs CoD DMZ Parts 28-32 sequence, reclassifies misclassified Multiplayer Part 17
(2026-11-12 17-38-30_DMZ_SPLIT_PT1) back to DMZ Part 30, updates AFK Journey Part 83
non-truncated title/schedule, aligns Clicky Islands 2-5 + MP 15-16 schedules, and syncs
pending_poster_regen.json, Voice Scripts, Upcoming Social Cards, and TikTok Schedule.
"""

import os
import re
import sys
import json
import glob
import shutil

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")
DMZ_DIR = os.path.join(PROCESSED_DIR, "Call_of_Duty_Modern_Warfare_4_DMZ")
MP_DIR = os.path.join(PROCESSED_DIR, "Call_of_Duty_Modern_Warfare_4_Multiplayer")

from thumbnail_studio import compose_studio_thumbnail, export_studio_package
from thumbnail_critic import enforce_file_size_limit
from youtube_seo_tag_engine import build_youtube_tags, build_youtube_hashtags
from video_folder_watcher import (
    build_episode_modes_breakdown,
    score_keyframe_aesthetic,
)


def is_clean_readable(text: str) -> bool:
    s = (text or "").strip()
    if len(s) < 3 or len(s) > 48:
        return False
    if any(bad in s for bad in ("[", "]", "{", "}", "http", "walkthrough")):
        return False
    return bool(re.search(r"[A-Za-z]{3,}", s))


def extract_clean_chapter_quest(ch_line: str) -> str:
    s = re.sub(r"^\d{1,2}:\d{2}(?::\d{2})?\s*[-–—]\s*", "", ch_line or "").strip()
    s = re.sub(r"^\[[^\]]+\]\s*:?\s*", "", s).strip()
    if " - " in s:
        s = s.split(" - ", 1)[0].strip()
    return s[:36].strip(" -|:")


def parse_vtt_chapters(vtt_path: str) -> list:
    chapters = []
    if not vtt_path or not os.path.exists(vtt_path):
        return chapters
    with open(vtt_path, "r", encoding="utf-8", errors="ignore") as f:
        lines = [ln.strip() for ln in f.readlines()]
    cur_ts = None
    for ln in lines:
        if "-->" in ln:
            raw_t = ln.split("-->")[0].strip().split(".")[0]
            parts = raw_t.split(":")
            if len(parts) == 3 and parts[0] == "00":
                cur_ts = f"{parts[1]}:{parts[2]}"
            else:
                cur_ts = raw_t
        elif cur_ts and ln and not ln.isdigit() and ln != "WEBVTT":
            chapters.append(f"{cur_ts} - {ln}")
            cur_ts = None
    return chapters


def load_kf_list(kf_dir: str) -> list:
    kfs = []
    if not kf_dir or not os.path.exists(kf_dir):
        return kfs
    for fp in sorted(glob.glob(os.path.join(kf_dir, "frame_*.jpg"))):
        m_ts = re.search(r"_(\d+)s\.jpg$", fp)
        ts = int(m_ts.group(1)) if m_ts else 0
        sc = score_keyframe_aesthetic(fp)
        kfs.append({
            "timestamp": ts,
            "file_path": fp,
            "aesthetic_score": sc.get("score", 50),
            "is_usable": bool(sc.get("is_usable", True)),
            "metrics": sc,
        })
    kfs.sort(key=lambda x: x.get("aesthetic_score", 0), reverse=True)
    return kfs


def best_raw_kf(kfs: list) -> str:
    for kf in (kfs or []):
        fp = kf.get("file_path")
        if fp and os.path.exists(fp) and kf.get("is_usable", True):
            return fp
    for kf in (kfs or []):
        fp = kf.get("file_path")
        if fp and os.path.exists(fp):
            return fp
    return ""


def render_fallback_thumbs(game_title: str, part_num: int, subtitle: str, kfs: list, creation_date: str = "") -> tuple:
    clean_slug = game_title.replace(" ", "_").replace(":", "").replace("'", "")
    master_out = os.path.join(THUMB_DIR, f"thumb_{clean_slug}_Part_{part_num}.jpg")
    var_b_out = os.path.join(THUMB_DIR, f"thumb_variant_B_{clean_slug}_Part_{part_num}.jpg")
    bg_a = best_raw_kf(kfs)
    bg_b = kfs[1]["file_path"] if (kfs and len(kfs) >= 2 and os.path.exists(kfs[1].get("file_path", ""))) else bg_a
    if not bg_a or not os.path.exists(bg_a):
        return master_out, var_b_out

    meta = {
        "game_title": game_title,
        "part_num": part_num,
        "dynamic_subtitle": subtitle,
        "creation_date": creation_date,
        "is_mobile": ("afk" in game_title.lower()),
        "is_compilation": False,
        "keyframes": kfs,
    }
    img_a = compose_studio_thumbnail(bg_a, meta, variant="A")
    pkg_a = export_studio_package(img_a, master_out, game_title, part_num, metadata=meta)
    try:
        from thumbnail_studio import save_optimal_jpeg
        img_b = compose_studio_thumbnail(bg_b, meta, variant="B")
        save_optimal_jpeg(img_b, var_b_out)
    except Exception:
        var_b_out = pkg_a["master_16_9"]
    enforce_file_size_limit(pkg_a["master_16_9"])
    return pkg_a["master_16_9"], var_b_out


def build_dmz_package_dict(
    part_num: int,
    subtitle: str,
    mp4_path: str,
    vtt_path: str,
    kf_dir: str,
    sched_iso: str,
    audio_mastering: dict = None,
) -> dict:
    game_title = "Call of Duty: Modern Warfare 4 DMZ"
    clean_slug = "Call_of_Duty_Modern_Warfare_4_DMZ"
    chapters = parse_vtt_chapters(vtt_path)
    kfs = load_kf_list(kf_dir)
    modes_info = build_episode_modes_breakdown(game_title, chapters, subtitle=subtitle)

    hls = []
    seen = set()
    for sp in [p.strip() for p in subtitle.split("&") if p.strip()]:
        if sp.lower() not in seen:
            seen.add(sp.lower())
            hls.append(sp)
    for c in modes_info.get("combat_highlights", []):
        if c and c.lower() not in seen:
            seen.add(c.lower())
            hls.append(c)
    for ch_line in chapters:
        q = extract_clean_chapter_quest(ch_line)
        if q and is_clean_readable(q) and len(q) <= 32 and q.lower() not in seen:
            seen.add(q.lower())
            hls.append(q)

    hl_summary = ", ".join(hls[:4]) if hls else subtitle
    modes_section = (modes_info.get("modes_block", "") + "\n\n") if modes_info.get("modes_block") else ""
    ch_text = "\n".join(chapters)
    hashtags = build_youtube_hashtags(game_title, subtitle=subtitle, is_short=False, is_afk=False, res_label="1440p")
    tags = build_youtube_tags(
        game_title=game_title,
        subtitle=subtitle,
        part_num=part_num,
        chapter_highlights=hls,
        chapters_text=ch_text,
        is_short=False,
        is_afk=False,
        res_label="1440p",
        fps_label="60FPS",
    )

    thumb_a, thumb_b = render_fallback_thumbs(game_title, part_num, subtitle, kfs)
    full_title = f"Call of Duty: MW4 DMZ - {subtitle} (Part {part_num}) | 1440p 60FPS No Commentary"
    description = (
        f"{game_title} Part {part_num}: {subtitle} — featuring {hl_summary} in uncut 1440p 60FPS with zero commentary.\n"
        f"Experience every tactical infiltration, contract execution, stronghold breach, and high-stakes exfil defense with zero voiceover chatter.\n\n"
        f"{modes_section}"
        f"CHAPTERS:\n{ch_text}\n\n"
        f"📂 Binge the Full {game_title} Series Playlist: https://www.youtube.com/playlist?list=PLCroiscNGaGQ\n"
        f"👍 Drop a Like & comment your favorite moment from {subtitle} to support the archive!\n"
        f"🔔 Subscribe to The Silent Game Archive for daily 1440p 60FPS releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
        f"{hashtags}"
    )

    return {
        "video_file": mp4_path,
        "video_path": mp4_path,
        "game_title": game_title,
        "part_num": part_num,
        "dynamic_subtitle": subtitle,
        "title": full_title,
        "description": description,
        "tags": tags,
        "category_id": "20",
        "privacy_status": "private",
        "scheduled_time": sched_iso,
        "scheduled_iso": sched_iso,
        "scheduled_date": sched_iso[:10],
        "playlist_id": "PLCroiscNGaGQ",
        "thumbnail_file": thumb_a,
        "thumbnail_path": thumb_a,
        "thumbnail_variant_b": thumb_b,
        "subtitles_file": vtt_path,
        "subtitle_path": vtt_path,
        "is_collector_poster": False,
        "voice_intro_mixed": False,
        "voice_outro_mixed": False,
        "has_live_commentary": False,
        "status": "awaiting_complete_package",
        "keyframes": kfs,
        "creation_date": "",
        "content_date": "",
        "chapters": chapters,
        "audio_mastering": audio_mastering or {"status": "mastered", "file_path": mp4_path, "has_live_commentary": False, "voice_mode": "no_commentary"},
    }


def shift_dmz_episode(old_part: int, new_part: int, new_sched_iso: str):
    pkg_old = os.path.join(QUEUE_DIR, f"package_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{old_part}.json")
    pkg_new = os.path.join(QUEUE_DIR, f"package_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{new_part}.json")
    mp4_old = os.path.join(DMZ_DIR, f"Call_of_Duty:_Modern_Warfare_4_DMZ_part {old_part}.mp4")
    mp4_new = os.path.join(DMZ_DIR, f"Call_of_Duty:_Modern_Warfare_4_DMZ_part {new_part}.mp4")
    vtt_old = os.path.join(QUEUE_DIR, f"subtitles_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{old_part}.vtt")
    vtt_new = os.path.join(QUEUE_DIR, f"subtitles_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{new_part}.vtt")
    kf_old = os.path.join(LOGS_DIR, "watcher_keyframes", f"Call_of_Duty:_Modern_Warfare_4_DMZ_p{old_part}")
    kf_new = os.path.join(LOGS_DIR, "watcher_keyframes", f"Call_of_Duty:_Modern_Warfare_4_DMZ_p{new_part}")

    if not os.path.exists(mp4_old) and not os.path.exists(pkg_old):
        print(f"Skipping shift DMZ {old_part} -> {new_part} (not present)")
        return None

    if os.path.exists(mp4_old):
        shutil.move(mp4_old, mp4_new)
    if os.path.exists(vtt_old):
        shutil.move(vtt_old, vtt_new)
    if os.path.exists(kf_old):
        if os.path.exists(kf_new):
            shutil.rmtree(kf_new, ignore_errors=True)
        shutil.move(kf_old, kf_new)

    for old_thumb in [
        os.path.join(THUMB_DIR, f"thumb_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{old_part}.jpg"),
        os.path.join(THUMB_DIR, f"thumb_variant_B_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{old_part}.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080", "series_episodes", f"community_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{old_part}.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16", f"vertical_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{old_part}.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16", f"vertical_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{old_part}.webp"),
    ]:
        if os.path.exists(old_thumb):
            os.remove(old_thumb)

    subtitle = "Counterfeit & Critical Extraction" if old_part == 30 else "Silent Ledger & Nurigo Mall Raid"
    audio_m = None
    v_intro = False
    v_outro = False
    v_live = False
    if os.path.exists(pkg_old):
        old_d = json.load(open(pkg_old))
        subtitle = old_d.get("dynamic_subtitle") or subtitle
        audio_m = old_d.get("audio_mastering")
        v_intro = bool(old_d.get("voice_intro_mixed", False))
        v_outro = bool(old_d.get("voice_outro_mixed", False))
        v_live = bool(old_d.get("has_live_commentary", False))
        if audio_m and isinstance(audio_m, dict):
            audio_m["file_path"] = mp4_new
        os.remove(pkg_old)

    new_d = build_dmz_package_dict(
        part_num=new_part,
        subtitle=subtitle,
        mp4_path=mp4_new,
        vtt_path=vtt_new,
        kf_dir=kf_new,
        sched_iso=new_sched_iso,
        audio_mastering=audio_m,
    )
    new_d["voice_intro_mixed"] = v_intro
    new_d["voice_outro_mixed"] = v_outro
    new_d["has_live_commentary"] = v_live
    with open(pkg_new, "w") as f:
        json.dump(new_d, f, indent=2)
    print(f"✅ Shifted DMZ Part {old_part} -> Part {new_part} ({subtitle}) | sched={new_sched_iso}")
    return subtitle


def main():
    # 1. Clean stale entries in logs/.split_series_cache.json
    sc_path = os.path.join(LOGS_DIR, ".split_series_cache.json")
    if os.path.exists(sc_path):
        sc_data = json.load(open(sc_path)) or {}
        for k in ("2026-11-11 23-16-10", "2026-11-12 17-38-30"):
            sc_data.pop(k, None)
        with open(sc_path, "w") as f:
            json.dump(sc_data, f, indent=2)
        print("Cleaned .split_series_cache.json")

    # 2. Rebuild missing DMZ Part 28 package (2026-11-11 23-16-10_DMZ_SPLIT_PT1)
    mp4_28 = os.path.join(DMZ_DIR, "Call_of_Duty:_Modern_Warfare_4_DMZ_part 28.mp4")
    vtt_28 = os.path.join(QUEUE_DIR, "subtitles_Call_of_Duty_Modern_Warfare_4_DMZ_Part_28.vtt")
    kf_28 = os.path.join(LOGS_DIR, "watcher_keyframes", "Call_of_Duty:_Modern_Warfare_4_DMZ_p28")
    pkg_28_p = os.path.join(QUEUE_DIR, "package_Call_of_Duty_Modern_Warfare_4_DMZ_Part_28.json")
    if os.path.exists(mp4_28):
        d28 = build_dmz_package_dict(
            part_num=28,
            subtitle="Operation Counterfeit & X01 Bunker",
            mp4_path=mp4_28,
            vtt_path=vtt_28,
            kf_dir=kf_28,
            sched_iso="2026-11-24T20:30:00Z",
        )
        with open(pkg_28_p, "w") as f:
            json.dump(d28, f, indent=2)
        print("✅ Rebuilt package_Call_of_Duty_Modern_Warfare_4_DMZ_Part_28.json | sched=2026-11-24T20:30:00Z")

    # 3. Shift existing DMZ Part 31 -> Part 32 and Part 30 -> Part 31
    sub_32 = shift_dmz_episode(31, 32, "2026-11-26T20:30:00Z")
    sub_31 = shift_dmz_episode(30, 31, "2026-11-26T16:30:00Z")

    # 4. Reclassify Multiplayer Part 17 (2026-11-12 17-38-30_DMZ_SPLIT_PT1) -> DMZ Part 30
    mp17_pkg = os.path.join(QUEUE_DIR, "package_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_17.json")
    mp17_mp4 = os.path.join(MP_DIR, "Call_of_Duty:_Modern_Warfare_4_Multiplayer_part 17.mp4")
    mp17_vtt = os.path.join(QUEUE_DIR, "subtitles_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_17.vtt")
    mp17_kf = os.path.join(LOGS_DIR, "watcher_keyframes", "Call_of_Duty:_Modern_Warfare_4_Multiplayer_p17")
    dmz30_mp4 = os.path.join(DMZ_DIR, "Call_of_Duty:_Modern_Warfare_4_DMZ_part 30.mp4")
    dmz30_vtt = os.path.join(QUEUE_DIR, "subtitles_Call_of_Duty_Modern_Warfare_4_DMZ_Part_30.vtt")
    dmz30_kf = os.path.join(LOGS_DIR, "watcher_keyframes", "Call_of_Duty:_Modern_Warfare_4_DMZ_p30")
    dmz30_pkg = os.path.join(QUEUE_DIR, "package_Call_of_Duty_Modern_Warfare_4_DMZ_Part_30.json")

    if os.path.exists(mp17_mp4):
        shutil.move(mp17_mp4, dmz30_mp4)
    if os.path.exists(mp17_vtt):
        shutil.move(mp17_vtt, dmz30_vtt)
    if os.path.exists(mp17_kf):
        if os.path.exists(dmz30_kf):
            shutil.rmtree(dmz30_kf, ignore_errors=True)
        shutil.move(mp17_kf, dmz30_kf)

    audio_30 = None
    if os.path.exists(mp17_pkg):
        old17 = json.load(open(mp17_pkg))
        audio_30 = old17.get("audio_mastering")
        if audio_30 and isinstance(audio_30, dict):
            audio_30["file_path"] = dmz30_mp4
        os.remove(mp17_pkg)

    for mp_art in [
        os.path.join(THUMB_DIR, "thumb_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_17.jpg"),
        os.path.join(THUMB_DIR, "thumb_variant_B_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_17.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080", "series_episodes", "community_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_17.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16", "vertical_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_17.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16", "vertical_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_17.webp"),
    ]:
        if os.path.exists(mp_art):
            os.remove(mp_art)

    if os.path.exists(dmz30_mp4):
        d30 = build_dmz_package_dict(
            part_num=30,
            subtitle="Hajin City & Cheonwang Peak Array",
            mp4_path=dmz30_mp4,
            vtt_path=dmz30_vtt,
            kf_dir=dmz30_kf,
            sched_iso="2026-11-25T20:30:00Z",
            audio_mastering=audio_30,
        )
        with open(dmz30_pkg, "w") as f:
            json.dump(d30, f, indent=2)
        print("✅ Reclassified MP Part 17 -> DMZ Part 30 ('Hajin City & Cheonwang Peak Array') | sched=2026-11-25T20:30:00Z")

    # 5. Update Clicky Islands Parts 2-5 (1/day @ 1:30 PM EST = 18:30Z across Nov 19-22)
    clicky_slots = {
        2: "2026-11-19T18:30:00Z",
        3: "2026-11-20T18:30:00Z",
        4: "2026-11-21T18:30:00Z",
        5: "2026-11-22T18:30:00Z",
    }
    for pt, s_iso in clicky_slots.items():
        cp = os.path.join(QUEUE_DIR, f"package_Clicky_Islands_Part_{pt}.json")
        if os.path.exists(cp):
            cd = json.load(open(cp))
            cd["scheduled_time"] = s_iso
            cd["scheduled_iso"] = s_iso
            cd["scheduled_date"] = s_iso[:10]
            with open(cp, "w") as f:
                json.dump(cd, f, indent=2)
            print(f"✅ Updated Clicky Islands Part {pt} -> {s_iso}")

    # 6. Update CoD Multiplayer Parts 15-16 schedules
    for pt, s_iso in [(15, "2026-11-20T20:30:00Z"), (16, "2026-11-21T16:30:00Z")]:
        mp_p = os.path.join(QUEUE_DIR, f"package_Call_of_Duty_Modern_Warfare_4_Multiplayer_Part_{pt}.json")
        if os.path.exists(mp_p):
            md = json.load(open(mp_p))
            md["scheduled_time"] = s_iso
            md["scheduled_iso"] = s_iso
            md["scheduled_date"] = s_iso[:10]
            with open(mp_p, "w") as f:
                json.dump(md, f, indent=2)
            print(f"✅ Updated CoD Multiplayer Part {pt} -> {s_iso}")

    # 7. Fix AFK Journey Part 83 truncated subtitle/title + schedule (Sun Nov 22 @ 7:00 PM EST = 2026-11-23T00:00:00Z)
    afk83_p = os.path.join(QUEUE_DIR, "package_AFK_Journey_Part_83.json")
    if os.path.exists(afk83_p):
        ad = json.load(open(afk83_p))
        new_sub = "Radiant Spire Lv. 13 & Desolate Grounds"
        ad["dynamic_subtitle"] = new_sub
        ad["title"] = f"AFK Journey - Part 83: {new_sub} (NOV 16) | Native Mobile 120FPS"
        ad["description"] = ad.get("description", "").replace(
            "Upgrade Radiant Spire to Level", new_sub
        )
        ch_text = "\n".join(ad.get("chapters", []))
        ad["tags"] = build_youtube_tags(
            game_title="AFK Journey",
            subtitle=new_sub,
            part_num=83,
            chapter_highlights=["Radiant Spire Lv. 13", "Desolate Grounds 1.062B", "Snow Stomper", "AFK Stage 487"],
            chapters_text=ch_text,
            is_short=False,
            is_afk=True,
            res_label="4K",
            fps_label="120FPS",
        )
        ad["scheduled_time"] = "2026-11-23T00:00:00Z"
        ad["scheduled_iso"] = "2026-11-23T00:00:00Z"
        ad["scheduled_date"] = "2026-11-22"
        if not ad.get("is_collector_poster", False):
            thumb_a, thumb_b = render_fallback_thumbs(
                "AFK Journey", 83, new_sub, ad.get("keyframes", []), creation_date="NOV 16"
            )
            ad["thumbnail_file"] = thumb_a
            ad["thumbnail_path"] = thumb_a
            ad["thumbnail_variant_b"] = thumb_b
        with open(afk83_p, "w") as f:
            json.dump(ad, f, indent=2)
        print(f"✅ Fixed AFK Part 83 title ('{ad['title']}') & schedule (2026-11-23T00:00:00Z)")

    # 8. Sync pending_poster_regen.json cleanly
    ppr_path = os.path.join(QUEUE_DIR, "pending_poster_regen.json")
    if os.path.exists(ppr_path):
        pr = json.load(open(ppr_path)) or []
        cleaned_pr = []
        seen_pr = set()
        for it in pr:
            gt = it.get("game_title", "")
            pt = int(it.get("part_num", 0) or 0)
            if gt == "Call of Duty: Modern Warfare 4 Multiplayer" and pt == 17:
                continue
            if gt == "AFK Journey" and pt == 83:
                it["subtitle"] = "Radiant Spire Lv. 13 & Desolate Grounds"
            key = (gt, pt)
            if key not in seen_pr:
                seen_pr.add(key)
                cleaned_pr.append(it)
        desired_dmz = [
            (28, "Operation Counterfeit & X01 Bunker"),
            (29, "Casino Stronghold & UAV Tower Recon"),
            (30, "Hajin City & Cheonwang Peak Array"),
            (31, sub_31 or "Counterfeit & Critical Extraction"),
        ]
        if sub_32:
            desired_dmz.append((32, sub_32))
        for pt_d, sub_d in desired_dmz:
            # Update existing or append
            matched = False
            for it in cleaned_pr:
                if it.get("game_title") == "Call of Duty: Modern Warfare 4 DMZ" and int(it.get("part_num", 0) or 0) == pt_d:
                    it["subtitle"] = sub_d
                    matched = True
            if not matched and os.path.exists(os.path.join(QUEUE_DIR, f"package_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{pt_d}.json")):
                cleaned_pr.append({
                    "game_title": "Call of Duty: Modern Warfare 4 DMZ",
                    "part_num": pt_d,
                    "subtitle": sub_d,
                    "creation_date": "",
                    "is_movie": False,
                })
        with open(ppr_path, "w") as f:
            json.dump(cleaned_pr, f, indent=2)
        print(f"✅ Synced pending_poster_regen.json ({len(cleaned_pr)} items)")

    # 9. Sync Voice Intro Scripts, Social Calendar & TikTok Schedule
    try:
        from voice_intro_outro_mixer import sync_pending_intro_scripts
        sync_pending_intro_scripts()
        print("✅ Synced Voice Recordings/VOICE_SCRIPTS_TO_RECORD.md")
    except Exception as e:
        print("Voice script sync note:", e)

    try:
        from organize_social_packages import organize
        organize()
        print("✅ Synced social_media_packages/upcoming/ & master calendar")
    except Exception as e:
        print("Organize social note:", e)

    try:
        from tiktok_publisher import sync_tiktok_schedule
        sync_tiktok_schedule()
        print("✅ Synced tiktok_schedule.json")
    except Exception as e:
        print("TikTok sync note:", e)


if __name__ == "__main__":
    main()
