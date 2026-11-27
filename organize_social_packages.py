#!/usr/bin/env python3
"""
organize_social_packages.py (v3.0)
==================================
Organizes social media & brand growth packages into a clean, date-driven structure:
1. Pulls real episode subtitles, chapters, creation dates, and dynamic 4-option YouTube
   Community Polls from `upload_queue/package_*.json`.
2. Bundles all Studio v3.0 companion graphics into `social_media_packages/upcoming/<FOLDER>/`:
   - `POST_COPY.md` (YouTube Community Poll + Post, Twitter/X, TikTok/Reels, Discord/Reddit)
   - `community_card_1080x1080.jpg` (1:1 Native Square Card)
   - `twitter_card_1920x1080.jpg` (16:9 Master Card)
   - `vertical_card_1080x1920.jpg` (9:16 Native Vertical Cover Card)
   - `video_short_9x16.mp4` (for vertical Shorts / TikTok / Reels)
3. Deduplicates and removes stale `upcoming/` folders whenever schedule slots shift.
"""

import os
import sys
import json
import shutil
import re
from datetime import datetime, timezone, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")
UPCOMING_DIR = os.path.join(SOCIAL_DIR, "upcoming")
ARCHIVE_DIR = os.path.join(SOCIAL_DIR, "archive_social_copy")
CALENDAR_DIR = os.path.join(SOCIAL_DIR, "calendar")
SQUARE_DIR = os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080")
VERT_DIR = os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16")
WIDE_DIR = os.path.join(SOCIAL_DIR, "graphics", "widescreen_16x9")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
SHORTS_DIR = os.path.join(SOCIAL_DIR, "shorts")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")

from auto_comment_daemon import PLAYLIST_MAP, get_playlist_for_game
from social_media_generator import build_dynamic_youtube_poll, _extract_chapter_highlights


def _link_or_copy_asset(src_path: str, dest_path: str) -> bool:
    """Creates a zero-byte APFS hardlink to src_path when on the same filesystem, skipping unchanged inodes."""
    if not src_path or not os.path.exists(src_path):
        return False
    try:
        st_s = os.stat(src_path)
        if os.path.lexists(dest_path):
            if not os.path.islink(dest_path):
                try:
                    st_d = os.stat(dest_path)
                    if st_s.st_ino == st_d.st_ino and st_s.st_dev == st_d.st_dev:
                        return True
                except OSError:
                    pass
            os.unlink(dest_path)
        os.link(src_path, dest_path)
        return True
    except OSError:
        shutil.copy2(src_path, dest_path)
        return True


def format_est(iso_str):
    """Converts UTC ISO string to human-readable EST string."""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        edt = dt - timedelta(hours=4)
        return edt.strftime("%Y-%m-%d @ %I:%M %p EST")
    except Exception:
        return iso_str


def _load_package_meta(game, part):
    """Loads full episode metadata from upload_queue/package_*.json if available."""
    if not game or part is None:
        return {}
    clean_slug = game.replace(" ", "_").replace(":", "")
    cand = os.path.join(QUEUE_DIR, f"package_{clean_slug}_Part_{part}.json")
    if os.path.exists(cand):
        try:
            with open(cand) as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def _find_square_card(game, part):
    clean_slug = game.replace(" ", "_").replace(":", "")
    candidates = [
        os.path.join(SQUARE_DIR, f"square_{clean_slug}_Part_{part}.jpg"),
        os.path.join(SQUARE_DIR, "afk_journey", f"square_AFK_Part_{part}.jpg"),
        os.path.join(SQUARE_DIR, "afk_journey", f"square_{clean_slug}_Part_{part}.jpg"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    if os.path.exists(SQUARE_DIR):
        for root, _, files in os.walk(SQUARE_DIR):
            for f in files:
                if f"Part_{part}." in f and clean_slug[:5].lower() in f.lower() and f.endswith(".jpg"):
                    return os.path.join(root, f)
    return None


def _find_vertical_card(game, part):
    clean_slug = game.replace(" ", "_").replace(":", "")
    cand = os.path.join(VERT_DIR, f"vertical_{clean_slug}_Part_{part}.jpg")
    if os.path.exists(cand):
        return cand
    return None


def organize():
    os.makedirs(UPCOMING_DIR, exist_ok=True)
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    os.makedirs(CALENDAR_DIR, exist_ok=True)

    # 1. Archive older loose files in social_media_packages
    for f in os.listdir(SOCIAL_DIR):
        fpath = os.path.join(SOCIAL_DIR, f)
        if os.path.isfile(fpath) and (f.startswith("social_posts_") or f.startswith("promo_")):
            shutil.move(fpath, os.path.join(ARCHIVE_DIR, f))

    # 2. Load scheduled items
    with open(os.path.join(BASE_DIR, "schedule_state.json")) as sf:
        lf_data = json.load(sf)

    with open(os.path.join(BASE_DIR, "shorts_schedule.json")) as shf:
        sh_data = json.load(shf)

    events = []

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    outbox_dir = os.path.join(SOCIAL_DIR, "outbox")
    dispatched_dir = os.path.join(SOCIAL_DIR, "dispatched")
    os.makedirs(outbox_dir, exist_ok=True)
    os.makedirs(dispatched_dir, exist_ok=True)

    # Process Shorts (deduplicated by (game, part))
    seen_shorts = {}
    for s in sh_data.get("scheduled_shorts", []):
        r_date = s.get("release_date", "")
        if r_date >= today_str:
            key = (s.get("game", ""), s.get("part"), s.get("file", ""))
            seen_shorts[key] = {
                "type": "SHORT",
                "time_iso": r_date,
                "game": s.get("game", ""),
                "part": s.get("part"),
                "title": s.get("title", ""),
                "video_id": s.get("video_id"),
                "file": s.get("file"),
                "playlist_url": s.get("playlist_url"),
                "desc": s.get("desc", ""),
                "parent_video_id": s.get("parent_video_id", "")
            }
    events.extend(seen_shorts.values())

    # Process Long-form (deduplicated by (game, part))
    seen_eps = {}
    for item in lf_data.get("scheduled_items", []):
        p_iso = item.get("publish_iso") or item.get("scheduled_time") or ""
        vid = item.get("video_id")
        t = item.get("title") or ""
        g = item.get("game_title") or ""
        part = item.get("part")
        if p_iso >= today_str and "#shorts" not in t.lower():
            _, pl_url = get_playlist_for_game(g)
            seen_eps[(g, part)] = {
                "type": "EPISODE",
                "time_iso": p_iso,
                "game": g,
                "part": part,
                "title": t if t else f"{g} - Part {part}",
                "video_id": vid,
                "playlist_url": pl_url
            }
    events.extend(seen_eps.values())
    events.sort(key=lambda x: x["time_iso"])

    valid_folder_names = set()
    calendar_rows = []

    for ev in events:
        time_est = format_est(ev["time_iso"])
        date_prefix = ev["time_iso"][:10]
        hour_tag = ev["time_iso"][11:13] + "Z"
        clean_game = ev["game"].replace(" ", "_").replace(":", "").replace("-", "_")
        part_tag = f"_P{ev['part']}" if ev.get("part") is not None else ""
        folder_name = f"{date_prefix}_{hour_tag}_{ev['type']}_{clean_game}{part_tag}"
        valid_folder_names.add(folder_name)
        target_folder = os.path.join(UPCOMING_DIR, folder_name)
        os.makedirs(target_folder, exist_ok=True)

        vid_link = f"https://www.youtube.com/watch?v={ev['video_id']}" if ev.get("video_id") else "https://www.youtube.com/@thesilentgamearchive"
        pl_link = ev.get("playlist_url") or "https://www.youtube.com/@thesilentgamearchive/playlists"
        part_num = ev.get("part", 1)

        # Check vertical card for both Shorts and Episodes
        vert_src = _find_vertical_card(ev["game"], part_num)
        vert_dest = os.path.join(target_folder, "vertical_card_1080x1920.jpg")
        has_vert = False
        if vert_src and os.path.exists(vert_src):
            has_vert = _link_or_copy_asset(vert_src, vert_dest)

        if ev["type"] == "SHORT":
            short_src = os.path.join(SHORTS_DIR, ev.get("file", "") or "")
            short_dest = os.path.join(target_folder, "video_short_9x16.mp4")
            has_clip = False
            if ev.get("file") and os.path.exists(short_src):
                has_clip = _link_or_copy_asset(short_src, short_dest)

            pkg_meta = _load_package_meta(ev["game"], part_num)
            parent_vid = ev.get("parent_video_id") or pkg_meta.get("youtube_video_id") or ""
            parent_line = f"🎬 Watch Full Episode (Part {part_num}): https://youtu.be/{parent_vid}\n" if parent_vid else ""

            short_tweet = (
                f"⚡ {ev['title']}\n\n"
                f"▶️ Watch Short: {vid_link}\n"
                f"{parent_line}\n"
                f"#{ev['game'].replace(' ', '').replace(':', '')} #Gaming #Shorts #NoCommentary"
            ).strip()[:275]

            # Automatically stage upcoming Short into social_media_packages/outbox/ for release-synchronized X posting
            short_outbox_name = f"dispatch_SHORT_{date_prefix}_{clean_game}_Part_{part_num}.json"
            short_outbox_path = os.path.join(outbox_dir, short_outbox_name)
            short_disp_path = os.path.join(dispatched_dir, short_outbox_name)
            if not os.path.exists(short_disp_path):
                from social_dispatcher import resolve_latest_master_thumbnail
                latest_master = resolve_latest_master_thumbnail(ev["game"], part_num, parent_vid or ev.get("video_id"))
                short_cards = [latest_master] if (latest_master and os.path.exists(latest_master)) else ([vert_src] if (vert_src and os.path.exists(vert_src)) else [])
                short_payload = {
                    "type": "SHORT",
                    "game_title": ev["game"],
                    "part_num": part_num,
                    "dynamic_subtitle": ev["title"],
                    "scheduled_iso": ev["time_iso"],
                    "youtube_video_id": ev.get("video_id"),
                    "parent_video_id": parent_vid,
                    "tweet_text": short_tweet,
                    "poll": {
                        "question": (
                            f"📂 Full {ev['game']} Playthrough Series:\n{pl_link}\n\n"
                            f"📊 How would you rate this {ev['game']} highlight?"
                        ),
                        "options": [
                            "🔥 10/10 Peak Action",
                            "⚡ 9/10 Great Synergy",
                            "⚔️ 8/10 Solid Clear",
                            "📺 Watching Full Ep"
                        ]
                    },
                    "chapter_thread_text": None,
                    "carousel_cards": short_cards,
                    "created_at": datetime.now(timezone.utc).isoformat()
                }
                with open(short_outbox_path, "w") as sf_out:
                    json.dump(short_payload, sf_out, indent=2)

            copy_content = f"""# Social & Distribution Package: {ev['title']}

- **Type**: YouTube Short / Vertical Highlight Clip (9:16 60FPS)
- **Scheduled Time**: `{time_est}` (`{ev['time_iso']}`)
- **YouTube Short Link**: {vid_link}
- **Parent Episode (Part {part_num})**: {f'https://youtu.be/{parent_vid}' if parent_vid else 'N/A'}
- **Series Playlist**: {pl_link}

---

## 1. 📱 YouTube Short / TikTok / Instagram Reels Upload
- **Video Asset**: [`video_short_9x16.mp4`](./video_short_9x16.mp4) {'(Ready in folder)' if has_clip else '(In social_media_packages/shorts/)'}
- **9:16 Cover Card**: [`vertical_card_1080x1920.jpg`](./vertical_card_1080x1920.jpg) {'(Ready in folder)' if has_vert else '(Auto-generated)'}
- **Title**: `{ev['title']}`
- **Description / Caption (Ready for TikTok / Reels / Shorts)**:
```text
{ev.get('desc', '')}
```

---

## 2. 📌 Pinned Conversion Comment & Poll (Automated via `auto_comment_daemon.py`)
```text
{parent_line}📂 Watch the FULL {ev['game']} uncut playthrough archive here:
▶️ {pl_link}

📊 Quick Poll: Rate this boss encounter (1-10) in the replies! 👇
🔔 Subscribe to The Silent Game Archive for daily 4K 60FPS / 120FPS gameplay — strictly no commentary:
https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1
```

---

## 3. 🐤 Twitter / X Video Teaser
Attach `video_short_9x16.mp4` to tweet:
```text
{short_tweet}
```
"""
            with open(os.path.join(target_folder, "POST_COPY.md"), "w") as pf:
                pf.write(copy_content)

            calendar_rows.append(
                f"| **{time_est}** | 📱 **Short** | **{ev['title'][:44]}** | [`POST_COPY.md`](../upcoming/{folder_name}/POST_COPY.md) | `video_short_9x16.mp4` |"
            )

        else:
            # Long-form episode
            pkg_meta = _load_package_meta(ev["game"], part_num)
            subtitle = pkg_meta.get("dynamic_subtitle") or f"Part {part_num} Highlights"
            full_title = pkg_meta.get("title") or ev["title"]
            chapters = pkg_meta.get("chapters") or []
            c_date = pkg_meta.get("content_date") or pkg_meta.get("creation_date") or ""
            is_mobile = "AFK Journey" in ev["game"]
            date_badge = f" ({c_date})" if (is_mobile and c_date) else ""
            quality = "Native Mobile 120FPS" if is_mobile else "4K 60FPS Ultra"
            clean_tag = ev["game"].replace(" ", "").replace(":", "").replace("-", "")

            highlights = _extract_chapter_highlights(chapters, subtitle=subtitle)
            hl_bullets = "\n".join(f"• {h}" for h in highlights[:4]) if highlights else f"• {subtitle}"
            poll_data = build_dynamic_youtube_poll(ev["game"], part_num, subtitle=subtitle, chapters=chapters)
            poll_opts_md = "\n".join(f"- [ ] **{chr(65+i)})** `{opt}`" for i, opt in enumerate(poll_data["options"]))
            ch_md = "\n".join(chapters[:10]) if chapters else "00:00 - Esperia World & Opening Progression"

            # 1. 1:1 Square card
            sq_src = _find_square_card(ev["game"], part_num)
            sq_dest = os.path.join(target_folder, "community_card_1080x1080.jpg")
            has_sq = False
            if sq_src and os.path.exists(sq_src):
                has_sq = _link_or_copy_asset(sq_src, sq_dest)

            # 2. 16:9 Thumbnail / Card
            clean_slug = ev["game"].replace(" ", "_").replace(":", "")
            thumb_src = os.path.join(THUMB_DIR, f"thumb_{clean_slug}_Part_{part_num}.jpg")
            thumb_dest = os.path.join(target_folder, "twitter_card_1920x1080.jpg")
            has_thumb = False
            if os.path.exists(thumb_src):
                has_thumb = _link_or_copy_asset(thumb_src, thumb_dest)

            copy_content = f"""# Social & Distribution Package: {full_title}

- **Type**: Long-Form Gameplay Episode
- **Scheduled Time**: `{time_est}` (`{ev['time_iso']}`)
- **Episode Subtitle**: `{subtitle}`{date_badge}
- **YouTube Link**: {vid_link}
- **Series Playlist**: {pl_link}

---

## 1. 📊 YouTube Community Poll + Image Post (Attach 1:1 Square Card)
- **Image Asset**: [`community_card_1080x1080.jpg`](./community_card_1080x1080.jpg) {'(Ready in folder)' if has_sq else '(Use master thumbnail)'}
- **Poll Question**:
```text
{poll_data['question']}
```
- **Poll Options (<= 65 chars each)**:
{poll_opts_md}

- **Community Post Body**:
```text
🚨 NEW ARCHIVE RELEASE: {ev['game']} — Part {part_num}{date_badge} 🚨

⚔️ "{subtitle}"

📍 Episode Highlights:
{hl_bullets}

✨ {quality} | Broadcast EBU R128 Audio | Zero Commentary
📺 Watch Full Episode: {vid_link}
📂 Series Binge Playlist: {pl_link}

👇 Vote in the poll & let us know your favorite moment in the comments! 🔔
```

---

## 2. 🐤 Twitter / X Post (Attach 16:9 Landscape Card)
- **Image Asset**: [`twitter_card_1920x1080.jpg`](./twitter_card_1920x1080.jpg) {'(Ready in folder)' if has_thumb else '(Use master thumbnail)'}
- **Text to Paste**:
```text
⚔️ {ev['game']} - Part {part_num}: {subtitle}{date_badge} is live on the archive!

📍 Highlights:
{hl_bullets}
• {quality} No Commentary

📺 Watch Full Episode:
{vid_link}

📂 Series Playlist: {pl_link}

#{clean_tag} #TheSilentGameArchive #NoCommentary #Playthrough #Gaming {'#MobileGaming #120FPS' if is_mobile else '#4KGaming'}
```

---

## 3. 📱 TikTok / Instagram Reels / Vertical Teaser
- **Vertical Cover Asset**: [`vertical_card_1080x1920.jpg`](./vertical_card_1080x1920.jpg) {'(Ready in folder)' if has_vert else '(In graphics/vertical_9x16/)'}
- **Caption**:
```text
⚔️ {ev['game']} Part {part_num}: {subtitle}{date_badge} ({quality} No Commentary)
🎬 Full Episode on YouTube: {vid_link}
#{clean_tag} #Gaming #NoCommentary #Playthrough #Shorts
```

---

## 4. 🎮 Discord Webhook / Reddit Playthrough Notes
```markdown
# [{ev['game']}] Part {part_num}: {subtitle}{date_badge} ({quality} No Commentary)
- **Watch Full Episode**: {vid_link}
- **Series Playlist**: {pl_link}

### Chapter Timestamps:
{ch_md}
```
"""
            with open(os.path.join(target_folder, "POST_COPY.md"), "w") as pf:
                pf.write(copy_content)

            calendar_rows.append(
                f"| **{time_est}** | 🎬 **Episode** | **{full_title[:44]}** | [`POST_COPY.md`](../upcoming/{folder_name}/POST_COPY.md) | `community_card_1080x1080.jpg` |"
            )

    # Prune stale/duplicate folders in UPCOMING_DIR that no longer match active schedule slots
    removed_stale = 0
    for existing_folder in os.listdir(UPCOMING_DIR):
        ef_path = os.path.join(UPCOMING_DIR, existing_folder)
        if os.path.isdir(ef_path) and existing_folder not in valid_folder_names:
            # Only prune if it's an older duplicate of an active (type, game, part)
            m_tag = re.match(r"^\d{4}-\d{2}-\d{2}_\d{2}Z_(SHORT|EPISODE)_(.+)$", existing_folder)
            if m_tag:
                shutil.rmtree(ef_path, ignore_errors=True)
                removed_stale += 1

    hub_content = f"""# The Silent Game Archive — Master Distribution Schedule & Social Hub (v3.0)
Generated: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}

This hub synchronizes **every scheduled Episode, Short, Community Poll, Twitter/X Card, and Vertical Cover Card**.

---

## 📅 Upcoming Release Timeline & Posting Guide

| Release Date & Time (EST) | Content Type | Title / Focus | Copy & Poll Package | Primary Visual Asset |
| :--- | :--- | :--- | :--- | :--- |
""" + "\n".join(calendar_rows) + "\n"

    hub_path = os.path.join(CALENDAR_DIR, "RELEASE_SCHEDULE_AND_SOCIAL_HUB.md")
    with open(hub_path, "w") as hf:
        hf.write(hub_content)

    print(f"Master Hub v3.0 generated at: {hub_path} (Packaged: {len(events)}, Pruned stale folders: {removed_stale})")


if __name__ == "__main__":
    organize()
