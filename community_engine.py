#!/usr/bin/env python3
"""
community_engine.py (v3.0)
==========================
Autonomous YouTube Community Tab Poll Generator, Scheduler & Dispatcher
1. Dynamically builds 4-option interactive YouTube Community Polls from the latest
   episodes in `upload_queue/package_*.json` via `build_dynamic_youtube_poll()`,
   paired with each episode's Studio v3.0 1:1 Square Companion Card (`1080x1080`).
2. Schedules 3 Community Polls / Week (Tue, Thu, Sun @ 3:00 PM EST / 19:00 UTC) plus
   episode-premiere polls.
3. Automatically dispatches due polls (`dispatch_due_community_polls`):
   - Pre-loads the formatted Poll Question + 4 Options (`<= 65 chars`) to the macOS
     clipboard (`pbcopy`) and `social_media_packages/active_poll_clipboard.txt`.
   - Sends a native macOS Notification alerting that the poll + 1:1 Square Card are ready.
   - Supports `--launch-next` to open the YouTube Studio Community Poll dialog directly.
Strictly 0% forbidden terms ('walkthrough').
"""

import os
import sys
import re
import json
import glob
import subprocess
from datetime import datetime, timezone, timedelta

from social_media_generator import build_dynamic_youtube_poll

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQ_GRAPHICS_DIR = os.path.join(BASE_DIR, "social_media_packages", "graphics", "square_1080x1080")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
COMMUNITY_SCHEDULE_FILE = os.path.join(BASE_DIR, "community_schedule.json")
COMMUNITY_MD_FILE = os.path.join(BASE_DIR, "social_media_packages", "community_calendar.md")
ACTIVE_POLL_FILE = os.path.join(BASE_DIR, "social_media_packages", "active_poll_clipboard.txt")

SCHEDULE_STATE_FILE = os.path.join(BASE_DIR, "schedule_state.json")

_GAME_PLAYLIST_FALLBACK = {
    "Grand Theft Auto VI": "PLS0Rl7paVxB0",
    "AFK Journey": "PLfbXkLd7HSzY",
    "Call of Duty: Modern Warfare 4 Multiplayer": "PLCroiscNGaGQ",
    "Call of Duty: Modern Warfare 4 DMZ": "PLCroiscNGaGQ",
}


def get_upcoming_community_dates(num_posts=10):
    """Calculates Daily (7 days/week) YouTube Community Post slots at 16:00 UTC (12:00 PM EDT)."""
    now = datetime.now(timezone.utc)
    cur = now.replace(hour=16, minute=0, second=0, microsecond=0)

    dates = []
    day_step = 0
    while len(dates) < num_posts:
        candidate = cur + timedelta(days=day_step)
        if candidate > now - timedelta(hours=18):
            dates.append(candidate.strftime("%Y-%m-%dT16:00:00Z"))
        day_step += 1
    return dates


def _find_square_card_for_episode(game, part):
    """
    Strictly resolves the matching 1:1 Square Companion Card (preferred) or verified
    same-series Collector Poster thumbnail without cross-game asset leakage.
    """
    is_afk = "afk" in str(game).lower()
    clean_slug = game.replace(" ", "_").replace(":", "")
    norm_slug = re.sub(r"[^a-zA-Z0-9]+", "_", game).strip("_")
    slug_variants = []
    for s in (clean_slug, norm_slug):
        if s and s not in slug_variants:
            slug_variants.append(s)

    candidates = []
    for slug in slug_variants:
        candidates.extend([
            os.path.join(SQ_GRAPHICS_DIR, f"square_{slug}_Part_{part}.jpg"),
            os.path.join(SQ_GRAPHICS_DIR, f"square_{slug}_Part_{part}.png"),
            os.path.join(SQ_GRAPHICS_DIR, slug.lower(), f"square_{slug}_Part_{part}.jpg"),
            os.path.join(SQ_GRAPHICS_DIR, slug.lower(), f"square_{slug}_Part_{part}.png"),
            os.path.join(BASE_DIR, "thumbnails", f"thumb_{slug}_Part_{part}.jpg"),
            os.path.join(BASE_DIR, "thumbnails", f"thumb_{slug}_Part_{part}.png"),
        ])

    if is_afk:
        candidates.extend([
            os.path.join(SQ_GRAPHICS_DIR, "afk_journey", f"square_AFK_Part_{part}.jpg"),
            os.path.join(SQ_GRAPHICS_DIR, "afk_journey", f"square_AFK_Journey_Part_{part}.jpg"),
            os.path.join(BASE_DIR, "thumbnails", f"thumb_AFK_Journey_Part_{part}.jpg"),
        ])

    for c in candidates:
        if os.path.exists(c):
            return c

    # Exact-slug walk inside square graphics only (never cross-match another game)
    allowed_names = set()
    for slug in slug_variants:
        allowed_names.add(f"square_{slug.lower()}_part_{part}.jpg")
        allowed_names.add(f"square_{slug.lower()}_part_{part}.png")
    if is_afk:
        allowed_names.add(f"square_afk_part_{part}.jpg")
        allowed_names.add(f"square_afk_part_{part}.png")

    if os.path.exists(SQ_GRAPHICS_DIR):
        for root, _, files in os.walk(SQ_GRAPHICS_DIR):
            if os.path.basename(root) == "afk_journey" and not is_afk:
                continue
            for f in sorted(files, reverse=True):
                if f.lower() in allowed_names:
                    return os.path.join(root, f)
    return None


def _is_video_public_safe(vid_id):
    if not vid_id or len(str(vid_id).strip()) != 11:
        return False
    try:
        from twitter_publisher import is_youtube_video_public
        return bool(is_youtube_video_public(vid_id))
    except Exception:
        return False


def _collect_dynamic_episode_polls(max_items=10):
    """Pulls verified public episodes from upload_queue/package_*.json and schedule_state.json."""
    pkg_files = sorted(
        glob.glob(os.path.join(QUEUE_DIR, "package_*.json")),
        key=lambda p: os.path.getmtime(p),
        reverse=True
    )
    items = []
    seen_keys = set()
    game_playlists = dict(_GAME_PLAYLIST_FALLBACK)

    # First pass: index known playlists by game title from packages
    for pf in pkg_files:
        try:
            with open(pf) as f:
                data = json.load(f)
            g = data.get("game_title", "")
            pl = data.get("playlist_id", "")
            if g and pl and g not in game_playlists:
                game_playlists[g] = pl
        except Exception:
            continue

    for pf in pkg_files:
        try:
            with open(pf) as f:
                data = json.load(f)
            game = data.get("game_title", "")
            part = int(data.get("part_num", 1) or 1)
            if not game or (game, part) in seen_keys:
                continue
            vid_id = data.get("youtube_video_id") or data.get("video_id") or ""
            if not _is_video_public_safe(vid_id):
                continue

            seen_keys.add((game, part))
            subtitle = data.get("dynamic_subtitle") or f"Part {part}"
            chapters = data.get("chapters") or []
            pl_id = data.get("playlist_id") or game_playlists.get(game) or "PLfbXkLd7HSzY"
            c_date = data.get("content_date") or data.get("creation_date") or ""
            title_str = str(data.get("title", ""))
            has_live = bool(
                data.get("has_live_commentary", False)
                or "live comms" in title_str.lower()
                or "live commentary" in title_str.lower()
            )

            poll = build_dynamic_youtube_poll(game, part, subtitle=subtitle, chapters=chapters)
            clean_tag = re.sub(r"[^a-zA-Z0-9]", "", game)
            style_tag = "#LiveGameplay" if has_live else "#NoCommentary"
            items.append({
                "game": game,
                "part": part,
                "topic": f"Part {part}: {subtitle}" + (f" ({c_date})" if c_date else ""),
                "subtitle": subtitle,
                "question": poll["question"],
                "options": poll["options"],
                "video_url": f"https://youtu.be/{vid_id}",
                "playlist_url": f"https://www.youtube.com/playlist?list={pl_id}",
                "tag": f"#{clean_tag} #Gaming {style_tag}",
                "has_live_commentary": has_live,
                "graphic_card": _find_square_card_for_episode(game, part)
            })
            if len(items) >= max_items:
                items.sort(key=lambda x: (0 if ("grand theft auto" in (x.get("game", "").lower()) or "gta" in (x.get("game", "").lower())) else 1))
                return items
        except Exception:
            continue

    # Secondary verified public source: schedule_state.json (newest first, never private/Shorts)
    if len(items) < max_items and os.path.exists(SCHEDULE_STATE_FILE):
        try:
            with open(SCHEDULE_STATE_FILE) as f:
                sched_data = json.load(f)
            sched_items = list(sched_data.get("scheduled_items", []))
            for s_item in reversed(sched_items):
                if len(items) >= max_items:
                    break
                vid_id = s_item.get("video_id", "")
                title_str = str(s_item.get("title", ""))
                game = s_item.get("game_title", "")
                if not game or not title_str or "#shorts" in title_str.lower():
                    continue
                m_part = re.search(r"Part\s+(\d+)\s*:\s*([^|]+)", title_str, re.IGNORECASE)
                if not m_part:
                    continue
                part = int(m_part.group(1))
                if (game, part) in seen_keys:
                    continue
                if not _is_video_public_safe(vid_id):
                    continue

                seen_keys.add((game, part))
                raw_sub = m_part.group(2).strip()
                subtitle = re.sub(r"\([^)]*\)\s*$", "", raw_sub).strip() or raw_sub
                c_date_m = re.search(r"\(([^)]+)\)\s*$", raw_sub)
                c_date = c_date_m.group(1).strip() if c_date_m else ""
                has_live = ("live comms" in title_str.lower() or "live commentary" in title_str.lower())
                pl_id = game_playlists.get(game, "PLfbXkLd7HSzY")

                poll = build_dynamic_youtube_poll(game, part, subtitle=subtitle)
                clean_tag = re.sub(r"[^a-zA-Z0-9]", "", game)
                style_tag = "#LiveGameplay" if has_live else "#NoCommentary"
                items.append({
                    "game": game,
                    "part": part,
                    "topic": f"Part {part}: {subtitle}" + (f" ({c_date})" if c_date else ""),
                    "subtitle": subtitle,
                    "question": poll["question"],
                    "options": poll["options"],
                    "video_url": f"https://youtu.be/{vid_id}",
                    "playlist_url": f"https://www.youtube.com/playlist?list={pl_id}",
                    "tag": f"#{clean_tag} #Gaming {style_tag}",
                    "has_live_commentary": has_live,
                    "graphic_card": _find_square_card_for_episode(game, part)
                })
        except Exception:
            pass

    items.sort(key=lambda x: (0 if ("grand theft auto" in (x.get("game", "").lower()) or "gta" in (x.get("game", "").lower())) else 1))
    return items


def build_community_schedule():
    """Builds and synchronizes `community_schedule.json` and `community_calendar.md` on a Daily (7 days/week) cadence."""
    target_count = 10
    dates = get_upcoming_community_dates(target_count)

    # Preserve already-dispatched status by slot and (game, topic)
    existing_status = {}
    existing_published_at = {}
    published_by_slot = {}
    published_keys = set()
    if os.path.exists(COMMUNITY_SCHEDULE_FILE):
        try:
            with open(COMMUNITY_SCHEDULE_FILE) as f:
                old_data = json.load(f)
            for p in old_data.get("scheduled_community_posts", []):
                key = (p.get("game"), p.get("topic"))
                st = p.get("status", "staged")
                existing_status[key] = st
                if p.get("published_at"):
                    existing_published_at[key] = p.get("published_at")
                if st == "published" and p.get("scheduled_slot"):
                    gp_key = (p.get("game"), int(p.get("part") or 0))
                    if gp_key not in published_keys and p["scheduled_slot"] not in published_by_slot:
                        published_by_slot[p["scheduled_slot"]] = p
                        published_keys.add(gp_key)
        except Exception:
            pass

    poll_items_all = _collect_dynamic_episode_polls(max_items=target_count + len(published_by_slot) + 2)
    staged_items = [
        it for it in poll_items_all
        if (it.get("game"), int(it.get("part") or 0)) not in published_keys
    ]

    scheduled_posts = []
    md_output = [
        "# YouTube Community Tab & Collector Poster Calendar (v4.0 — Daily Cadence)",
        "",
        "Scheduled Cadence: **Daily (7 Days / Week) at 12:00 PM EDT (16:00 UTC)**.",
        "Alternates between **Interactive 4-Option Community Polls** and **Full-Atmosphere Collector Movie Poster Visual Spotlights**.",
        "",
        "---",
        ""
    ]

    staged_idx = 0
    for idx, p_date in enumerate(dates):
        preserved_slot = published_by_slot.get(p_date)
        if preserved_slot:
            entry = dict(preserved_slot)
            scheduled_posts.append(entry)
            d_display = p_date[:10]
            md_output.append(f"## 📅 Slot: {d_display} (12:00 PM EDT / 16:00 UTC) — [PUBLISHED]")
            md_output.append(f"**Series**: {entry.get('game', '')} | **Episode Focus**: {entry.get('topic', '')}")
            if entry.get("graphic_card") and os.path.exists(str(entry.get("graphic_card"))):
                rel_graphic = os.path.relpath(entry["graphic_card"], BASE_DIR)
                md_output.append(f"**Artwork Card**: [`{rel_graphic}`](../{rel_graphic})")
            md_output.append("\n**Post Copy Body**:\n```text")
            md_output.append(entry.get("copy", ""))
            md_output.append("```\n---\n")
            continue

        if staged_idx >= len(staged_items):
            break
        item_data = staged_items[staged_idx]
        staged_idx += 1

        game = item_data["game"]
        topic = item_data["topic"]
        has_live = bool(item_data.get("has_live_commentary", False))
        matching_graphic = item_data["graphic_card"]
        vid_line = f"🎬 Watch Full Episode: {item_data['video_url']}\n" if item_data.get("video_url") else ""
        pl_label = "Complete Series Playthrough Playlist:" if has_live else "Complete No-Commentary Playthrough Playlist:"
        try:
            from channel_router import resolve_target_channel, get_channel_branding_info
            _item_ch = item_data.get("target_channel_key") or resolve_target_channel(game_title=game, is_short=False).get("channel_key", "main")
            _ch_brand_c = get_channel_branding_info(_item_ch)
            _brand_tag = f"#{_ch_brand_c['name'].replace(' ', '')}"
        except Exception:
            _item_ch = "main"
            _brand_tag = "#TheSilentGameArchive"
        tail_tags = f"{_brand_tag} #LiveGameplay #Playthrough" if has_live else f"{_brand_tag} #Playthrough"

        is_spotlight = (idx % 2 == 1) and bool(matching_graphic and os.path.exists(matching_graphic))
        if is_spotlight:
            use_options = []
            post_type_str = "collector_poster_spotlight"
            post_body = (
                f"🎨 Collector Movie Poster Spotlight: {game} — {topic} 🎨\n\n"
                f"Fresh artwork & key gameplay moments now live! Which encounter from this run stood out the most to you?\n\n"
                f"{vid_line}"
                f"📂 {pl_label}\n"
                f"{item_data['playlist_url']}\n\n"
                f"{item_data['tag']} {tail_tags}"
            )
        else:
            use_options = item_data["options"]
            post_type_str = "interactive_poll_with_companion_card"
            post_body = (
                f"⚔️ {game} — {topic} Community Poll ⚔️\n\n"
                f"{item_data['question']}\n\n"
                f"👇 Vote in the poll below & share your favorite moment in the comments!\n\n"
                f"{vid_line}"
                f"📂 {pl_label}\n"
                f"{item_data['playlist_url']}\n\n"
                f"{item_data['tag']} {tail_tags}"
            )

        status_val = existing_status.get((game, topic), "staged")
        entry = {
            "scheduled_slot": p_date,
            "game": game,
            "target_channel_key": _item_ch,
            "part": item_data.get("part", 1),
            "topic": topic,
            "graphic_card": matching_graphic,
            "post_type": post_type_str,
            "question": item_data["question"],
            "poll_options": use_options,
            "copy": post_body,
            "video_url": item_data.get("video_url", ""),
            "playlist_url": item_data["playlist_url"],
            "has_live_commentary": has_live,
            "status": status_val
        }
        if (game, topic) in existing_published_at:
            entry["published_at"] = existing_published_at[(game, topic)]
        scheduled_posts.append(entry)

        d_display = p_date[:10]
        md_output.append(f"## 📅 Slot: {d_display} (12:00 PM EDT / 16:00 UTC) — [{status_val.upper()}]")
        md_output.append(f"**Series**: {game} | **Episode Focus**: {topic} | **Type**: `{post_type_str}`")
        if matching_graphic:
            rel_graphic = os.path.relpath(matching_graphic, BASE_DIR)
            md_output.append(f"**Artwork Card**: [`{rel_graphic}`](../{rel_graphic})")
        if use_options:
            md_output.append(f"**Poll Question**: `{item_data['question']}`")
            md_output.append("**Poll Options (<= 65 chars)**:")
            for opt in use_options:
                md_output.append(f"- [ ] `{opt}`")
        md_output.append("\n**Post Copy Body**:\n```text")
        md_output.append(post_body)
        md_output.append("```\n---\n")

    with open(COMMUNITY_SCHEDULE_FILE, "w") as f:
        json.dump({
            "scheduled_community_posts": scheduled_posts,
            "last_updated": datetime.now(timezone.utc).isoformat()
        }, f, indent=2)

    with open(COMMUNITY_MD_FILE, "w") as f:
        f.write("\n".join(md_output))

    return scheduled_posts


YT_COOKIES_FILE = os.path.expanduser("~/.youtube_community_cookies.json")


def has_valid_youtube_community_session() -> bool:
    """Checks if saved YouTube Community cookies (SAPISID/SID/LOGIN_INFO) exist."""
    if os.path.exists(YT_COOKIES_FILE):
        try:
            cookies = json.load(open(YT_COOKIES_FILE))
            if any(c.get("name") in ("SAPISID", "__Secure-3PAPISID", "SID", "LOGIN_INFO") and c.get("value") for c in cookies):
                return True
        except Exception:
            pass
    return False


def publish_community_post_via_browser(post: dict, require_cdp_running: bool = False) -> dict:
    """
    Autonomously publishes a YouTube Community Post (with 4-option Interactive Poll or 1:1 Square Card)
    on https://www.youtube.com/@thesilentgamearchive/posts using the persistent CDP Chrome instance (9224).
    When `require_cdp_running=True`, exits cleanly as `skipped_cdp_offline` if Chrome CDP 9224 is not open.
    """
    import time
    import urllib.request
    from playwright.sync_api import sync_playwright

    cdp_url = "http://127.0.0.1:9224"
    try:
        urllib.request.urlopen(f"{cdp_url}/json", timeout=1.5)
    except Exception:
        if require_cdp_running:
            return {"status": "skipped_cdp_offline", "game": post.get("game")}
        profile_dir = os.path.expanduser("~/.tiktok_chrome_profile")
        os.makedirs(profile_dir, exist_ok=True)
        subprocess.run([
            "open", "-g", "-na", "Google Chrome", "--args",
            f"--user-data-dir={os.path.abspath(profile_dir)}",
            "--remote-debugging-port=9224",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ])
        for _ in range(10):
            time.sleep(1.0)
            try:
                urllib.request.urlopen(f"{cdp_url}/json", timeout=2)
                break
            except Exception:
                pass

    with sync_playwright() as p:
        is_cdp = False
        browser = None
        try:
            browser = p.chromium.connect_over_cdp(cdp_url)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            is_cdp = True
        except Exception as cdp_err:
            print(f"[COMMUNITY ENGINE] CDP 9224 fallback to direct Chromium context ({cdp_err})")
            browser = p.chromium.launch(
                channel="chrome",
                headless=True,
                args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
            )
            ctx = browser.new_context(
                viewport={"width": 1360, "height": 920},
                user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            )

        # Only seed cookies from backup JSON if the persistent profile doesn't already have SAPISID
        existing_yt = [c for c in ctx.cookies() if "youtube" in c.get("domain", "") and c.get("name") in ("SAPISID", "__Secure-1PSID")]
        if not existing_yt and os.path.exists(YT_COOKIES_FILE):
            try:
                yt_cookies = json.load(open(YT_COOKIES_FILE))
                clean_cookies = [c for c in yt_cookies if not c.get("name", "").startswith("__Host-")]
                ctx.add_cookies(clean_cookies)
            except Exception:
                pass

        yt_pages = [
            pg for pg in ctx.pages
            if "youtube.com" in (pg.url or "")
            and not (pg.url or "").startswith(("chrome://", "devtools://", "chrome-extension://"))
        ]
        page = yt_pages[0] if yt_pages else ctx.new_page()
        owns_page = not bool(yt_pages)
        if is_cdp:
            try:
                page.bring_to_front()
            except Exception:
                pass
        page.set_viewport_size({"width": 1360, "height": 920})
        try:
            from channel_router import resolve_target_channel, get_channel_branding_info
            post_ch = (
                post.get("target_channel_key")
                or resolve_target_channel(game_title=post.get("game", ""), is_short=False).get("channel_key", "main")
            )
            br_info = get_channel_branding_info(post_ch)
            ch_url = br_info.get("channel_url") or "https://www.youtube.com/@thesilentgamearchive"
            ch_disp_name = br_info.get("name") or "The Silent Game Archive"
            ch_slug_url = ch_url.replace("https://", "").replace("http://", "")
        except Exception:
            ch_url = "https://www.youtube.com/@thesilentgamearchive"
            ch_disp_name = "The Silent Game Archive"
            ch_slug_url = "www.youtube.com/@thesilentgamearchive"
        posts_url = f"{ch_url}/posts"
        try:
            page.goto(posts_url, wait_until="domcontentloaded", timeout=45000)
            dialog = page.locator("ytd-backstage-post-dialog-renderer, button[aria-label='Add a text poll']").first
            try:
                dialog.wait_for(state="attached", timeout=12000)
            except Exception:
                # Switch to Brand Account if on personal channel
                from urllib.parse import quote as _url_quote
                page.goto(f"https://www.youtube.com/channel_switcher?next={_url_quote(posts_url, safe='')}", wait_until="domcontentloaded", timeout=30000)
                time.sleep(4.0)
                sga = page.get_by_text(ch_disp_name)
                if sga.count() > 0:
                    sga.first.click()
                    time.sleep(5.0)
                if posts_url not in page.url and ch_slug_url.split("/")[-1] not in page.url:
                    page.goto(posts_url, wait_until="domcontentloaded", timeout=30000)
                dialog.wait_for(state="attached", timeout=12000)

            # Backup fresh rotated cookies to YT_COOKIES_FILE
            try:
                fresh_cookies = [c for c in ctx.cookies() if "youtube" in c.get("domain", "") or "google" in c.get("domain", "")]
                with open(YT_COOKIES_FILE, "w") as cf:
                    json.dump(fresh_cookies, cf, indent=2)
            except Exception:
                pass

            copy_text = post.get("copy", "").strip()
            options = post.get("poll_options", [])
            graphic_card = post.get("graphic_card")
            attached_mode = "text"

            # 1. If poll_options are present, create an interactive 4-option Text Poll
            if options:
                try:
                    page.locator('button[aria-label="Add a text poll"]').first.wait_for(state="visible", timeout=8000)
                    vis_poll_btns = [b for b in page.locator('button[aria-label="Add a text poll"]').all() if b.is_visible()]
                    if vis_poll_btns:
                        vis_poll_btns[0].click()
                        time.sleep(1.5)
                        for idx, opt_text in enumerate(options[:4]):
                            if idx >= 2:
                                vis_add_btns = [b for b in page.locator('button[aria-label="Add another option"], button[aria-label="Add option"]').all() if b.is_visible()]
                                if vis_add_btns:
                                    vis_add_btns[0].click()
                                    time.sleep(0.6)
                            vis_opts = [inp for inp in page.locator('input[placeholder="Add option"]').all() if inp.is_visible()]
                            if idx < len(vis_opts):
                                vis_opts[idx].click()
                                time.sleep(0.2)
                                vis_opts[idx].fill(opt_text[:65])
                                time.sleep(0.3)
                        attached_mode = "poll"
                except Exception as poll_err:
                    print(f"Poll attach note: {poll_err}")

            # 2. Otherwise if graphic_card is present and no poll was attached, attach 1:1 Square Card
            if attached_mode == "text" and graphic_card and os.path.exists(graphic_card):
                try:
                    vis_img_btns = [b for b in page.locator('button[aria-label="Add an image"]').all() if b.is_visible()]
                    if vis_img_btns:
                        vis_img_btns[0].click()
                        time.sleep(1.5)
                        file_in = page.locator('input[type="file"]').first
                        file_in.set_input_files(os.path.abspath(graphic_card))
                        time.sleep(5.0)
                        attached_mode = "image"
                except Exception:
                    pass

            # 3. Fill the main post text (#contenteditable-root)
            vis_editors = [el for el in page.locator("#contenteditable-root").all() if el.is_visible()]
            editor = vis_editors[0] if vis_editors else page.locator("#contenteditable-root").first
            editor.click()
            time.sleep(0.5)
            page.keyboard.insert_text(copy_text)
            page.keyboard.type(" ")
            time.sleep(1.5)

            # 4. Click the primary Post button
            vis_submits = [el for el in page.locator('button[aria-label="Post"]').all() if el.is_visible() and el.is_enabled()]
            submit_btn = vis_submits[0] if vis_submits else page.locator('button[aria-label="Post"]:not([disabled])').first
            submit_btn.click(timeout=15000)
            time.sleep(6.0)
            page.screenshot(path="/tmp/yt_community_last_post.png")
            if owns_page:
                page.close()
            if not is_cdp and browser:
                browser.close()
            return {"status": "published", "mode": attached_mode, "game": post.get("game")}
        except Exception as e:
            if owns_page:
                try:
                    page.close()
                except Exception:
                    pass
            if not is_cdp and browser:
                try:
                    browser.close()
                except Exception:
                    pass
            return {"status": "error", "error": str(e)}


def dispatch_due_community_polls(launch_browser=False, require_cdp_running: bool = False):
    """
    Checks `community_schedule.json` for any staged Community Poll whose slot has arrived,
    publishes it autonomously via `publish_community_post_via_browser()` if YouTube cookies are present,
    and also copies the formatted poll to `active_poll_clipboard.txt`.
    """
    if not os.path.exists(COMMUNITY_SCHEDULE_FILE):
        build_community_schedule()

    try:
        with open(COMMUNITY_SCHEDULE_FILE) as f:
            data = json.load(f)
    except Exception:
        return []

    posts = data.get("scheduled_community_posts", [])
    now = datetime.now(timezone.utc)
    dispatched = []

    for post in posts:
        if post.get("status") == "published" and not launch_browser:
            continue
        slot_str = post.get("scheduled_slot", "")
        try:
            slot_dt = datetime.fromisoformat(slot_str.replace("Z", "+00:00"))
        except Exception:
            slot_dt = now

        if now >= slot_dt or launch_browser:
            opts_formatted = "\n".join(f"Option {i+1}: {opt}" for i, opt in enumerate(post.get("poll_options", [])))
            clipboard_bundle = (
                f"{post.get('copy', '')}\n\n"
                f"=== YOUTUBE COMMUNITY POLL OPTIONS (<= 65 chars) ===\n"
                f"Question: {post.get('question', '')}\n"
                f"{opts_formatted}\n"
                f"1:1 Square Card: {post.get('graphic_card', '')}\n"
            )
            with open(ACTIVE_POLL_FILE, "w") as af:
                af.write(clipboard_bundle)

            pub_res = publish_community_post_via_browser(post, require_cdp_running=require_cdp_running)
            if pub_res.get("status") == "skipped_cdp_offline":
                break
            if pub_res.get("status") == "published":
                post["status"] = "published"
                post["published_at"] = now.isoformat()
                dispatched.append(post)
                break
            elif launch_browser:
                subprocess.run(["open", "https://www.youtube.com/@thesilentgamearchive/community"], check=False)
                break

    if dispatched:
        with open(COMMUNITY_SCHEDULE_FILE, "w") as f:
            json.dump(data, f, indent=2)

    return dispatched


if __name__ == "__main__":
    scheduled = build_community_schedule()
    print(f"✅ Synchronized {len(scheduled)} dynamic YouTube Community Polls -> {COMMUNITY_MD_FILE}")
    if "--launch-next" in sys.argv:
        dispatch_due_community_polls(launch_browser=True)
    elif "--dispatch" in sys.argv:
        d = dispatch_due_community_polls(launch_browser=False)
        print(f"Dispatched {len(d)} due Community Poll(s).")

