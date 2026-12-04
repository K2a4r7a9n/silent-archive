#!/usr/bin/env python3
"""
Silent Archive Release-Synchronized Social & Poll Dispatcher (v3.0)
===================================================================
Synchronizes social media, Discord announcements, and YouTube Community Polls
to the exact moment a video premieres on YouTube:
1. Outbox queue keyed by ISO release timestamps (`social_media_packages/outbox/`).
2. 3-Frame Visual Carousel generation (Studio v3.0 1:1 Square Master + 2 Action Keyframes).
3. Automated dispatch at premiere time:
   - Twitter / X (`twitter_publisher.py`)
   - Discord Webhook Rich Embeds (`DISCORD_WEBHOOK_URL` in `.env`)
   - YouTube Community Poll Auto-Stager (`community_engine.py`)
   - Native macOS Premiere Notification
"""

import os
import re
import sys
import json
import shutil
import subprocess
import urllib.request
from datetime import datetime, timezone
from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")
OUTBOX_DIR = os.path.join(SOCIAL_DIR, "outbox")
DISPATCHED_DIR = os.path.join(SOCIAL_DIR, "dispatched")
SENT_DIR = os.path.join(SOCIAL_DIR, "sent")
CAROUSEL_DIR = os.path.join(SOCIAL_DIR, "graphics", "carousels")
DISPATCH_LEDGER_FILE = os.path.join(BASE_DIR, "logs", "social_dispatch_ledger.json")

os.makedirs(OUTBOX_DIR, exist_ok=True)
os.makedirs(DISPATCHED_DIR, exist_ok=True)
os.makedirs(SENT_DIR, exist_ok=True)
os.makedirs(CAROUSEL_DIR, exist_ok=True)
os.makedirs(os.path.dirname(DISPATCH_LEDGER_FILE), exist_ok=True)


def _load_dispatch_ledger():
    if os.path.exists(DISPATCH_LEDGER_FILE):
        try:
            with open(DISPATCH_LEDGER_FILE) as lf:
                data = json.load(lf)
            if isinstance(data, dict):
                data.setdefault("daily_counts", {})
                data.setdefault("last_episode_dispatch_epoch", 0.0)
                data.setdefault("history", [])
                return data
        except Exception:
            pass
    return {"daily_counts": {}, "last_episode_dispatch_epoch": 0.0, "history": []}


def _save_dispatch_ledger(ledger):
    try:
        ledger["history"] = (ledger.get("history") or [])[-100:]
        with open(DISPATCH_LEDGER_FILE, "w") as lf:
            json.dump(ledger, lf, indent=2)
    except Exception as e:
        print(f"[SOCIAL DISPATCHER] Ledger save note: {e}")


def _load_env_var(key_name):
    val = os.environ.get(key_name)
    if not val and os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE) as f:
                for line in f:
                    if line.startswith(f"{key_name}="):
                        val = line.strip().split("=", 1)[1].strip(' "\'')
                        break
        except Exception:
            pass
    return val


def resolve_latest_master_thumbnail(game_title, part_num, video_id=None):
    """
    Dynamically resolves the newest 16:9 Option B Full-Atmosphere 3D Collector Movie Poster
    across thumbnails/thumb_{video_id}.jpg, thumbnails/thumb_{game_clean}_Part_{part}.jpg,
    and upload_queue/package_*.json so stale thumbnails are never tweeted.
    """
    game_clean = (game_title or "Game").replace(" ", "_").replace(":", "")
    candidates = []
    if video_id:
        candidates.append(os.path.join(BASE_DIR, "thumbnails", f"thumb_{video_id}.jpg"))
    candidates.append(os.path.join(BASE_DIR, "thumbnails", f"thumb_{game_clean}_Part_{part_num}.jpg"))

    pkg_path = os.path.join(BASE_DIR, "upload_queue", f"package_{game_clean}_Part_{part_num}.json")
    if os.path.exists(pkg_path):
        try:
            with open(pkg_path) as pf:
                pdata = json.load(pf)
            tp = pdata.get("thumbnail_path") or (pdata.get("metadata") or {}).get("thumbnail_path")
            if tp:
                candidates.append(tp if os.path.isabs(tp) else os.path.join(BASE_DIR, tp))
            pkg_vid = pdata.get("youtube_video_id") or pdata.get("video_id")
            if pkg_vid:
                candidates.append(os.path.join(BASE_DIR, "thumbnails", f"thumb_{pkg_vid}.jpg"))
        except Exception:
            pass

    existing = [c for c in candidates if c and os.path.exists(c)]
    if existing:
        return max(existing, key=lambda x: os.path.getmtime(x))
    return None


def build_3_frame_carousel(metadata, output_dir):
    """
    Returns the single verified 16:9 Master Collector Movie Poster (`1920x1080`) for X/Twitter.
    Attaching a single 16:9 Master Thumbnail ensures X/Twitter displays the full-width 16:9
    3D Collector Poster across the timeline without cropping it into a multi-image grid or
    exposing raw uncurated/loading-screen keyframes (`card2`/`card3`).
    """
    os.makedirs(output_dir, exist_ok=True)
    game_clean = metadata.get("game_title", "Game").replace(" ", "_").replace(":", "")
    part = metadata.get("part_num", 1)
    vid_id = metadata.get("youtube_video_id") or metadata.get("video_id")

    master_thumb = resolve_latest_master_thumbnail(metadata.get("game_title", "Game"), part, vid_id)
    if master_thumb and os.path.exists(master_thumb):
        c1 = os.path.join(output_dir, f"carousel_{game_clean}_Part_{part}_card1.jpg")
        shutil.copy2(master_thumb, c1)
        return [c1]

    sq_candidates = [
        os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080", f"square_{game_clean}_Part_{part}.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080", "afk_journey", f"square_AFK_Part_{part}.jpg"),
        os.path.join(SOCIAL_DIR, "graphics", "square_1080x1080", "afk_journey", f"square_{game_clean}_Part_{part}.jpg"),
    ]
    for sq_path in sq_candidates:
        if os.path.exists(sq_path):
            c1 = os.path.join(output_dir, f"carousel_{game_clean}_Part_{part}_card1.jpg")
            shutil.copy2(sq_path, c1)
            return [c1]

    return []


def post_discord_webhook(payload):
    """Posts a rich embed premiere announcement + poll to Discord if DISCORD_WEBHOOK_URL is set."""
    webhook_url = _load_env_var("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        return False

    game = payload.get("game_title", "Game")
    part = payload.get("part_num", 1)
    subtitle = payload.get("dynamic_subtitle") or f"Part {part}"
    vid_id = payload.get("youtube_video_id") or ""
    vid_url = f"https://www.youtube.com/watch?v={vid_id}" if vid_id else "https://www.youtube.com/@thesilentgamearchive"
    poll = payload.get("poll") or {}
    poll_q = poll.get("question", "")
    poll_opts = "\n".join(f"**{chr(65+i)})** {o}" for i, o in enumerate(poll.get("options", [])))

    embed_desc = payload.get("community_text") or f"Watch {game} Part {part}: {subtitle} in ultra-high fidelity with zero commentary."
    if poll_q and poll_opts:
        embed_desc += f"\n\n📊 **Episode Poll**: {poll_q}\n{poll_opts}"

    discord_body = {
        "username": "The Silent Game Archive",
        "embeds": [
            {
                "title": f"🎬 NEW RELEASE: {game} — Part {part}: {subtitle}",
                "url": vid_url,
                "description": embed_desc[:2000],
                "color": 16760576,
                "image": {"url": f"https://i.ytimg.com/vi/{vid_id}/maxresdefault.jpg"} if vid_id else {},
                "footer": {"text": "The Silent Game Archive • 4K 60FPS / 120FPS No Commentary"}
            }
        ]
    }
    try:
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps(discord_body).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "SilentArchiveBot/3.0"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status in (200, 204)
    except Exception as e:
        print(f"[DISCORD WEBHOOK NOTE] {e}")
        return False


def _clean_chapter_line(raw_line, max_chars=44):
    """Formats a chapter timestamp line cleanly on whole-word boundaries with zero chopped syllables or [Menu] tags."""
    s = str(raw_line).strip().lstrip("•").strip()
    # Convert 00:MM:SS -> MM:SS
    s = re.sub(r"^00:(\d{2}:\d{2})\b", r"\1", s)
    # Always strip bracketed tags like [Menu]:, [Combat]:, [Dura's Trials]:
    s = re.sub(r"(\d{1,2}:\d{2}(?::\d{2})?\s*-\s*)\[[^\]]+\]:?\s*", r"\1", s)
    # Strip verbose category prefixes like 'Main Quest: ' or 'Elite Challenge: ' if line is long
    if len(s) > max_chars:
        s = re.sub(r"^(\d{1,2}:\d{2}(?::\d{2})?\s*-\s*)(?:Main Quest|Side Quest|Elite Challenge|Boss Battle|Crafting|World Exploration|Exploration|Combat|Arena):\s*", r"\1", s, flags=re.I)
    # If there's a secondary ' - ' description making it too long, keep the primary quest/boss name
    if len(s) > max_chars and s.count(" - ") >= 2:
        parts = s.split(" - ")
        candidate = f"{parts[0]} - {parts[1].strip()}"
        if len(candidate) >= 14:
            s = candidate
    if len(s) > max_chars:
        words = s.split()
        out = []
        for w in words:
            cand = " ".join(out + [w])
            if len(cand) <= max_chars:
                out.append(w)
            else:
                break
        s = " ".join(out).rstrip("-:,;")
    return f"• {s}"


def _build_chapter_thread_text(metadata):
    """Builds Tweet #3 of the Premiere Thread: Key Chapter Timestamps + Full Series Binge Playlist (never truncating URL)."""
    game = metadata.get("game_title", "Game")
    part = metadata.get("part_num", 1)
    chapters = metadata.get("chapters", [])
    playlist_id = metadata.get("playlist_id", "")
    try:
        from channel_router import resolve_target_channel, get_channel_branding_info, get_channel_playlist_id
        ch_key = metadata.get("target_channel_key") or resolve_target_channel(
            game_title=game, is_ambiance=bool(metadata.get("is_ambiance")), is_short=False
        ).get("channel_key", "main")
        ch_brand = get_channel_branding_info(ch_key)
    except Exception:
        ch_key = "main"
        ch_brand = {"channel_url": "https://www.youtube.com/@thesilentgamearchive"}

    if not playlist_id:
        pl_url = ""
        if ch_key != "main":
            try:
                pid_c = get_channel_playlist_id(ch_key, game_title=game)
                if pid_c:
                    pl_url = f"https://www.youtube.com/playlist?list={pid_c}"
            except Exception:
                pass
        else:
            try:
                from auto_comment_daemon import get_playlist_for_game
                _, pl_url = get_playlist_for_game(game, channel_key=ch_key)
            except Exception:
                pl_url = ""
        pl_link = pl_url or f"{ch_brand.get('channel_url', 'https://www.youtube.com/@thesilentgamearchive')}/playlists"
    else:
        pl_link = f"https://www.youtube.com/playlist?list={playlist_id}"

    banned_ch = (
        "battle modes", "routines menu", "hero lineup", "team formation", "game start",
        "game launch", "main menu", "loading", "settings", "inventory", "synthesizing",
        "allocating", "production queue", "tutorial", "recap", ".com", "map overview",
    )
    ch_lines = []
    for ch in chapters:
        if isinstance(ch, dict):
            raw = f"{ch.get('timestamp_str', '00:00')} - {ch.get('title', '')}"
        else:
            raw = str(ch)
        cleaned_line = _clean_chapter_line(raw, max_chars=44)
        # Skip OCR-noisy chapter lines (containing stray periods/commas or too many 1-2 char tokens)
        label_part = cleaned_line.split(" - ", 1)[1] if " - " in cleaned_line else cleaned_line
        if any(b in cleaned_line.lower() for b in banned_ch):
            continue
        if any(p in label_part for p in (". ", " ,", " : ", " ;")):
            continue
        short_toks = [w for w in label_part.split() if len(w) <= 2 and w.lower() not in ("in", "of", "at", "to", "on", "ii", "iv", "&")]
        if len(short_toks) >= 2:
            continue
        if cleaned_line not in ch_lines:
            ch_lines.append(cleaned_line)
        if len(ch_lines) >= 3:
            break

    ch_block = "\n".join(ch_lines) if ch_lines else f"• Full {game} Part {part} Playthrough"
    text = (
        f"📑 {game} Part {part} Key Chapters:\n"
        f"{ch_block}\n\n"
        f"📂 Binge the Full Series Playlist:\n"
        f"{pl_link}"
    )
    return text


def queue_social_release(metadata):
    """Saves a social + poll + chapter thread package into the outbox keyed by its scheduled premiere date."""
    game = metadata.get("game_title", "Game").replace(" ", "_").replace(":", "")
    part = metadata.get("part_num", 1)
    scheduled_iso = metadata.get("scheduled_iso") or metadata.get("scheduled_time") or datetime.now(timezone.utc).isoformat()

    pkg_name = f"dispatch_{game}_Part_{part}.json"
    pkg_path = os.path.join(OUTBOX_DIR, pkg_name)

    carousel_cards = build_3_frame_carousel(metadata, CAROUSEL_DIR)
    social_posts = metadata.get("social_posts") or {}
    poll_data = social_posts.get("poll")
    if not poll_data:
        try:
            from social_media_generator import build_dynamic_youtube_poll
            poll_data = build_dynamic_youtube_poll(
                metadata.get("game_title", "Game"),
                part,
                subtitle=metadata.get("dynamic_subtitle", ""),
                chapters=metadata.get("chapters", [])
            )
        except Exception:
            poll_data = {}

    chapter_thread_text = _build_chapter_thread_text(metadata)
    try:
        from channel_router import resolve_target_channel
        ch_key = metadata.get("target_channel_key") or resolve_target_channel(
            game_title=metadata.get("game_title", ""),
            is_ambiance=bool(metadata.get("is_ambiance")),
            is_short=False,
        ).get("channel_key", "main")
    except Exception:
        ch_key = "main"

    payload = {
        "type": "EPISODE",
        "game_title": metadata.get("game_title"),
        "target_channel_key": ch_key,
        "part_num": part,
        "dynamic_subtitle": metadata.get("dynamic_subtitle", ""),
        "scheduled_iso": scheduled_iso,
        "youtube_video_id": metadata.get("youtube_video_id") or metadata.get("video_id"),
        "tweet_text": social_posts.get("twitter"),
        "community_text": social_posts.get("community_post"),
        "poll": poll_data,
        "chapter_thread_text": chapter_thread_text,
        "carousel_cards": carousel_cards,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    with open(pkg_path, "w") as f:
        json.dump(payload, f, indent=2)

    try:
        from community_engine import build_community_schedule
        build_community_schedule()
    except Exception:
        pass

    print(f"📬 Queued release-synchronized social & poll package: {pkg_path} (Target: {scheduled_iso})")
    return pkg_path


def dispatch_pending_releases(max_dispatches: int = 1):
    """Checks outbox and dispatches packages (3-part Episode threads + Daily Shorts + Polls) whose scheduled release time has arrived."""
    now = datetime.now(timezone.utc)
    dispatched = []

    if os.path.exists(OUTBOX_DIR):
        # Prioritize EPISODE packages first, then recent SHORT packages
        outbox_files = sorted(
            [f for f in os.listdir(OUTBOX_DIR) if f.endswith(".json")],
            key=lambda fn: (1 if "SHORT" in fn else 0, fn),
        )
        for f in outbox_files:
            if len(dispatched) >= max_dispatches:
                break
            p = os.path.join(OUTBOX_DIR, f)
            try:
                with open(p) as pkg_f:
                    payload = json.load(pkg_f)
            except Exception:
                continue

            sched_str = payload.get("scheduled_iso")
            if not sched_str:
                continue

            try:
                sched_dt = datetime.fromisoformat(sched_str.replace("Z", "+00:00"))
            except Exception:
                sched_dt = now

            if now >= sched_dt:
                g_title = payload.get("game_title", "Game")
                p_num = payload.get("part_num", 1)
                pkg_type = payload.get("type", "EPISODE")
                vid_id = payload.get("youtube_video_id") or payload.get("short_video_id")
                tweet_text = payload.get("tweet_text") or ""

                # Expire legacy SHORT outbox notifications older than 48 hours so they never flood X
                if pkg_type == "SHORT" and (now - sched_dt).total_seconds() > 48 * 3600:
                    dest = os.path.join(DISPATCHED_DIR, f)
                    shutil.move(p, dest)
                    continue

                # Expire stale EPISODE outbox packages older than 72 hours so backlog bursts never hit X
                if pkg_type == "EPISODE" and (now - sched_dt).total_seconds() > 72 * 3600:
                    payload["x_skipped_reason"] = "expired_stale_window"
                    payload["expired_at"] = now.isoformat()
                    try:
                        with open(p, "w") as wf:
                            json.dump(payload, wf, indent=2)
                    except Exception:
                        pass
                    dest = os.path.join(SENT_DIR, f)
                    shutil.move(p, dest)
                    print(f"🧹 [SOCIAL DISPATCHER] Archived stale EPISODE (>72h past schedule): {f} -> sent/")
                    continue

                # Strictly verify the YouTube video is ACTUALLY PUBLIC on YouTube right now before announcing!
                from twitter_publisher import is_youtube_video_public, publish_tweet, is_x_credits_depleted
                import re
                check_ids = [vid_id] if vid_id else []
                check_ids.extend(re.findall(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|shorts/))([A-Za-z0-9_-]{11})", tweet_text))
                if any(cid and not is_youtube_video_public(cid) for cid in set(check_ids)):
                    # Keep in outbox until YouTube actually flips the scheduled video to Public
                    continue

                # 1. Trigger Discord Webhook for EPISODE (TikTok uploads are handled exclusively by tiktok_publisher.py's unified 2/day schedule!)
                payload_dirty = False
                if pkg_type == "EPISODE" and not payload.get("discord_dispatched"):
                    post_discord_webhook(payload)
                    payload["discord_dispatched"] = True
                    payload_dirty = True
                elif pkg_type == "SHORT" and not payload.get("tiktok_dispatched"):
                    payload["tiktok_dispatched"] = True
                    payload_dirty = True

                if payload_dirty:
                    try:
                        with open(p, "w") as wf:
                            json.dump(payload, wf, indent=2)
                    except Exception:
                        pass

                if is_x_credits_depleted():
                    continue

                # Enforce >=3.0h X spacing and max 4 EPISODE dispatches per UTC day via logs/social_dispatch_ledger.json
                d_ledger = _load_dispatch_ledger()
                today_key = now.strftime("%Y-%m-%d")
                today_cnt = int(d_ledger.get("daily_counts", {}).get(today_key, 0) or 0)
                last_ep_ts = float(d_ledger.get("last_episode_dispatch_epoch", 0.0) or 0.0)
                if pkg_type == "EPISODE":
                    if today_cnt >= 4:
                        print(f"⏳ [X RATE CAP] Reached 4/day EPISODE X dispatch cap for {today_key}; keeping {f} queued.")
                        continue
                    if last_ep_ts > 0 and (now.timestamp() - last_ep_ts) < 3.0 * 3600:
                        print(f"⏳ [X SPACING CAP] Enforcing >=3.0h interval between EPISODE X posts; keeping {f} queued.")
                        continue

                print(f"🚀 [PREMIERE TIME ARRIVED & VERIFIED PUBLIC] Dispatching {pkg_type} X thread for {g_title} Part {p_num}...")

                # 2. Trigger Twitter/X publisher (Full 3-Tweet Thread for EPISODE; Native 9:16 MP4 Autoplay Clip for SHORT)
                short_mp4 = payload.get("video_file") or ""
                if pkg_type == "SHORT" and not short_mp4:
                    sched_p = os.path.join(BASE_DIR, "shorts_schedule.json")
                    if os.path.exists(sched_p):
                        s_list = json.load(open(sched_p)).get("scheduled_shorts", [])
                        for s_it in s_list:
                            if (vid_id and s_it.get("video_id") == vid_id) or (s_it.get("game") == g_title and s_it.get("part") == p_num):
                                cand_mp4 = os.path.join(SOCIAL_DIR, "shorts", s_it.get("file", ""))
                                if os.path.exists(cand_mp4):
                                    short_mp4 = cand_mp4
                                    break

                latest_master = resolve_latest_master_thumbnail(g_title, p_num, vid_id)
                if pkg_type == "SHORT" and short_mp4 and os.path.exists(short_mp4):
                    cards = [short_mp4]
                elif latest_master and os.path.exists(latest_master):
                    cards = [latest_master]
                else:
                    cards = [c for c in (payload.get("carousel_cards") or []) if c and os.path.exists(c)][:1]
                poll_obj = payload.get("poll") or {}
                poll_q = poll_obj.get("question") if isinstance(poll_obj, dict) else None
                chapter_thread_text = payload.get("chapter_thread_text")
                tweet_ok = True
                if tweet_text:
                    try:
                        tweet_ok = bool(publish_tweet(
                            tweet_text,
                            cards if cards else None,
                            reply_prompt=poll_q,
                            poll_data=poll_obj if (isinstance(poll_obj, dict) and poll_obj.get("options")) else None,
                            chapter_thread_text=chapter_thread_text,
                        ))
                    except Exception as te:
                        print(f"[TWITTER NOTE] {te}")
                        tweet_ok = False

                if not tweet_ok:
                    print(f"⏳ [RETRY QUEUED] Keeping {f} in outbox to retry on next cycle.")
                    continue

                if pkg_type == "EPISODE":
                    d_ledger["last_episode_dispatch_epoch"] = now.timestamp()
                    d_ledger.setdefault("daily_counts", {})[today_key] = today_cnt + 1
                    d_ledger.setdefault("history", []).append({
                        "ts": now.isoformat(),
                        "game": g_title,
                        "part": p_num,
                        "video_id": vid_id,
                        "file": f,
                    })
                    _save_dispatch_ledger(d_ledger)

                # 3. Native macOS Notification
                try:
                    sub = payload.get("dynamic_subtitle") or f"Part {p_num}"
                    msg = f"{g_title} Part {p_num} ({sub}) is now LIVE on YouTube, X & TikTok!"
                    script = f'display notification "{msg}" with title "The Silent Game Archive" subtitle "Premiere Dispatched"'
                    subprocess.run(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception:
                    pass

                # 4. Move to dispatched
                dest = os.path.join(DISPATCHED_DIR, f)
                shutil.move(p, dest)
                dispatched.append(payload)

    # Also check & dispatch any due YouTube Community Tab Polls
    try:
        from community_engine import dispatch_due_community_polls
        c_dispatched = dispatch_due_community_polls(launch_browser=False)
        if c_dispatched:
            print(f"[COMMUNITY ENGINE] Dispatched {len(c_dispatched)} scheduled Community Post(s).")
    except Exception as ce:
        print(f"[COMMUNITY ENGINE ERROR] {ce}")

    return dispatched


if __name__ == "__main__":
    d = dispatch_pending_releases()
    print(f"[SOCIAL DISPATCHER v3.0] Dispatched {len(d)} due package(s).")
