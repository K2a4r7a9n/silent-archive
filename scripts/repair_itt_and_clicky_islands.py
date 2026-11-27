#!/usr/bin/env python3
"""
Step 3 Live & Local Repair Script:
1. Creates (or reuses) the dedicated public `Clicky Islands` YouTube playlist and registers it.
2. Removes `yEZYrHSiB90` from the `It Takes Two` playlist (`PLX412COBVGCM`), upgrades `mYqGUpyiDXo`
   metadata (removing raw URL from tags), and syncs `thumb_It_Takes_Two_Part_1.jpg` -> `mYqGUpyiDXo`
   and `thumb_It_Takes_Two_Part_3.jpg` -> `P0U8Jftj1gU` (with Tier-1 queue fallback on HTTP 429).
3. Converts `yEZYrHSiB90` -> `Clicky Islands - Part 1`, updates its YouTube snippet, playlist, thumbnail,
   pinned navigation comment, `schedule_state.json`, `upload_queue/package_Clicky_Islands_Part_1.json`,
   processed video path, `.vtt`, and `social_media_packages/outbox/dispatch_Clicky_Islands_Part_1.json`.
4. Converts Short `zGw0vaPtkCg` -> `Clicky Islands #Shorts`, updates its YouTube snippet, renames its
   MP4 file, and updates `shorts_schedule.json` + `tiktok_schedule.json`.
"""

import json
import os
import re
import shutil
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from auto_comment_daemon import build_comment_text
from quota_ledger import QuotaLedger
from video_folder_watcher import build_episode_modes_breakdown
from youtube_seo_tag_engine import build_youtube_hashtags, build_youtube_tags
from youtube_uploader import upsert_pending_thumbnail_sync

ITT_PLAYLIST_ID = "PLX412COBVGCM"
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")
OUTBOX_DIR = os.path.join(SOCIAL_DIR, "outbox")


def _get_yt_and_token():
    for tok_name in ("token.json",):
        tpath = os.path.join(BASE_DIR, tok_name)
        if not os.path.exists(tpath):
            continue
        creds = Credentials.from_authorized_user_file(tpath)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            with open(tpath, "w") as tf:
                tf.write(creds.to_json())
        yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
        return tok_name, yt
    raise RuntimeError("Healthy token.json not found for live repair!")


def _sanitize_text(text: str) -> str:
    return re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(text or ""))


def _ensure_clicky_playlist(yt, ledger, tok_name) -> str:
    reg_path = os.path.join(BASE_DIR, "channel_playlists.json")
    dyn = {}
    if os.path.exists(reg_path):
        try:
            with open(reg_path, "r") as f:
                dyn = json.load(f) or {}
        except Exception:
            dyn = {}

    pl_id = dyn.get("clicky islands")
    if not pl_id:
        pls = yt.playlists().list(mine=True, part="snippet", maxResults=50).execute()
        ledger.record_usage(tok_name, "list")
        for pl in pls.get("items", []):
            if pl.get("snippet", {}).get("title", "").lower().startswith("clicky islands"):
                pl_id = pl["id"]
                break

    if not pl_id:
        res = yt.playlists().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": "Clicky Islands | 1080p 60FPS No Commentary Playthrough",
                    "description": (
                        "Complete Clicky Islands 1080p 60FPS gameplay archive from First Island settlements "
                        "and cargo shipping routes to Bramble Cove, Village II, and global multipliers. Zero commentary."
                    ),
                },
                "status": {"privacyStatus": "public"},
            },
        ).execute()
        ledger.record_usage(tok_name, "add_to_playlist")
        pl_id = res["id"]
        print(f"✨ Created public Clicky Islands playlist: {pl_id}")
    else:
        print(f"✅ Using existing Clicky Islands playlist: {pl_id}")

    dyn["clicky islands"] = pl_id
    with open(reg_path, "w") as f:
        json.dump(dyn, f, indent=2)

    # Persist into GAME_SIGNATURES inside video_folder_watcher.py if empty
    vfw_path = os.path.join(BASE_DIR, "video_folder_watcher.py")
    try:
        with open(vfw_path, "r") as f:
            vfw_src = f.read()
        updated_src, n_subs = re.subn(
            r'("Clicky Islands"\s*:\s*\{[\s\S]*?"playlist_id"\s*:\s*")[^"]*(")',
            rf"\g<1>{pl_id}\g<2>",
            vfw_src,
            count=1,
        )
        if n_subs and updated_src != vfw_src:
            with open(vfw_path, "w") as f:
                f.write(updated_src)
            print(f"✅ Updated GAME_SIGNATURES['Clicky Islands']['playlist_id'] -> {pl_id}")
    except Exception as e:
        print(f"[NOTE] Could not patch GAME_SIGNATURES playlist_id: {e}")

    return pl_id


def _set_thumb_or_queue(yt, ledger, tok_name, vid: str, title: str, thumb_path: str):
    if not os.path.exists(thumb_path):
        raise FileNotFoundError(f"Thumbnail missing: {thumb_path}")
    try:
        yt.thumbnails().set(
            videoId=vid,
            media_body=MediaFileUpload(thumb_path, mimetype="image/jpeg"),
        ).execute()
        ledger.record_usage(tok_name, "set_thumbnail")
        print(f"🖼️ Uploaded thumbnail to YouTube {vid}: {os.path.basename(thumb_path)}")
        return True
    except Exception as e:
        if "429" in str(e) or "uploadRateLimitExceeded" in str(e) or "quota" in str(e).lower():
            upsert_pending_thumbnail_sync(
                {
                    "video_id": vid,
                    "title": title,
                    "master_path": thumb_path,
                    "force_thumbnail_overwrite": True,
                },
                base_dir=BASE_DIR,
            )
            print(f"⏳ HTTP 429 on thumbnail set for {vid}; queued in pending_thumbnail_sync.json -> Tier-1 sync.")
            return False
        raise


def main():
    tok_name, yt = _get_yt_and_token()
    ledger = QuotaLedger()
    print(f"[REPAIR] Starting via {tok_name} | remaining={ledger.get_all_remaining()}")

    # Verify required thumbnails exist first
    t_itt1 = os.path.join(THUMB_DIR, "thumb_It_Takes_Two_Part_1.jpg")
    t_itt3 = os.path.join(THUMB_DIR, "thumb_It_Takes_Two_Part_3.jpg")
    t_clicky1 = os.path.join(THUMB_DIR, "thumb_Clicky_Islands_Part_1.jpg")
    for tp in (t_itt1, t_itt3, t_clicky1):
        if not os.path.exists(tp):
            raise FileNotFoundError(f"Expected Collector Poster thumbnail missing: {tp}")

    # 1. Ensure Clicky Islands playlist
    clicky_pl_id = _ensure_clicky_playlist(yt, ledger, tok_name)

    # 2. Remove yEZYrHSiB90 from It Takes Two playlist PLX412COBVGCM
    pl_items = yt.playlistItems().list(
        playlistId=ITT_PLAYLIST_ID, part="id,snippet", maxResults=50
    ).execute()
    ledger.record_usage(tok_name, "list")
    removed_itt = False
    for it in pl_items.get("items", []):
        if it.get("snippet", {}).get("resourceId", {}).get("videoId") == "yEZYrHSiB90":
            yt.playlistItems().delete(id=it["id"]).execute()
            ledger.record_usage(tok_name, "add_to_playlist")
            removed_itt = True
            print(f"🧹 Removed misclassified yEZYrHSiB90 from It Takes Two playlist {ITT_PLAYLIST_ID}!")

    # Upgrade real It Takes Two Part 1 (mYqGUpyiDXo) snippet (clean description + tags without raw URL)
    v_itt1 = yt.videos().list(part="snippet", id="mYqGUpyiDXo").execute()
    ledger.record_usage(tok_name, "list")
    if v_itt1.get("items"):
        sn1 = v_itt1["items"][0]["snippet"]
        itt1_title = _sanitize_text(sn1.get("title") or "It Takes Two - Part 1: The Shed & Vacuum Boss | 4K 60FPS Co-Op No Commentary")[:100]
        itt1_tags = build_youtube_tags(
            game_title="It Takes Two",
            subtitle="The Shed & Vacuum Boss",
            part_num=1,
            chapter_highlights=["The Shed", "Vacuum Boss", "Cutie", "Cody and May"],
            is_short=False,
            is_afk=False,
            res_label="4K",
            fps_label="60FPS",
            has_live_commentary=False,
        )
        itt1_hashtags = build_youtube_hashtags(
            game_title="It Takes Two",
            subtitle="The Shed & Vacuum Boss",
            is_short=False,
            is_afk=False,
            res_label="4K",
            has_live_commentary=False,
        )
        itt1_desc = _sanitize_text(
            f"It Takes Two Part 1: The Shed & Vacuum Boss — featuring Cody & May's shrinking transformation, "
            f"The Shed workshop platforming, and the menacing Vacuum Cleaner Boss fight in uncut 4K 60FPS Co-Op with zero commentary.\n"
            f"Experience Hazelight's award-winning split-screen co-op adventure, bosses, and puzzles from start to finish.\n\n"
            f"📂 Binge the Full It Takes Two Series Playlist: https://www.youtube.com/playlist?list={ITT_PLAYLIST_ID}\n"
            f"👍 Drop a Like & comment your favorite co-op moment from The Shed to support the archive!\n"
            f"🔔 Subscribe to The Silent Game Archive for daily 4K 60FPS releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
            f"{itt1_hashtags}"
        )[:4950]
        sn1["title"] = itt1_title
        sn1["description"] = itt1_desc
        sn1["tags"] = itt1_tags
        sn1["categoryId"] = sn1.get("categoryId") or "20"
        yt.videos().update(part="snippet", body={"id": "mYqGUpyiDXo", "snippet": sn1}).execute()
        ledger.record_usage(tok_name, "update_video")
        print("✅ Upgraded real It Takes Two Part 1 (mYqGUpyiDXo) description & tags (removed URL from tags).")

    # Sync upgraded Collector Posters for real It Takes Two Part 1 & Part 3
    _set_thumb_or_queue(yt, ledger, tok_name, "mYqGUpyiDXo", "It Takes Two - Part 1: The Shed & Vacuum Boss", t_itt1)
    _set_thumb_or_queue(yt, ledger, tok_name, "P0U8Jftj1gU", "It Takes Two - Part 3: The Toolbox Boss & The Demolition", t_itt3)

    # 3. Convert live yEZYrHSiB90 -> Clicky Islands - Part 1
    pkg_itt1_path = os.path.join(QUEUE_DIR, "package_It_Takes_Two_Part_1.json")
    pkg_clicky1_path = os.path.join(QUEUE_DIR, "package_Clicky_Islands_Part_1.json")
    src_pkg_path = pkg_itt1_path if os.path.exists(pkg_itt1_path) else pkg_clicky1_path
    with open(src_pkg_path, "r") as f:
        p1 = json.load(f)

    subtitle1 = "First Island Camp, Cargo Ship & Settlement"
    chapters1 = p1.get("chapters") or []
    ch_text1 = "\n".join(chapters1)
    modes1 = build_episode_modes_breakdown("Clicky Islands", chapters1, subtitle=subtitle1)
    hl1 = modes1.get("combat_highlights") or ["First Island", "Cargo Ship", "Settlement Stage"]
    hl_summary1 = ", ".join(hl1[:4])
    modes_sec1 = (modes1.get("modes_block", "") + "\n\n") if modes1.get("modes_block") else ""
    tags1 = build_youtube_tags(
        game_title="Clicky Islands",
        subtitle=subtitle1,
        part_num=1,
        chapter_highlights=hl1,
        chapters_text=ch_text1,
        is_short=False,
        is_afk=False,
        res_label="1080p",
        fps_label="60FPS",
        has_live_commentary=False,
    )
    hashtags1 = build_youtube_hashtags(
        game_title="Clicky Islands",
        subtitle=subtitle1,
        is_short=False,
        is_afk=False,
        res_label="1080p",
        has_live_commentary=False,
    )
    title1 = f"Clicky Islands - Part 1: {subtitle1} | 1080p 60FPS No Commentary"[:100]
    desc1 = _sanitize_text(
        f"Clicky Islands Part 1: {subtitle1} — featuring {hl_summary1} in uncut 1080p 60FPS with zero commentary.\n"
        f"Experience relaxing island settlement expansion, resource production chains, cargo fleet upgrades, and new stage unlocks in crisp 60FPS with zero voiceover chatter.\n\n"
        f"{modes_sec1}"
        f"CHAPTERS:\n{ch_text1}\n\n"
        f"📂 Binge the Full Clicky Islands Series Playlist: https://www.youtube.com/playlist?list={clicky_pl_id}\n"
        f"👍 Drop a Like & comment your favorite upgrade or island build from Part 1 to support the archive!\n"
        f"🔔 Subscribe to The Silent Game Archive for daily 1080p 60FPS releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
        f"{hashtags1}"
    )[:4950]

    v_c1 = yt.videos().list(part="snippet", id="yEZYrHSiB90").execute()
    ledger.record_usage(tok_name, "list")
    if v_c1.get("items"):
        snc1 = v_c1["items"][0]["snippet"]
        snc1["title"] = title1
        snc1["description"] = desc1
        snc1["tags"] = tags1
        snc1["categoryId"] = "20"
        yt.videos().update(part="snippet", body={"id": "yEZYrHSiB90", "snippet": snc1}).execute()
        ledger.record_usage(tok_name, "update_video")
        print(f"✅ Converted live YouTube video yEZYrHSiB90 -> '{title1}'")

    # Add yEZYrHSiB90 into Clicky Islands playlist (if not already there)
    c_pl_items = yt.playlistItems().list(playlistId=clicky_pl_id, part="snippet", maxResults=50).execute()
    ledger.record_usage(tok_name, "list")
    if not any(it.get("snippet", {}).get("resourceId", {}).get("videoId") == "yEZYrHSiB90" for it in c_pl_items.get("items", [])):
        yt.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": clicky_pl_id,
                    "resourceId": {"kind": "youtube#video", "videoId": "yEZYrHSiB90"},
                }
            },
        ).execute()
        ledger.record_usage(tok_name, "add_to_playlist")
        print(f"✅ Added yEZYrHSiB90 to Clicky Islands playlist {clicky_pl_id}")

    _set_thumb_or_queue(yt, ledger, tok_name, "yEZYrHSiB90", title1, t_clicky1)

    # Move local files for Clicky Islands Part 1
    old_mp4 = os.path.join(BASE_DIR, "processed", "It_Takes_Two", "It_Takes_Two_part 1.mp4")
    new_mp4_dir = os.path.join(BASE_DIR, "processed", "Clicky_Islands")
    os.makedirs(new_mp4_dir, exist_ok=True)
    new_mp4 = os.path.join(new_mp4_dir, "Clicky_Islands_part 1.mp4")
    if os.path.exists(old_mp4):
        shutil.move(old_mp4, new_mp4)
        print(f"📦 Moved video -> {new_mp4}")

    old_vtt = os.path.join(QUEUE_DIR, "subtitles_It_Takes_Two_Part_1.vtt")
    new_vtt = os.path.join(QUEUE_DIR, "subtitles_Clicky_Islands_Part_1.vtt")
    if os.path.exists(old_vtt):
        shutil.move(old_vtt, new_vtt)

    p1.update({
        "video_file": new_mp4,
        "video_path": new_mp4,
        "game_title": "Clicky Islands",
        "part_num": 1,
        "dynamic_subtitle": subtitle1,
        "title": title1,
        "description": desc1,
        "tags": tags1,
        "playlist_id": clicky_pl_id,
        "thumbnail_file": t_clicky1,
        "thumbnail_path": t_clicky1,
        "thumbnail_variant_b": os.path.join(THUMB_DIR, "thumb_variant_B_Clicky_Islands_Part_1.jpg"),
        "subtitles_file": new_vtt,
        "subtitle_path": new_vtt,
        "is_collector_poster": True,
        "status": "uploaded",
        "youtube_video_id": "yEZYrHSiB90",
    })
    with open(pkg_clicky1_path, "w") as f:
        json.dump(p1, f, indent=2)
    if os.path.exists(pkg_itt1_path) and pkg_itt1_path != pkg_clicky1_path:
        os.remove(pkg_itt1_path)

    # Update schedule_state.json
    ss_path = os.path.join(BASE_DIR, "schedule_state.json")
    if os.path.exists(ss_path):
        with open(ss_path, "r") as f:
            ss = json.load(f)
        for it in ss.get("scheduled_items", []):
            if it.get("video_id") == "yEZYrHSiB90":
                it["game_title"] = "Clicky Islands"
                it["title"] = title1
        with open(ss_path, "w") as f:
            json.dump(ss, f, indent=2)

    # Update outbox dispatch file
    old_outbox = os.path.join(OUTBOX_DIR, "dispatch_It_Takes_Two_Part_1.json")
    new_outbox = os.path.join(OUTBOX_DIR, "dispatch_Clicky_Islands_Part_1.json")
    if os.path.exists(old_outbox):
        with open(old_outbox, "r") as f:
            ob = json.load(f)
        ob["game_title"] = "Clicky Islands"
        ob["dynamic_subtitle"] = subtitle1
        ob["tweet_text"] = (
            f"🎬 Clicky Islands — Part 1: {subtitle1}\n\n"
            f"Building our first island settlement, shipping cargo, and unlocking upgrades in 1080p 60FPS! No Commentary.\n\n"
            f"📺 Full Episode: https://youtu.be/yEZYrHSiB90\n\n"
            f"#ClickyIslands #ColonyBuilder #IndieGaming #NoCommentary"
        )
        sq1 = os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080", "square_Clicky_Islands_Part_1.jpg")
        if os.path.exists(sq1):
            ob["carousel_cards"] = [sq1]
        with open(new_outbox, "w") as f:
            json.dump(ob, f, indent=2)
        os.remove(old_outbox)

    # Update pinned navigation comment on yEZYrHSiB90
    cv_path = os.path.join(BASE_DIR, "commented_videos.json")
    if os.path.exists(cv_path):
        with open(cv_path, "r") as f:
            cv = json.load(f)
        c_entry = cv.get("commented_video_ids", {}).get("yEZYrHSiB90")
        if isinstance(c_entry, dict) and c_entry.get("comment_id"):
            new_c_txt = _sanitize_text(build_comment_text(title1, "yEZYrHSiB90", description=desc1))
            try:
                yt.comments().update(
                    part="snippet",
                    body={"id": c_entry["comment_id"], "snippet": {"textOriginal": new_c_txt}},
                ).execute()
                ledger.record_usage(tok_name, "update_comment")
                c_entry["title"] = title1
                print(f"💬 Updated navigation comment on yEZYrHSiB90 to Clicky Islands!")
            except Exception as ce:
                print(f"[COMMENT UPDATE NOTE] Could not update comment directly ({ce}); removing entry so daemon re-posts.")
                cv["commented_video_ids"].pop("yEZYrHSiB90", None)
        # Ensure zGw0vaPtkCg gets a fresh Clicky Islands comment in Step 5
        cv.get("commented_video_ids", {}).pop("zGw0vaPtkCg", None)
        with open(cv_path, "w") as f:
            json.dump(cv, f, indent=2)

    # 4. Convert Live Short zGw0vaPtkCg -> Clicky Islands #Shorts
    short_title = "Island Sawmill & 50-Plank Settlement Rush 🔥 | Clicky Islands #Shorts"
    short_desc = _sanitize_text(
        f"⚡ Expanding our first island settlement with a Primitive Tower & Cargo Ship in Clicky Islands!\n\n"
        f"Clicky Islands (1080p 60FPS, No Commentary) on @thesilentgamearchive.\n\n"
        f"▶️ Watch the FULL Clicky Islands Playthrough Series:\n"
        f"https://www.youtube.com/playlist?list={clicky_pl_id}\n\n"
        f"#ClickyIslands #ColonyBuilder #IncrementalGame #IndieGaming #Shorts #YouTubeShorts #GamingShorts #NoCommentary"
    )
    short_tags = build_youtube_tags(
        game_title="Clicky Islands",
        subtitle="Island Sawmill & 50-Plank Settlement Rush",
        part_num=1,
        is_short=True,
        res_label="1080p",
        fps_label="60FPS",
    )
    v_sh = yt.videos().list(part="snippet", id="zGw0vaPtkCg").execute()
    ledger.record_usage(tok_name, "list")
    if v_sh.get("items"):
        sn_sh = v_sh["items"][0]["snippet"]
        sn_sh["title"] = short_title[:100]
        sn_sh["description"] = short_desc[:4950]
        sn_sh["tags"] = short_tags
        sn_sh["categoryId"] = "20"
        yt.videos().update(part="snippet", body={"id": "zGw0vaPtkCg", "snippet": sn_sh}).execute()
        ledger.record_usage(tok_name, "update_video")
        print(f"✅ Converted live Short zGw0vaPtkCg -> '{short_title}'")

    # Rename local Short MP4 + update shorts_schedule.json + tiktok_schedule.json
    shorts_dir = os.path.join(SOCIAL_DIR, "shorts")
    old_short_mp4 = os.path.join(shorts_dir, "short_It_Takes_Two_Part_1_801s_836s.mp4")
    new_short_name = "short_Clicky_Islands_Part_1_801s_836s.mp4"
    new_short_mp4 = os.path.join(shorts_dir, new_short_name)
    if os.path.exists(old_short_mp4):
        shutil.move(old_short_mp4, new_short_mp4)
        print(f"📦 Renamed Short MP4 -> {new_short_mp4}")

    sh_sched_path = os.path.join(BASE_DIR, "shorts_schedule.json")
    if os.path.exists(sh_sched_path):
        with open(sh_sched_path, "r") as f:
            sh_data = json.load(f)
        for s_it in sh_data.get("scheduled_shorts", []):
            if s_it.get("video_id") == "zGw0vaPtkCg" or s_it.get("file") == "short_It_Takes_Two_Part_1_801s_836s.mp4":
                s_it["file"] = new_short_name
                s_it["game"] = "Clicky Islands"
                s_it["title"] = short_title
                s_it["playlist_url"] = f"https://www.youtube.com/playlist?list={clicky_pl_id}"
                s_it["desc"] = short_desc
                s_it["tags"] = short_tags
                vert_c = os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16", "vertical_Clicky_Islands_Part_1.jpg")
                if os.path.exists(vert_c):
                    s_it["thumbnail_path"] = vert_c
        with open(sh_sched_path, "w") as f:
            json.dump(sh_data, f, indent=2)

    tk_sched_path = os.path.join(BASE_DIR, "tiktok_schedule.json")
    if os.path.exists(tk_sched_path):
        with open(tk_sched_path, "r") as f:
            tk_data = json.load(f)
        for t_it in tk_data.get("items", []):
            if t_it.get("video_file") == "short_It_Takes_Two_Part_1_801s_836s.mp4" or (
                t_it.get("game") == "It Takes Two" and t_it.get("part") == 1
            ):
                t_it["game"] = "Clicky Islands"
                t_it["title"] = short_title
                t_it["video_file"] = new_short_name
                t_it["video_path"] = new_short_mp4
        with open(tk_sched_path, "w") as f:
            json.dump(tk_data, f, indent=2)

    print(f"\n[REPAIR COMPLETE] Clicky Islands playlist={clicky_pl_id} | Quota left: {ledger.get_all_remaining()}")


if __name__ == "__main__":
    main()
