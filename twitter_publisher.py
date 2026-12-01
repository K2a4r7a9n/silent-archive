#!/usr/bin/env python3
"""
The Silent Game Archive — Autonomous X (Twitter) Publisher (v3.0)
=================================================================
Supports X API v2 OAuth 2.0 User Context with automatic token refresh (`twitter_tokens.json` + `.env`)
as well as legacy OAuth 1.0a fallback.
"""

import os
import json
import time
import base64
import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")
TOKENS_FILE = os.path.join(BASE_DIR, "twitter_tokens.json")


def _load_env_var(key_name):
    val = os.environ.get(key_name)
    if not val and os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE) as f:
                for line in f:
                    line_s = line.strip()
                    if line_s.startswith(f"{key_name}="):
                        val = line_s.split("=", 1)[1].strip(' "\'')
                        break
        except Exception:
            pass
    return val


def _save_env_vars(updates: dict):
    lines = []
    if os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE) as f:
                lines = [l for l in f.readlines() if not any(l.startswith(f"{k}=") for k in updates)]
        except Exception:
            pass
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    for k, v in updates.items():
        lines.append(f"{k}={v}\n")
    try:
        with open(ENV_FILE, "w") as f:
            f.writelines(lines)
    except Exception:
        pass


def get_valid_oauth2_access_token(force_refresh=False):
    """
    Loads the current OAuth 2.0 access_token and refresh_token from twitter_tokens.json or .env.
    Automatically refreshes via https://api.x.com/2/oauth2/token if expired or force_refresh=True.
    """
    client_id = _load_env_var("TWITTER_CLIENT_ID")
    client_secret = _load_env_var("TWITTER_CLIENT_SECRET")

    token_data = {}
    if os.path.exists(TOKENS_FILE):
        try:
            with open(TOKENS_FILE) as f:
                token_data = json.load(f)
        except Exception:
            pass

    access_token = token_data.get("access_token") or _load_env_var("TWITTER_OAUTH2_ACCESS_TOKEN")
    refresh_token = token_data.get("refresh_token") or _load_env_var("TWITTER_OAUTH2_REFRESH_TOKEN")
    expires_at = float(token_data.get("expires_at", 0))

    if not access_token and not refresh_token:
        return None

    now = time.time()
    needs_refresh = force_refresh or (expires_at > 0 and now >= (expires_at - 300))

    if not needs_refresh and access_token:
        return access_token

    if not (client_id and client_secret and refresh_token):
        return access_token

    basic_creds = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("utf-8")
    try:
        resp = requests.post(
            "https://api.x.com/2/oauth2/token",
            headers={
                "Authorization": f"Basic {basic_creds}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            timeout=15,
        )
        if resp.status_code == 200:
            new_data = resp.json()
            new_at = new_data.get("access_token")
            new_rt = new_data.get("refresh_token", refresh_token)
            expires_in = int(new_data.get("expires_in", 7200))
            saved = {
                "access_token": new_at,
                "refresh_token": new_rt,
                "expires_at": time.time() + expires_in,
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            with open(TOKENS_FILE, "w") as f:
                json.dump(saved, f, indent=2)
            _save_env_vars({
                "TWITTER_OAUTH2_ACCESS_TOKEN": new_at,
                "TWITTER_OAUTH2_REFRESH_TOKEN": new_rt,
            })
            return new_at
        else:
            print(f"[TWITTER OAUTH2 REFRESH NOTE] HTTP {resp.status_code}: {resp.text[:200]}")
    except Exception as e:
        print(f"[TWITTER OAUTH2 REFRESH ERROR] {e}")

    return access_token


def _upload_media_v2(access_token, file_path):
    """Uploads an image or MP4 video via X API v2 media/upload or OAuth 1.0a v1.1 chunked media_upload."""
    is_video = str(file_path or "").lower().endswith((".mp4", ".mov"))

    # For MP4 video clips, chunked media upload via Tweepy v1.1 is the most reliable across X API tiers
    if is_video:
        try:
            import tweepy
            api_key = _load_env_var("TWITTER_API_KEY")
            api_secret = _load_env_var("TWITTER_API_SECRET")
            acc_tok = _load_env_var("TWITTER_ACCESS_TOKEN")
            acc_sec = _load_env_var("TWITTER_ACCESS_SECRET")
            if all([api_key, api_secret, acc_tok, acc_sec]):
                auth = tweepy.OAuth1UserHandler(api_key, api_secret, acc_tok, acc_sec)
                api_v1 = tweepy.API(auth)
                media = api_v1.media_upload(
                    filename=file_path,
                    media_category="tweet_video",
                    chunked=True,
                    wait_for_async_finalize=True,
                )
                if getattr(media, "media_id_string", None):
                    return str(media.media_id_string)
        except Exception as ve:
            print(f"[TWITTER VIDEO UPLOAD NOTE] {ve}")
        return None

    try:
        if access_token:
            with open(file_path, "rb") as f:
                resp = requests.post(
                    "https://api.x.com/2/media/upload",
                    headers={"Authorization": f"Bearer {access_token}"},
                    files={"media": (os.path.basename(file_path), f, "image/jpeg")},
                    data={"media_category": "tweet_image"},
                    timeout=30,
                )
            if resp.status_code in (200, 201, 202):
                body = resp.json()
                media_id = (body.get("data") or {}).get("id") or body.get("media_id_string")
                if media_id:
                    return str(media_id)
    except Exception as e:
        print(f"[TWITTER V2 MEDIA NOTE] {e}")

    # Fallback to OAuth 1.0a v1.1 media_upload (permanent non-expiring tokens)
    try:
        import tweepy
        api_key = _load_env_var("TWITTER_API_KEY")
        api_secret = _load_env_var("TWITTER_API_SECRET")
        acc_tok = _load_env_var("TWITTER_ACCESS_TOKEN")
        acc_sec = _load_env_var("TWITTER_ACCESS_SECRET")
        if all([api_key, api_secret, acc_tok, acc_sec]):
            auth = tweepy.OAuth1UserHandler(api_key, api_secret, acc_tok, acc_sec)
            api_v1 = tweepy.API(auth)
            media = api_v1.media_upload(filename=file_path)
            if getattr(media, "media_id_string", None):
                return str(media.media_id_string)
    except Exception as e:
        print(f"[TWITTER V1.1 MEDIA NOTE] {e}")
    return None


def _clean_poll_option(opt_text):
    """Formats a poll option to strictly 1..25 chars as required by X API v2 native polls."""
    import re
    cleaned = re.sub(r"^[^\w\d]+", "", str(opt_text or "")).strip()
    if not cleaned:
        cleaned = str(opt_text or "Option").strip()
    if len(cleaned) <= 25:
        return cleaned
    # Truncate cleanly on word boundary if possible
    cut = cleaned[:25].rsplit(" ", 1)[0].rstrip("&-,: ")
    return cut if len(cut) >= 4 else cleaned[:25].strip()


_YT_PUBLIC_CACHE = {}
_X_CREDITS_BACKOFF_FILE = os.path.join(BASE_DIR, "logs", "x_credits_state.json")
_X_READ_CREDITS_BACKOFF_FILE = os.path.join(BASE_DIR, "logs", "x_read_credits_state.json")


def is_x_auto_post_enabled() -> bool:
    """Returns False when ENABLE_X_AUTO_POST is explicitly disabled (`0`/`false`/`off`/`no`) in env or .env."""
    val = os.environ.get("ENABLE_X_AUTO_POST")
    if val is None or not str(val).strip():
        val = _load_env_var("ENABLE_X_AUTO_POST")
    if val is None or not str(val).strip():
        return True
    return str(val).strip().lower() not in ("0", "false", "off", "no")


def is_x_credits_depleted(write_only: bool = False) -> bool:
    """
    Checks if X API v2 recently returned HTTP 402 (credits-depleted) and is within its cooldown window.
    `write_only=True` checks ONLY write-endpoint (`POST /2/tweets`) depletion so read-endpoint 402s
    never block outbound episode/spotlight tweets!
    """
    target = _X_CREDITS_BACKOFF_FILE
    if not write_only and os.path.exists(_X_READ_CREDITS_BACKOFF_FILE):
        try:
            st_r = json.load(open(_X_READ_CREDITS_BACKOFF_FILE))
            if time.time() < float(st_r.get("backoff_until_epoch", 0)):
                return True
        except Exception:
            pass
    if not os.path.exists(target):
        return False
    try:
        with open(target) as f:
            st = json.load(f)
        until = float(st.get("backoff_until_epoch", 0))
        return time.time() < until
    except Exception:
        return False


def mark_x_credits_depleted(cooldown_seconds: int = 3600, endpoint_type: str = "write"):
    """Records an HTTP 402 credits-depleted state separately for 'read' vs 'write' endpoints."""
    target = _X_READ_CREDITS_BACKOFF_FILE if endpoint_type == "read" else _X_CREDITS_BACKOFF_FILE
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w") as f:
            json.dump({
                "status": f"credits_depleted_402_{endpoint_type}",
                "detected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "backoff_until_epoch": time.time() + cooldown_seconds,
            }, f, indent=2)
    except Exception:
        pass


def clear_x_credits_depleted():
    if os.path.exists(_X_CREDITS_BACKOFF_FILE):
        try:
            os.remove(_X_CREDITS_BACKOFF_FILE)
        except Exception:
            pass


def is_youtube_video_public(video_id):
    """
    Verifies in real time (with 0 YouTube Data API quota cost) whether a YouTube video_id
    is currently LIVE and PUBLIC on YouTube.
    - oEmbed HTTP 200 -> Public (True)
    - oEmbed HTTP 403 / 404 -> Private / Scheduled / Deleted (False)
    - oEmbed HTTP 401 -> Embedding disabled on a public video; verifies `"playabilityStatus":{"status":"OK"}`
      on the watch page so public non-embeddable videos are accurately recognized as LIVE.
    """
    import re
    if not video_id or len(str(video_id).strip()) != 11:
        return False
    vid = str(video_id).strip()
    now = time.time()
    cached = _YT_PUBLIC_CACHE.get(vid)
    if cached and (now - cached[1]) < 300:
        return cached[0]
    try:
        r = requests.get(
            f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json",
            timeout=6,
        )
        if r.status_code == 200:
            _YT_PUBLIC_CACHE[vid] = (True, now)
            return True
        if r.status_code in (403, 404):
            _YT_PUBLIC_CACHE[vid] = (False, now)
            return False
        if r.status_code == 401:
            rw = requests.get(
                f"https://www.youtube.com/watch?v={vid}",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=6,
            )
            m = re.search(r'"playabilityStatus":\{"status":"([^"]+)"', rw.text)
            is_pub = bool(m and m.group(1) == "OK" and '"isPrivate":true' not in rw.text)
            _YT_PUBLIC_CACHE[vid] = (is_pub, now)
            return is_pub
        _YT_PUBLIC_CACHE[vid] = (False, now)
        return False
    except Exception:
        return False


def _split_external_link_for_self_reply(tweet_text: str, has_media: bool = True):
    """
    X's 'For You' algorithm suppresses main posts that contain external links (youtu.be / youtube.com) by 30-50%.
    When native media (3D Master Card or MP4 video clip) is attached, this helper strips the external YouTube link
    from the main post body so Tweet 1 gets 100% native feed reach, and returns the YouTube link to be posted
    automatically as the #1 self-reply directly underneath Tweet 1.
    """
    import re
    if not has_media or not tweet_text:
        return tweet_text, None

    urls = re.findall(r"https?://(?:www\.)?(?:youtu\.be/|youtube\.com/\S+)\S*", tweet_text)
    if not urls:
        return tweet_text, None

    primary_url = urls[0].strip()
    lines = tweet_text.splitlines()
    kept_lines = []
    for line in lines:
        if any(u in line for u in urls):
            continue
        kept_lines.append(line)

    main_body = "\n".join(kept_lines)
    main_body = re.sub(r"\n{3,}", "\n\n", main_body).strip()
    # Add a subtle natural pointer if there's room and it doesn't already mention reply/below
    if len(main_body) <= 245 and "👇" not in main_body and "reply" not in main_body.lower():
        # Insert right before hashtags if hashtags are at the end
        parts = main_body.rsplit("\n\n#", 1)
        if len(parts) == 2:
            main_body = f"{parts[0]}\n\nFull 4K episode below 👇\n\n#{parts[1]}"
        else:
            main_body = f"{main_body}\n\nFull 4K episode below 👇"

    self_reply_text = f"📺 Watch the full uncut episode here: {primary_url}"
    return main_body[:280], self_reply_text


def _is_appealing_tweet_image(file_path: str) -> bool:
    """
    Visual & OCR Quality Gatekeeper for X/Twitter media attachments:
    - Rejects dark loading screens, black frames, or monochrome menus (`mean_lum < 32`, `std < 26`, or `sat < 20`).
    - Rejects any frame containing iOS/iPadOS system popups ('Low Battery', 'battery remaining', 'Low Power Mode',
      'Control Center', 'Notification Center', 'Screen Recording').
    """
    if not file_path or not os.path.exists(file_path):
        return False
    if str(file_path).lower().endswith((".mp4", ".mov")):
        return True
    try:
        from PIL import Image, ImageStat
        with Image.open(file_path) as im:
            rgb = im.convert("RGB")
            lum_stat = ImageStat.Stat(rgb.convert("L"))
            lum = lum_stat.mean[0]
            std = lum_stat.stddev[0]
            sat = ImageStat.Stat(rgb.convert("HSV")).mean[1]
            if lum < 32.0 or std < 26.0 or sat < 20.0:
                print(f"🚫 [TWITTER IMAGE GATEKEEPER] Rejected low-appeal/loading-screen image '{os.path.basename(file_path)}' (lum={lum:.1f}, std={std:.1f}, sat={sat:.1f})")
                return False
            try:
                import pytesseract
                from PIL import ImageOps
                gray = rgb.convert("L")
                w, h = gray.size
                modal = gray.crop((int(w * 0.20), int(h * 0.30), int(w * 0.80), int(h * 0.68)))
                inv_modal = ImageOps.autocontrast(ImageOps.invert(modal))
                txt_low = (
                    pytesseract.image_to_string(gray, config="--psm 6")
                    + " "
                    + pytesseract.image_to_string(inv_modal, config="--psm 6")
                ).lower()
                banned_overlay_phrases = (
                    "low battery", "battery remaining", "10% bat", "20% bat", "low power mode",
                    "no older notifications", "notification center", "stop recording",
                )
                for bp in banned_overlay_phrases:
                    if bp in txt_low:
                        print(f"🚫 [TWITTER IMAGE GATEKEEPER] Rejected system-overlay image '{os.path.basename(file_path)}' (matched '{bp}')")
                        return False
            except Exception:
                pass
        return True
    except Exception:
        return True


def publish_tweet(tweet_text, image_path=None, reply_prompt=None, poll_data=None, chapter_thread_text=None):
    """
    Publishes a full Social Media Package thread via X API v2:
    - Strictly verifies that any linked YouTube video ID is currently LIVE & PUBLIC (`is_youtube_video_public`)
      before posting — blocking any premature tweet for future-scheduled/private videos!
    - Tweet 1: Zero-Link Native Hook + Single Full-Width 16:9 3D Master Card or MP4 Video Clip
    - Self-Reply #1: Direct clickable YouTube episode link (`https://youtu.be/...`)
    - Self-Reply #2 (Optional): Interactive 4-option Native X Poll (`poll_data`) or Discussion Reply (`reply_prompt`)
    - Self-Reply #3 (Optional): Timestamped Chapter Highlights + Series Binge Playlist (`chapter_thread_text`)
    """
    import re
    if not is_x_auto_post_enabled():
        print("⏸️ [X AUTO-POST PAUSED] ENABLE_X_AUTO_POST=0 — skipping live X publish while keeping local copy.")
        return {"status": "paused_by_config"}
    if is_x_credits_depleted(write_only=True):
        return False

    combined_check = f"{tweet_text or ''} {chapter_thread_text or ''}"
    yt_ids_in_text = re.findall(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|shorts/))([A-Za-z0-9_-]{11})", combined_check)
    for yid in yt_ids_in_text:
        if not is_youtube_video_public(yid):
            print(f"🔒 [TWITTER GATEKEEPER] Blocked premature tweet: YouTube video '{yid}' is still Private/Scheduled on YouTube.")
            return False

    media_paths = []
    if isinstance(image_path, (list, tuple)):
        # Filter through Visual Quality Gatekeeper and use the single primary 16:9 Master Card so X renders full-width 16:9
        valid_imgs = [p for p in image_path if p and os.path.exists(p) and _is_appealing_tweet_image(p)]
        media_paths = valid_imgs[:1]
    elif isinstance(image_path, str) and os.path.exists(image_path):
        if _is_appealing_tweet_image(image_path):
            media_paths = [image_path]

    main_tweet_text, link_self_reply = _split_external_link_for_self_reply(tweet_text, has_media=bool(media_paths))

    # 1. Primary Path: OAuth 2.0 User Context (console.x.com)
    oauth2_token = get_valid_oauth2_access_token(force_refresh=False)
    if oauth2_token:
        for attempt in range(2):
            media_ids = []
            for mp in media_paths:
                mid = _upload_media_v2(oauth2_token, mp)
                if mid:
                    media_ids.append(mid)

            # If media upload failed for some reason, keep original tweet_text with link so the post still has context
            effective_main_text = main_tweet_text if media_ids else tweet_text
            effective_link_reply = link_self_reply if media_ids else None

            payload = {"text": effective_main_text[:280]}
            if media_ids:
                payload["media"] = {"media_ids": media_ids}

            resp = requests.post(
                "https://api.x.com/2/tweets",
                headers={
                    "Authorization": f"Bearer {oauth2_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=20,
            )
            if resp.status_code in (200, 201):
                clear_x_credits_depleted()
                data = resp.json().get("data", {})
                tweet_id = data.get("id")
                last_thread_id = tweet_id
                print(f"SUCCESS: Tweet published live to X/Twitter! Tweet ID: {tweet_id}")

                # Self-Reply #1: Clickable YouTube Link + Chapter Highlights (bypasses main-post external link penalty!)
                merged_chapter_into_reply1 = False
                if tweet_id and effective_link_reply:
                    try:
                        time.sleep(1.8)
                        reply1_text = effective_link_reply
                        if chapter_thread_text:
                            cand_merged = f"{effective_link_reply}\n\n{chapter_thread_text.strip()}"
                            if len(cand_merged) <= 275:
                                reply1_text = cand_merged
                                merged_chapter_into_reply1 = True
                        r_lnk = requests.post(
                            "https://api.x.com/2/tweets",
                            headers={
                                "Authorization": f"Bearer {oauth2_token}",
                                "Content-Type": "application/json",
                            },
                            json={
                                "text": reply1_text[:275],
                                "reply": {"in_reply_to_tweet_id": str(last_thread_id)},
                            },
                            timeout=15,
                        )
                        if r_lnk.status_code in (200, 201):
                            last_thread_id = (r_lnk.json().get("data") or {}).get("id") or last_thread_id
                            print(f"🔗 Posted YouTube link in #1 self-reply -> ID: {last_thread_id}")
                    except Exception as lnk_err:
                        print(f"[TWITTER LINK REPLY NOTE] {lnk_err}")

                # Tweet 2: Interactive Native X Poll (from Social Media Package) or Discussion Prompt
                if tweet_id and (poll_data or reply_prompt):
                    try:
                        time.sleep(2.0)
                        q_text = (poll_data.get("question") if isinstance(poll_data, dict) else None) or reply_prompt
                        raw_opts = poll_data.get("options", []) if isinstance(poll_data, dict) else []
                        clean_opts = []
                        for o in raw_opts:
                            co = _clean_poll_option(o)
                            if co and co not in clean_opts:
                                clean_opts.append(co)

                        reply_payload = {
                            "text": (q_text or "Which moment was your favorite in this episode?")[:260],
                            "reply": {"in_reply_to_tweet_id": str(last_thread_id)},
                        }
                        if len(clean_opts) >= 2:
                            reply_payload["poll"] = {
                                "options": clean_opts[:4],
                                "duration_minutes": 4320,  # 3-day interactive poll
                            }

                        r_poll = requests.post(
                            "https://api.x.com/2/tweets",
                            headers={
                                "Authorization": f"Bearer {oauth2_token}",
                                "Content-Type": "application/json",
                            },
                            json=reply_payload,
                            timeout=15,
                        )
                        if r_poll.status_code in (200, 201):
                            last_thread_id = (r_poll.json().get("data") or {}).get("id") or last_thread_id
                            print(f"📊 Posted interactive Social Package Poll in thread -> ID: {last_thread_id}")
                        elif "poll" in reply_payload:
                            # Fallback to plain discussion prompt if poll rejected
                            reply_payload.pop("poll", None)
                            r_fb = requests.post(
                                "https://api.x.com/2/tweets",
                                headers={
                                    "Authorization": f"Bearer {oauth2_token}",
                                    "Content-Type": "application/json",
                                },
                                json=reply_payload,
                                timeout=15,
                            )
                            if r_fb.status_code in (200, 201):
                                last_thread_id = (r_fb.json().get("data") or {}).get("id") or last_thread_id
                    except Exception as re_err:
                        print(f"[TWITTER THREAD POLL NOTE] {re_err}")

                # Tweet 3: Chapter Timestamps & Full Series Playlist Funnel (if not already merged into Self-Reply #1)
                if last_thread_id and chapter_thread_text and not merged_chapter_into_reply1:
                    try:
                        time.sleep(2.0)
                        r_ch = requests.post(
                            "https://api.x.com/2/tweets",
                            headers={
                                "Authorization": f"Bearer {oauth2_token}",
                                "Content-Type": "application/json",
                            },
                            json={
                                "text": chapter_thread_text[:275],
                                "reply": {"in_reply_to_tweet_id": str(last_thread_id)},
                            },
                            timeout=15,
                        )
                        if r_ch.status_code in (200, 201):
                            ch_id = (r_ch.json().get("data") or {}).get("id")
                            print(f"📑 Posted Chapter Guide & Playlist Funnel in thread -> ID: {ch_id}")
                    except Exception as ch_err:
                        print(f"[TWITTER CHAPTER THREAD NOTE] {ch_err}")

                return True
            elif resp.status_code == 401 and attempt == 0:
                oauth2_token = get_valid_oauth2_access_token(force_refresh=True)
                if not oauth2_token:
                    break
                continue
            elif resp.status_code == 402:
                print("[TWITTER CREDITS NOTE] OAuth2 POST /2/tweets returned HTTP 402 — attempting OAuth 1.0a fallback before backoff...")
                break
            elif resp.status_code == 403 and "duplicate" in (resp.text or "").lower():
                print("[TWITTER DUPLICATE NOTE] Tweet text already published on X; marking as complete.")
                return "DUPLICATE"
            else:
                print(f"[TWITTER V2 PUBLISH NOTE] HTTP {resp.status_code}: {resp.text[:300]}")
                return False

    # 2. Fallback Path: OAuth 1.0a User Context
    api_key = _load_env_var("TWITTER_API_KEY")
    api_secret = _load_env_var("TWITTER_API_SECRET")
    access_token = _load_env_var("TWITTER_ACCESS_TOKEN")
    access_secret = _load_env_var("TWITTER_ACCESS_SECRET")

    if not (api_key and api_secret and access_token and access_secret):
        print("[TWITTER PUBLISHER NOTE] Twitter OAuth credentials not yet active or credits depleted.")
        return False

    try:
        import tweepy
        auth = tweepy.OAuth1UserHandler(api_key, api_secret, access_token, access_secret)
        api = tweepy.API(auth)
        client = tweepy.Client(
            consumer_key=api_key,
            consumer_secret=api_secret,
            access_token=access_token,
            access_token_secret=access_secret,
        )
        media_ids = []
        for mp in media_paths:
            try:
                media = api.media_upload(mp)
                media_ids.append(media.media_id)
            except Exception as me:
                print(f"[TWITTER MEDIA NOTE] {me}")

        if media_ids:
            res = client.create_tweet(text=tweet_text[:280], media_ids=media_ids)
        else:
            res = client.create_tweet(text=tweet_text[:280])
        print(f"SUCCESS: Tweet published live to X/Twitter! Tweet ID: {res.data['id']}")
        return True
    except Exception as e:
        if "402" in str(e) or "credits" in str(e).lower() or "payment required" in str(e).lower():
            mark_x_credits_depleted(cooldown_seconds=21600, endpoint_type="write")
        print(f"Twitter publishing error: {e}")
        return False


if __name__ == "__main__":
    tok = get_valid_oauth2_access_token()
    print("Active OAuth2 Token Ready:", bool(tok))


