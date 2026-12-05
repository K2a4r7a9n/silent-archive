#!/usr/bin/env python3
"""
Silent Game Archive — Live YouTube Studio Copyright Auditor
===========================================================
Connects read-only to the workspace Chrome CDP session (`127.0.0.1:9224`)
and inspects each uploaded video's live `/copyright` panel in YouTube Studio,
capturing active Content ID claims (title, artist, timestamps, claimants, impact)
that the YouTube Data API `licensedContent` field does not expose.
"""

import glob
import json
import logging
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from typing import Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
SHORTS_SCHED_PATH = os.path.join(BASE_DIR, "shorts_schedule.json")
END_SCREEN_BLUEPRINTS_PATH = os.path.join(BASE_DIR, "endscreen_blueprints.json")
COMMENTED_VIDEOS_PATH = os.path.join(BASE_DIR, "commented_videos.json")
PLAYLISTS_PATH = os.path.join(BASE_DIR, "channel_playlists.json")
PLAYLISTS_STUDIO_STATE_PATH = os.path.join(BASE_DIR, "channel_playlists_studio_state.json")
CDP_URL = "http://127.0.0.1:9224"
PROFILE_DIR = os.path.expanduser("~/.tiktok_chrome_profile")

logger = logging.getLogger("YoutubeStudioAuditor")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def _atomic_write_json(path: str, data: dict) -> None:
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def _send_macos_alert(title: str, msg: str) -> None:
    try:
        t_esc = str(title).replace('"', '\\"').replace("'", "")
        m_esc = str(msg).replace('"', '\\"').replace("'", "")
        subprocess.run(
            ["osascript", "-e", f'display notification "{m_esc}" with title "{t_esc}" sound name "Basso"'],
            check=False,
            timeout=5,
        )
    except Exception:
        pass


def _is_cdp_chrome_running() -> bool:
    """Non-launching probe to check if workspace Chrome CDP session (127.0.0.1:9224) is active."""
    try:
        # Bypass HTTP_PROXY/HTTPS_PROXY so localhost CDP traffic never hits an external proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        opener.open(f"{CDP_URL}/json", timeout=1.5)
        return True
    except Exception:
        return False


def _ensure_cdp_chrome() -> bool:
    if _is_cdp_chrome_running():
        return True
    try:
        os.makedirs(PROFILE_DIR, exist_ok=True)
        subprocess.run(
            [
                "open", "-g", "-na", "Google Chrome", "--args",
                f"--user-data-dir={os.path.abspath(PROFILE_DIR)}",
                "--remote-debugging-port=9224",
                "--no-first-run",
                "--no-default-browser-check",
                "about:blank",
            ],
            check=False,
            timeout=10,
        )
        for _ in range(12):
            time.sleep(1.0)
            if _is_cdp_chrome_running():
                return True
    except Exception:
        pass
    return False


def _parse_claim_dialog_text(dlg_txt: str) -> dict:
    """Extracts structured fields from YouTube Studio's Claim details modal text."""
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in (dlg_txt or "").splitlines()]
    lines = [ln for ln in lines if ln]

    title = ""
    artist = ""
    timestamps = ""
    claimants = ""
    impact = ""

    for i, ln in enumerate(lines):
        low = ln.lower()
        if ln.startswith("Claim:") and not title:
            title = ln.split(":", 1)[1].strip()
        elif re.match(r"^\d{2}:\d{2}\s*/\s*\d{2}:\d{2}", ln):
            if i + 1 < len(lines) and not title:
                title = lines[i + 1]
            if i + 2 < len(lines) and lines[i + 2].lower() != "found in" and not artist:
                artist = lines[i + 2]
        elif low == "found in" and i + 1 < len(lines) and not timestamps:
            timestamps = lines[i + 1]
        elif low == "claimants" and not claimants:
            c_parts = []
            for j in range(i + 1, min(len(lines), i + 4)):
                if lines[j].lower() in ("impact on video", "what you can do", "type"):
                    break
                c_parts.append(lines[j])
            claimants = " ".join(c_parts).strip()
        elif low == "impact on video" and i + 1 < len(lines) and not impact:
            imp_parts = []
            for j in range(i + 1, min(len(lines), i + 3)):
                if lines[j].lower() in ("what you can do", "learn more"):
                    break
                imp_parts.append(lines[j])
            impact = " — ".join(imp_parts).strip()

    if not artist and title:
        for i, ln in enumerate(lines):
            if ln == title and i + 1 < len(lines) and lines[i + 1].lower() != "found in":
                artist = lines[i + 1]
                break

    return {
        "title": title,
        "artist": artist,
        "timestamps": timestamps,
        "claimants": claimants,
        "impact": impact,
    }


def audit_video_copyright_studio(video_id: str, expected_title_hint: str = "", page=None) -> dict:
    """
    Read-only inspection of https://studio.youtube.com/video/<video_id>/copyright.
    Never modifies video settings, claims, or visibility.
    """
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not video_id:
        return {"video_id": "", "checked_at": checked_at, "status": "error", "clean": False, "claims": [], "error": "empty_video_id"}

    own_page = None
    own_browser = None
    pw_ctx = None
    try:
        if page is None:
            if not _ensure_cdp_chrome():
                return {"video_id": video_id, "checked_at": checked_at, "status": "error", "clean": False, "claims": [], "error": "chrome_cdp_9224_unavailable"}
            from playwright.sync_api import sync_playwright
            pw_ctx = sync_playwright().start()
            own_browser = pw_ctx.chromium.connect_over_cdp(CDP_URL)
            ctx = own_browser.contexts[0] if own_browser.contexts else own_browser.new_context()
            own_page = ctx.new_page()
            own_page.set_viewport_size({"width": 1440, "height": 1000})
            pg = own_page
        else:
            pg = page

        # Reset SPA state cleanly so YouTube Studio never renders the previous video's cached DOM
        pg.goto("about:blank", wait_until="domcontentloaded", timeout=15000)
        pg.goto(f"https://studio.youtube.com/video/{video_id}/copyright", wait_until="domcontentloaded", timeout=35000)

        hint_norm = re.sub(r"\s+", " ", (expected_title_hint or "").strip().lower())
        loaded_txt = ""
        for _ in range(20):
            time.sleep(0.8)
            cur_url = (pg.url or "").lower()
            if "accounts.google.com" in cur_url:
                return {"video_id": video_id, "checked_at": checked_at, "status": "error", "clean": False, "claims": [], "error": "not_signed_in"}
            txt = pg.evaluate("() => (document.body ? document.body.innerText : '')") or ""
            txt_norm = re.sub(r"\s+", " ", txt.lower())
            if hint_norm and hint_norm not in txt_norm:
                continue
            if (
                "no claims were found" in txt_norm
                or "copyright-protected content was found" in txt_norm
                or "checks still running" in txt_norm
                or "still checking" in txt_norm
            ):
                loaded_txt = txt
                break

        if not loaded_txt:
            loaded_txt = pg.evaluate("() => (document.body ? document.body.innerText : '')") or ""

        low_txt = re.sub(r"\s+", " ", loaded_txt.lower())
        if "no claims were found" in low_txt:
            return {"video_id": video_id, "checked_at": checked_at, "status": "clean", "clean": True, "claims": []}

        if "copyright-protected content was found" in low_txt:
            claims: List[dict] = []
            seen_keys = set()
            btns = pg.locator("button:has-text('View details'), ytcp-button:has-text('View details')")
            btn_cnt = btns.count()
            for idx in range(min(btn_cnt, 10)):
                try:
                    btns.nth(idx).click(timeout=5000)
                    time.sleep(2.0)
                    dlg_txt = pg.evaluate(
                        """() => {
                            const dlgs = Array.from(document.querySelectorAll('tp-yt-paper-dialog, ytcp-dialog, ytcr-claim-details-dialog'));
                            return dlgs
                                .filter(d => d.offsetParent !== null || getComputedStyle(d).display !== 'none')
                                .map(d => d.innerText)
                                .join('\\n');
                        }"""
                    ) or ""
                    parsed = _parse_claim_dialog_text(dlg_txt)
                    key = (parsed.get("title"), parsed.get("artist"), parsed.get("timestamps"))
                    if any(key) and key not in seen_keys:
                        seen_keys.add(key)
                        claims.append(parsed)
                    pg.keyboard.press("Escape")
                    time.sleep(0.7)
                except Exception:
                    try:
                        pg.keyboard.press("Escape")
                    except Exception:
                        pass

            if not claims:
                claims.append({"title": "Unparsed Content ID Claim", "artist": "", "timestamps": "", "claimants": "", "impact": "Copyright-protected content found"})

            return {"video_id": video_id, "checked_at": checked_at, "status": "claimed", "clean": False, "claims": claims}

        if "checking" in low_txt or "checks still running" in low_txt:
            return {"video_id": video_id, "checked_at": checked_at, "status": "checking", "clean": False, "claims": []}

        return {"video_id": video_id, "checked_at": checked_at, "status": "error", "clean": False, "claims": [], "error": "unrecognized_studio_dom"}
    except Exception as e:
        return {"video_id": video_id, "checked_at": checked_at, "status": "error", "clean": False, "claims": [], "error": str(e)[:200]}
    finally:
        if own_page is not None:
            try:
                own_page.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass


def _parse_iso_epoch(iso_str: str) -> float:
    if not iso_str:
        return 0.0
    try:
        return datetime.fromisoformat(str(iso_str).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def audit_uploaded_gta_packages(only_unverified: bool = False, max_videos: int = 20, launch_if_closed: bool = False) -> dict:
    """
    Audits uploaded GTA VI episodes and GTA VI Shorts in live YouTube Studio `/copyright`,
    writing `studio_copyright_audit` back atomically to package JSONs and `shorts_schedule.json`.
    Never launches Chrome unexpectedly when `launch_if_closed=False`.
    """
    cdp_ok = _ensure_cdp_chrome() if launch_if_closed else _is_cdp_chrome_running()
    if not cdp_ok:
        return {"status": "skipped_cdp_offline" if not launch_if_closed else "error", "error": "chrome_cdp_9224_unavailable", "audited": 0, "clean": 0, "claimed": [], "results": []}

    now_ep = time.time()
    candidates = []

    pkg_paths = []
    for p in glob.glob(os.path.join(QUEUE_DIR, "package_Grand_Theft_Auto_VI_Part_*.json")):
        m = re.search(r"_Part_(\d+)\.json$", p)
        part_num = int(m.group(1)) if m else 999
        pkg_paths.append((part_num, p))
    pkg_paths.sort(key=lambda x: x[0])

    for part_num, qp in pkg_paths:
        try:
            with open(qp) as f:
                pkg = json.load(f)
        except Exception:
            continue
        vid = pkg.get("youtube_video_id")
        if not vid:
            continue
        prev = pkg.get("studio_copyright_audit") or {}
        if only_unverified:
            if prev.get("video_id") == vid and prev.get("status") == "clean":
                continue
            # Give YouTube Content ID at least 15 minutes post-upload before automated polling
            if now_ep - os.path.getmtime(qp) < 900:
                continue
        candidates.append(("episode", part_num, qp, vid, f"Part {part_num}", pkg))

    shorts_data = None
    if os.path.exists(SHORTS_SCHED_PATH):
        try:
            with open(SHORTS_SCHED_PATH) as f:
                shorts_data = json.load(f)
            for idx, s in enumerate(shorts_data.get("scheduled_shorts", [])):
                if "grand theft auto" not in str(s.get("game", "")).lower():
                    continue
                vid = s.get("video_id")
                if not vid:
                    continue
                prev = s.get("studio_copyright_audit") or {}
                if only_unverified:
                    if prev.get("video_id") == vid and prev.get("status") == "clean":
                        continue
                    up_ep = _parse_iso_epoch(s.get("uploaded_at") or prev.get("checked_at") or "")
                    if up_ep > 0 and (now_ep - up_ep) < 900:
                        continue
                hint = re.sub(r"\s*\(.*?\)", "", str(s.get("title") or "")).split("|")[0].strip()[:24]
                candidates.append(("short", s.get("part"), idx, vid, hint, s))
        except Exception:
            shorts_data = None

    candidates = candidates[:max(1, int(max_videos))]
    results = []
    claimed_v3 = []
    clean_cnt = 0
    shorts_dirty = False

    if not candidates:
        return {"status": "ok", "audited": 0, "clean": 0, "claimed": [], "results": []}

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(CDP_URL)
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        page = ctx.new_page()
        page.set_viewport_size({"width": 1440, "height": 1000})
        try:
            for kind, part_num, ref, vid, hint, obj in candidates:
                res = audit_video_copyright_studio(vid, expected_title_hint=hint, page=page)
                label = f"Part {part_num}" if kind == "episode" else f"Short P{part_num}"
                is_v3 = (
                    (obj.get("copyright_music_shield") or {}).get("shield_version") == "v3"
                    if kind == "episode"
                    else True
                )
                entry = {"label": label, "kind": kind, "part": part_num, "is_v3": is_v3, **res}
                results.append(entry)

                if res.get("status") == "clean":
                    clean_cnt += 1
                elif res.get("status") == "claimed" and is_v3:
                    claimed_v3.append(entry)
                    claim_desc = "; ".join(
                        f"{c.get('title')} ({c.get('artist')}) @ {c.get('timestamps')}" for c in (res.get("claims") or [])
                    )
                    logger.warning(f"⚠️ [STUDIO COPYRIGHT AUDIT] Active claim on v3 {label} [{vid}]: {claim_desc}")
                    _send_macos_alert("YouTube Studio Copyright Claim", f"GTA VI {label} ({vid}): {claim_desc[:120]}")

                if kind == "episode":
                    obj["studio_copyright_audit"] = res
                    _atomic_write_json(ref, obj)
                else:
                    obj["studio_copyright_audit"] = res
                    shorts_dirty = True
        finally:
            try:
                page.close()
            except Exception:
                pass

    if shorts_dirty and shorts_data is not None:
        _atomic_write_json(SHORTS_SCHED_PATH, shorts_data)

    return {
        "status": "claimed" if claimed_v3 else "ok",
        "audited": len(results),
        "clean": clean_cnt,
        "claimed": claimed_v3,
        "results": results,
    }


def _load_future_scheduled_video_ids() -> dict:
    """Returns `{video_id: scheduled_epoch}` for uploaded videos still scheduled > 5 minutes in the future."""
    future_vids = {}
    now_ep = time.time()
    if os.path.isdir(QUEUE_DIR):
        for qp in glob.glob(os.path.join(QUEUE_DIR, "package_*.json")):
            try:
                with open(qp, "r") as pf:
                    pkg = json.load(pf)
                if not isinstance(pkg, dict):
                    continue
                vid = pkg.get("youtube_video_id") or pkg.get("video_id")
                if not vid:
                    continue
                sched_ep = _parse_iso_epoch(pkg.get("scheduled_time") or pkg.get("scheduled_iso") or "")
                if sched_ep > now_ep + 300:
                    future_vids[str(vid)] = sched_ep
            except Exception:
                continue
    if os.path.exists(SHORTS_SCHED_PATH):
        try:
            with open(SHORTS_SCHED_PATH, "r") as sf:
                sdata = json.load(sf)
            for s in (sdata.get("scheduled_shorts") or []):
                vid = s.get("video_id")
                if not vid:
                    continue
                sched_ep = _parse_iso_epoch(s.get("release_date") or s.get("scheduled_release_utc") or "")
                if sched_ep > now_ep + 300:
                    future_vids[str(vid)] = sched_ep
        except Exception:
            pass
    return future_vids


def audit_recent_scheduled_packages_copyright(
    only_unverified: bool = True,
    max_videos: int = 6,
    launch_if_closed: bool = False,
    max_age_days: int = 14,
) -> dict:
    """
    Audits uploaded packages across ALL series (prioritizing GTA VI, then future/scheduled
    pre-premiere uploads, then newest releases) via YouTube Studio `/copyright`.
    Never launches Chrome unexpectedly when `launch_if_closed=False`.
    """
    cdp_ok = _ensure_cdp_chrome() if launch_if_closed else _is_cdp_chrome_running()
    if not cdp_ok:
        return {"status": "skipped_cdp_offline" if not launch_if_closed else "error", "audited": 0, "clean": 0, "claimed": [], "results": []}

    now_ep = time.time()
    candidates = []

    if os.path.isdir(QUEUE_DIR):
        for qp in sorted(glob.glob(os.path.join(QUEUE_DIR, "package_*.json"))):
            try:
                with open(qp, "r") as pf:
                    pkg = json.load(pf)
                if not isinstance(pkg, dict):
                    continue
            except Exception:
                continue
            vid = pkg.get("youtube_video_id")
            if not vid:
                continue
            prev = pkg.get("studio_copyright_audit") or {}
            if only_unverified:
                if prev.get("video_id") == vid and prev.get("status") == "clean":
                    continue
                if now_ep - os.path.getmtime(qp) < 900:
                    continue
            game_t = str(pkg.get("game_title") or "")
            is_gta = 0 if "grand theft auto" in game_t.lower() else 1
            sched_ep = _parse_iso_epoch(pkg.get("scheduled_time") or pkg.get("scheduled_iso") or "")
            pkg_age_sec = now_ep - os.path.getmtime(qp)
            if only_unverified and sched_ep <= now_ep and pkg_age_sec > (max_age_days * 86400):
                continue
            is_future = 0 if sched_ep > now_ep else 1
            hint = re.sub(r"\s*\(.*?\)", "", str(pkg.get("title") or "")).split("|")[0].strip()[:24]
            candidates.append((is_gta, is_future, -os.path.getmtime(qp), "episode", game_t, qp, vid, hint, pkg))

    shorts_data = None
    if os.path.exists(SHORTS_SCHED_PATH):
        try:
            with open(SHORTS_SCHED_PATH, "r") as sf:
                shorts_data = json.load(sf)
            for idx, s in enumerate(shorts_data.get("scheduled_shorts", [])):
                if "grand theft auto" not in str(s.get("game", "")).lower():
                    continue
                vid = s.get("video_id")
                if not vid:
                    continue
                prev = s.get("studio_copyright_audit") or {}
                if only_unverified:
                    if prev.get("video_id") == vid and prev.get("status") == "clean":
                        continue
                    up_ep = _parse_iso_epoch(s.get("uploaded_at") or prev.get("checked_at") or "")
                    if up_ep > 0 and (now_ep - up_ep) < 900:
                        continue
                hint = re.sub(r"\s*\(.*?\)", "", str(s.get("title") or "")).split("|")[0].strip()[:24]
                candidates.append((0, 0, -_parse_iso_epoch(s.get("uploaded_at") or ""), "short", str(s.get("game") or "GTA VI"), idx, vid, hint, s))
        except Exception:
            shorts_data = None

    candidates.sort(key=lambda x: (x[0], x[1], x[2]))
    candidates = candidates[:max(1, int(max_videos))]
    if not candidates:
        return {"status": "ok", "audited": 0, "clean": 0, "claimed": [], "results": []}

    results = []
    claimed = []
    clean_cnt = 0
    shorts_dirty = False

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(CDP_URL)
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        page = ctx.new_page()
        page.set_viewport_size({"width": 1440, "height": 1000})
        try:
            for _, _, _, kind, game_t, ref, vid, hint, obj in candidates:
                res = audit_video_copyright_studio(vid, expected_title_hint=hint, page=page)
                entry = {"kind": kind, "game_title": game_t, **res}
                results.append(entry)
                if res.get("clean") or res.get("status") == "clean":
                    clean_cnt += 1
                elif res.get("claims"):
                    claimed.append(entry)
                    _send_macos_alert("Pre-Premiere Copyright Claim!", f"{game_t} ({vid}): {len(res['claims'])} claim(s) found before release")
                if kind == "episode":
                    obj["studio_copyright_audit"] = res
                    _atomic_write_json(ref, obj)
                else:
                    obj["studio_copyright_audit"] = res
                    shorts_dirty = True
        finally:
            try:
                page.close()
            except Exception:
                pass

    if shorts_dirty and shorts_data is not None:
        _atomic_write_json(SHORTS_SCHED_PATH, shorts_data)

    return {
        "status": "claimed" if claimed else "ok",
        "audited": len(results),
        "clean": clean_cnt,
        "claimed": claimed,
        "results": results,
    }


def link_short_related_video_studio(
    short_id: str,
    parent_video_id: str,
    parent_title_hint: str = "",
    page=None,
    dry_run: bool = False,
    launch_if_closed: bool = False,
) -> dict:
    """
    Sets YouTube Studio's native 'Related video' pill on a Short (`short_id`)
    pointing directly to its full long-form episode (`parent_video_id`).
    Never launches Chrome unexpectedly when `launch_if_closed=False`.
    """
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not short_id or not parent_video_id:
        return {
            "short_id": short_id or "",
            "parent_video_id": parent_video_id or "",
            "checked_at": checked_at,
            "status": "error",
            "linked": False,
            "error": "missing_video_id",
        }

    own_page = None
    pw_ctx = None
    try:
        if page is None:
            cdp_ok = _ensure_cdp_chrome() if launch_if_closed else _is_cdp_chrome_running()
            if not cdp_ok:
                return {
                    "short_id": short_id,
                    "parent_video_id": parent_video_id,
                    "checked_at": checked_at,
                    "status": "skipped_cdp_offline",
                    "linked": False,
                }
            from playwright.sync_api import sync_playwright
            pw_ctx = sync_playwright().start()
            browser = pw_ctx.chromium.connect_over_cdp(CDP_URL)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            own_page = ctx.new_page()
            own_page.set_viewport_size({"width": 1440, "height": 1000})
            pg = own_page
        else:
            pg = page

        pg.goto("about:blank", wait_until="domcontentloaded", timeout=15000)
        pg.goto(f"https://studio.youtube.com/video/{short_id}/edit", wait_until="domcontentloaded", timeout=35000)

        hint_norm = re.sub(r"\s+", " ", (parent_title_hint or "").strip().lower())
        body_txt = ""
        for _ in range(18):
            time.sleep(0.8)
            cur_url = (pg.url or "").lower()
            if "accounts.google.com" in cur_url:
                return {
                    "short_id": short_id,
                    "parent_video_id": parent_video_id,
                    "checked_at": checked_at,
                    "status": "not_signed_in",
                    "linked": False,
                }
            if pg.locator("ytcp-text-dropdown-trigger#linked-video-editor-link, ytcp-text-dropdown-trigger#endscreen-editor-link").count() > 0:
                break
            body_txt = pg.evaluate("() => (document.body ? document.body.innerText : '')") or ""

        rel_trigger = pg.locator("ytcp-text-dropdown-trigger#linked-video-editor-link").first
        if rel_trigger.count() == 0:
            if pg.locator("ytcp-text-dropdown-trigger#endscreen-editor-link").count() > 0:
                return {
                    "short_id": short_id,
                    "parent_video_id": parent_video_id,
                    "checked_at": checked_at,
                    "status": "not_a_short_in_studio",
                    "linked": False,
                    "mark_skip": True,
                }
            return {
                "short_id": short_id,
                "parent_video_id": parent_video_id,
                "checked_at": checked_at,
                "status": "related_video_control_not_found",
                "linked": False,
            }

        rel_txt = ""
        try:
            rel_txt = rel_trigger.inner_text(timeout=3000) or ""
        except Exception:
            rel_txt = body_txt

        rel_norm = re.sub(r"\s+", " ", rel_txt.lower()).strip()
        if (parent_video_id.lower() in rel_norm) or (
            hint_norm and len(hint_norm) >= 10 and hint_norm[:24] in rel_norm
        ) or ("related video" in rel_norm and not rel_norm.endswith("none")):
            return {
                "short_id": short_id,
                "parent_video_id": parent_video_id,
                "checked_at": checked_at,
                "status": "already_linked",
                "linked": True,
            }

        if dry_run:
            return {
                "short_id": short_id,
                "parent_video_id": parent_video_id,
                "checked_at": checked_at,
                "status": "dry_run_ready",
                "linked": False,
            }

        # Open the Related Video picker dialog
        rel_trigger.click(timeout=5000)
        time.sleep(1.8)

        dlg_txt = (
            pg.evaluate(
                """() => Array.from(document.querySelectorAll('ytcp-dialog, tp-yt-paper-dialog'))
                    .filter(d => d.offsetParent !== null)
                    .map(d => d.innerText || '')
                    .join('\\n')"""
            )
            or ""
        ).lower()
        if "help us keep youtube safe" in dlg_txt or "lost access to advanced features" in dlg_txt:
            try:
                pg.keyboard.press("Escape")
            except Exception:
                pass
            return {
                "short_id": short_id,
                "parent_video_id": parent_video_id,
                "checked_at": checked_at,
                "status": "advanced_features_required",
                "linked": False,
            }

        search_inp = pg.locator(
            "ytcp-dialog input[type='text']:visible, tp-yt-paper-dialog input[type='text']:visible, "
            "input#query-input:visible, ytcp-dialog input:visible"
        ).first
        if search_inp.count() > 0:
            search_inp.fill(parent_video_id)
            time.sleep(2.0)
            row_sel = (
                "ytcp-dialog ytcp-entity-card, tp-yt-paper-dialog ytcp-entity-card, "
                "ytcp-dialog #row-container, ytcp-dialog [role='option'], ytcp-video-list-cell-video"
            )
            row = pg.locator(row_sel).first
            if row.count() == 0 and parent_title_hint:
                search_inp.fill(parent_title_hint[:45])
                time.sleep(2.0)
                row = pg.locator(row_sel).first
            if row.count() > 0:
                row.click(timeout=5000)
                time.sleep(1.2)
                save_btn = pg.locator("ytcp-button#save:not([disabled]), #save:not([disabled]), button:has-text('Save'):not([disabled])").first
                if save_btn.count() > 0:
                    save_btn.click(timeout=5000)
                    time.sleep(2.5)
                    return {
                        "short_id": short_id,
                        "parent_video_id": parent_video_id,
                        "checked_at": checked_at,
                        "status": "linked",
                        "linked": True,
                    }

        try:
            pg.keyboard.press("Escape")
        except Exception:
            pass
        return {
            "short_id": short_id,
            "parent_video_id": parent_video_id,
            "checked_at": checked_at,
            "status": "picker_selection_incomplete",
            "linked": False,
        }
    except Exception as e:
        return {
            "short_id": short_id,
            "parent_video_id": parent_video_id,
            "checked_at": checked_at,
            "status": "error",
            "linked": False,
            "error": str(e)[:200],
        }
    finally:
        if own_page is not None:
            try:
                own_page.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass


def _flagship_studio_priority(text: str) -> int:
    """Orders Studio backlog flagship-first: GTA VI (0) -> CoD DMZ/MW4 (1) -> Poppy Playtime (2) -> AFK Journey (3) -> other (4)."""
    low = str(text or "").lower()
    if "grand theft auto" in low or "gta vi" in low or "gta 6" in low:
        return 0
    if "dmz" in low or "call of duty" in low or "mw4" in low:
        return 1
    if "poppy playtime" in low:
        return 2
    if "afk journey" in low or "afk stage" in low:
        return 3
    return 4


def sync_unlinked_shorts_related_videos(
    max_links: int = 5,
    dry_run: bool = False,
    launch_if_closed: bool = False,
    channel_key: str = "main",
) -> dict:
    """
    Refreshes `shorts_to_longform_mapping.json` and links unlinked Shorts in YouTube Studio
    via Chrome CDP when available. Updates both `shorts_to_longform_mapping.json` and
    `shorts_schedule.json` atomically upon successful linkage.
    """
    from shorts_manager import sync_shorts_to_longform_mapping
    from channel_router import resolve_target_channel

    sync_res = sync_shorts_to_longform_mapping(BASE_DIR)
    mapping_path = os.path.join(BASE_DIR, "shorts_to_longform_mapping.json")
    if not os.path.exists(mapping_path):
        return {"status": "ok", "pending_unlinked": 0, "skipped_future_parents": 0, "linked": 0, "results": []}

    with open(mapping_path, "r") as mf:
        map_data = json.load(mf)
    mappings = map_data.get("mappings", [])
    now_epoch_cmp = time.time()
    future_sched_vids = _load_future_scheduled_video_ids()
    skipped_future_parents = 0
    all_unlinked = []
    for m in mappings:
        if m.get("related_video_linked") or not m.get("short_id") or not m.get("longform_id"):
            continue
        sh_ch = m.get("target_channel_key") or resolve_target_channel(game_title=m.get("game", ""), is_short=True).get("channel_key", "main")
        lf_ch = m.get("longform_channel_key") or resolve_target_channel(game_title=m.get("game", ""), is_short=False).get("channel_key", "main")
        if sh_ch != lf_ch or (channel_key and sh_ch != channel_key):
            continue
        if str(m.get("longform_id") or "") in future_sched_vids:
            skipped_future_parents += 1
            continue
        all_unlinked.append(m)
    unlinked = [
        m for m in all_unlinked
        if (now_epoch_cmp - _parse_iso_epoch(m.get("last_link_attempt_at") or "")) >= 86400
    ]
    if not unlinked and all_unlinked:
        unlinked = all_unlinked
    # Prioritize flagship series (GTA VI, CoD DMZ, Poppy Playtime, AFK Journey), newest first within each tier
    unlinked.sort(
        key=lambda x: (
            _flagship_studio_priority(x.get("game") or x.get("short_title") or x.get("longform_title") or ""),
            -_parse_iso_epoch(x.get("release_date") or ""),
        )
    )
    if not unlinked:
        return {"status": "ok", "pending_unlinked": 0, "skipped_future_parents": skipped_future_parents, "linked": 0, "results": []}

    if not dry_run:
        cdp_ready = _ensure_cdp_chrome() if launch_if_closed else _is_cdp_chrome_running()
        if not cdp_ready:
            return {
                "status": "skipped_cdp_offline",
                "pending_unlinked": len(unlinked),
                "skipped_future_parents": skipped_future_parents,
                "linked": 0,
                "results": [],
            }

    results = []
    linked_now = 0
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    linked_ids = {}
    skipped_non_short_ids = {}

    if dry_run and not _is_cdp_chrome_running():
        for m in unlinked[:max(1, int(max_links))]:
            results.append({
                "short_id": m["short_id"],
                "parent_video_id": m["longform_id"],
                "status": "dry_run_pending_cdp_offline",
                "linked": False,
            })
        return {
            "status": "dry_run",
            "pending_unlinked": len(unlinked),
            "linked": 0,
            "results": results,
        }

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(CDP_URL)
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        page = ctx.new_page()
        page.set_viewport_size({"width": 1440, "height": 1000})
        try:
            for m in unlinked[:max(1, int(max_links))]:
                res = link_short_related_video_studio(
                    short_id=m["short_id"],
                    parent_video_id=m["longform_id"],
                    parent_title_hint=m.get("longform_title", ""),
                    page=page,
                    dry_run=dry_run,
                    launch_if_closed=False,
                )
                results.append(res)
                if res.get("status") == "advanced_features_required":
                    break
                if res.get("status") in ("linked", "already_linked"):
                    linked_now += 1
                    linked_ids[m["short_id"]] = now_iso
                elif res.get("mark_skip"):
                    skipped_non_short_ids[m["short_id"]] = res.get("status")
        finally:
            try:
                page.close()
            except Exception:
                pass

    resolved_ids = {**{k: now_iso for k in skipped_non_short_ids}, **linked_ids}
    failed_attempt_ids = {}
    for _r_idx, _res_it in enumerate(results):
        _sid = _res_it.get("short_id")
        if _sid and _sid not in resolved_ids:
            failed_attempt_ids[_sid] = _res_it.get("status") or "retry_later"

    if resolved_ids or failed_attempt_ids:
        for m in mappings:
            sid = m.get("short_id")
            if sid in resolved_ids:
                m["related_video_linked"] = True
                m["linked_at"] = resolved_ids[sid]
                if sid in skipped_non_short_ids:
                    m["related_video_note"] = skipped_non_short_ids[sid]
            elif sid in failed_attempt_ids:
                m["last_link_attempt_at"] = now_iso
                m["last_link_attempt_status"] = failed_attempt_ids[sid]
        map_data["updated_at"] = now_iso
        map_data["unlinked_count"] = sum(1 for m in mappings if not m.get("related_video_linked"))
        _atomic_write_json(mapping_path, map_data)

        if os.path.exists(SHORTS_SCHED_PATH):
            try:
                with open(SHORTS_SCHED_PATH, "r") as sf:
                    s_data = json.load(sf)
                s_dirty = False
                for s in s_data.get("scheduled_shorts", []):
                    sid = s.get("video_id")
                    if sid in resolved_ids:
                        s["related_video_linked"] = True
                        s["linked_at"] = resolved_ids[sid]
                        s_dirty = True
                if s_dirty:
                    _atomic_write_json(SHORTS_SCHED_PATH, s_data)
            except Exception:
                pass

    out_status = "advanced_features_required" if any(r.get("status") == "advanced_features_required" for r in results) else "ok"
    return {
        "status": out_status,
        "pending_unlinked": max(0, len(unlinked) - len(resolved_ids)),
        "skipped_future_parents": skipped_future_parents,
        "linked": linked_now,
        "results": results,
    }


def _ensure_studio_channel(page, channel_key: str = "main") -> str:
    """Navigates Chrome CDP page cleanly to the target YouTube Studio channel URL if needed."""
    try:
        from channel_router import load_channels_config
        ch_cfg = (load_channels_config().get("channels") or {}).get(channel_key or "main") or {}
        cid = str(ch_cfg.get("channel_id") or "").strip()
        if cid and page is not None:
            cur_u = page.url or ""
            if f"/channel/{cid}" not in cur_u:
                page.goto(f"https://studio.youtube.com/channel/{cid}", wait_until="domcontentloaded", timeout=30000)
        return cid
    except Exception:
        return ""


def _open_studio_page(page=None, launch_if_closed: bool = False, channel_key: str = "main"):
    """Helper returning `(pg, own_page, pw_ctx)` or `(None, None, None)` if CDP Chrome is offline."""
    if page is not None:
        if channel_key and channel_key != "main":
            _ensure_studio_channel(page, channel_key=channel_key)
        return page, None, None
    cdp_ok = _ensure_cdp_chrome() if launch_if_closed else _is_cdp_chrome_running()
    if not cdp_ok:
        return None, None, None
    from playwright.sync_api import sync_playwright
    pw_ctx = sync_playwright().start()
    browser = pw_ctx.chromium.connect_over_cdp(CDP_URL)
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    own_page = ctx.new_page()
    own_page.set_viewport_size({"width": 1440, "height": 1000})
    if channel_key and channel_key != "main":
        _ensure_studio_channel(own_page, channel_key=channel_key)
    return own_page, own_page, pw_ctx


def apply_endscreen_blueprint_studio(
    video_id: str,
    blueprint: dict = None,
    page=None,
    dry_run: bool = False,
    launch_if_closed: bool = False,
) -> dict:
    """
    Applies a 3-element End Screen template (Next Episode / Best for Viewer + Series Playlist + Subscribe)
    inside YouTube Studio Video Editor (`https://studio.youtube.com/video/<id>/editor`).
    """
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not video_id:
        return {"video_id": "", "status": "error", "applied": False, "error": "missing_video_id"}

    own_page = None
    pw_ctx = None
    try:
        pg, own_page, pw_ctx = _open_studio_page(page=page, launch_if_closed=launch_if_closed)
        if pg is None:
            return {"video_id": video_id, "checked_at": checked_at, "status": "skipped_cdp_offline", "applied": False}

        pg.goto("about:blank", wait_until="domcontentloaded", timeout=15000)
        pg.goto(f"https://studio.youtube.com/video/{video_id}/edit", wait_until="domcontentloaded", timeout=35000)

        for _ in range(18):
            time.sleep(0.8)
            if "accounts.google.com" in (pg.url or "").lower():
                return {"video_id": video_id, "checked_at": checked_at, "status": "not_signed_in", "applied": False}
            if pg.locator("ytcp-text-dropdown-trigger#endscreen-editor-link").count() > 0:
                break

        if dry_run:
            return {"video_id": video_id, "checked_at": checked_at, "status": "dry_run_ready", "applied": False}

        es_btn = pg.locator("ytcp-text-dropdown-trigger#endscreen-editor-link, #endscreen-editor-link").first
        if es_btn.count() == 0:
            body_l = (pg.evaluate("() => (document.body ? document.body.innerText : '')") or "").lower()
            if any(k in body_l for k in ("oops, something went wrong", "video not found", "couldn't find", "permission")):
                return {"video_id": video_id, "checked_at": checked_at, "status": "video_deleted_or_missing", "applied": False, "permanent_skip": True}
            return {"video_id": video_id, "checked_at": checked_at, "status": "endscreen_control_not_found", "applied": False}
        try:
            is_es_disabled = bool(
                es_btn.evaluate("el => Boolean(el.disabled || el.hasAttribute('disabled') || el.getAttribute('aria-disabled') === 'true')")
            )
            if is_es_disabled:
                try:
                    es_btn.scroll_into_view_if_needed(timeout=2000)
                    es_btn.hover(force=True, timeout=2000)
                    time.sleep(0.5)
                except Exception:
                    pass
                side_txt = (pg.evaluate("() => (document.body ? document.body.innerText : '')") or "").lower()
                if "unsupported aspect" in side_txt:
                    return {"video_id": video_id, "checked_at": checked_at, "status": "endscreen_unsupported_aspect_ratio", "applied": False, "permanent_skip": True}
                return {"video_id": video_id, "checked_at": checked_at, "status": "endscreen_disabled_on_video", "applied": False}
        except Exception:
            pass

        es_btn.click(timeout=5000)
        time.sleep(2.2)

        # If End Screen already has placed elements (Discard button or delete element control without needing templates)
        if pg.locator("button[aria-label*='Delete element' i], ytcp-icon-button[aria-label*='Delete' i]").count() > 0:
            try:
                pg.locator("#discard-button, button:has-text('Discard changes'), ytcp-icon-button#close-button").first.click(timeout=3000)
            except Exception:
                try:
                    pg.keyboard.press("Escape")
                except Exception:
                    pass
            return {"video_id": video_id, "checked_at": checked_at, "status": "already_applied", "applied": True}

        # Prioritize self-populating template cards ("2 videos" / "1 video, 1 subscribe") before playlist templates
        tpl = None
        for tpl_sel in (
            "ytve-endscreen-template-picker div.card[aria-label='2 videos']",
            "ytve-endscreen-template-picker div.card[aria-label*='1 video, 1 subscribe' i]",
            "ytve-endscreen-template-picker div.card[aria-label*='1 video, 1 playlist, 1 subscribe' i]",
            "ytve-endscreen-template-picker div.card",
            "ytve-endscreen-template-picker-card",
        ):
            cand = pg.locator(tpl_sel).first
            if cand.count() > 0:
                tpl = cand
                break
        if tpl is not None and tpl.count() > 0:
            tpl.click(timeout=5000)
            time.sleep(2.0)
            save_btn = pg.locator("ytcp-button#save-button:not([disabled]), #save-button button:not([disabled]), ytcp-button#save:not([disabled]), button:has-text('Save'):not([disabled])").first
            if save_btn.count() > 0:
                save_btn.click(timeout=5000)
                time.sleep(2.5)
                return {"video_id": video_id, "checked_at": checked_at, "status": "applied", "applied": True}

        try:
            pg.keyboard.press("Escape")
        except Exception:
            pass
        return {"video_id": video_id, "checked_at": checked_at, "status": "endscreen_already_set_or_unavailable", "applied": False}
    except Exception as e:
        return {"video_id": video_id, "checked_at": checked_at, "status": "error", "applied": False, "error": str(e)[:200]}
    finally:
        if own_page is not None:
            try:
                own_page.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass


def sync_unapplied_endscreens_studio(max_videos: int = 3, dry_run: bool = False, launch_if_closed: bool = False) -> dict:
    """Applies pending End-Screen blueprints from `endscreen_blueprints.json` in YouTube Studio."""
    if not os.path.exists(END_SCREEN_BLUEPRINTS_PATH):
        return {"status": "ok", "pending_unapplied": 0, "applied": 0, "results": []}
    with open(END_SCREEN_BLUEPRINTS_PATH, "r") as bf:
        data = json.load(bf)
    bps = data.get("blueprints", [])
    now_epoch_es = time.time()
    all_unapplied = [
        (idx, b) for idx, b in enumerate(bps)
        if b.get("video_id") and not b.get("studio_applied") and not b.get("studio_skipped_permanent")
    ]
    unapplied_indexed = []
    for idx, b in all_unapplied:
        att_ep = _parse_iso_epoch(b.get("last_attempt_at") or "")
        backoff_sec = 7 * 86400 if b.get("last_attempt_status") == "endscreen_disabled_on_video" else 86400
        if (now_epoch_es - att_ep) >= backoff_sec:
            unapplied_indexed.append((idx, b))
    if not unapplied_indexed and all_unapplied:
        unapplied_indexed = all_unapplied
    unapplied_indexed.sort(
        key=lambda ib: (
            _flagship_studio_priority(ib[1].get("game_title") or ib[1].get("title") or ""),
            -ib[0],
        )
    )
    unapplied = [b for _, b in unapplied_indexed]
    if not unapplied:
        return {"status": "ok", "pending_unapplied": 0, "applied": 0, "results": []}

    if not dry_run and not launch_if_closed and not _is_cdp_chrome_running():
        return {"status": "skipped_cdp_offline", "pending_unapplied": len(unapplied), "applied": 0, "results": []}

    if dry_run and not _is_cdp_chrome_running():
        return {
            "status": "dry_run",
            "pending_unapplied": len(unapplied),
            "applied": 0,
            "results": [{"video_id": b["video_id"], "status": "dry_run_pending_cdp_offline", "applied": False} for b in unapplied[:max_videos]],
        }

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    applied_ids = set()
    pg, own_pg, pw_ctx = _open_studio_page(page=None, launch_if_closed=launch_if_closed)
    if pg is None:
        return {"status": "skipped_cdp_offline", "pending_unapplied": len(unapplied), "applied": 0, "results": []}
    try:
        for bp in unapplied[:max(1, int(max_videos))]:
            res = apply_endscreen_blueprint_studio(bp["video_id"], blueprint=bp, page=pg, dry_run=dry_run, launch_if_closed=False)
            results.append(res)
            if res.get("applied"):
                applied_ids.add(bp["video_id"])
    finally:
        if own_pg is not None:
            try:
                own_pg.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass

    attempt_statuses = {r.get("video_id"): r.get("status") for r in results if r.get("video_id")}
    perm_skip_statuses = {r.get("video_id"): r.get("status") for r in results if r.get("video_id") and r.get("permanent_skip")}
    if applied_ids or attempt_statuses or perm_skip_statuses:
        for bp in bps:
            vid_b = bp.get("video_id")
            if vid_b in applied_ids:
                bp["studio_applied"] = True
                bp["applied_at"] = now_iso
            elif vid_b in perm_skip_statuses:
                bp["studio_skipped_permanent"] = True
                bp["last_attempt_at"] = now_iso
                bp["last_attempt_status"] = perm_skip_statuses[vid_b]
            elif vid_b in attempt_statuses:
                bp["last_attempt_at"] = now_iso
                bp["last_attempt_status"] = attempt_statuses[vid_b]
        _atomic_write_json(END_SCREEN_BLUEPRINTS_PATH, {"blueprints": bps})

    return {
        "status": "ok",
        "pending_unapplied": max(0, len(all_unapplied) - len(applied_ids) - len(perm_skip_statuses)),
        "applied": len(applied_ids),
        "skipped_permanent": len(perm_skip_statuses),
        "results": results,
    }


def pin_channel_comment_studio(video_id: str, page=None, dry_run: bool = False, launch_if_closed: bool = False) -> dict:
    """Pins the channel's top navigation/poll comment inside YouTube Studio Video Comments."""
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not video_id:
        return {"video_id": "", "status": "error", "pinned": False, "error": "missing_video_id"}

    own_page = None
    pw_ctx = None
    try:
        pg, own_page, pw_ctx = _open_studio_page(page=page, launch_if_closed=launch_if_closed)
        if pg is None:
            return {"video_id": video_id, "checked_at": checked_at, "status": "skipped_cdp_offline", "pinned": False}

        pg.goto("about:blank", wait_until="domcontentloaded", timeout=15000)
        pg.goto(f"https://studio.youtube.com/video/{video_id}/comments", wait_until="domcontentloaded", timeout=35000)

        for _ in range(18):
            time.sleep(0.8)
            if "accounts.google.com" in (pg.url or "").lower():
                return {"video_id": video_id, "checked_at": checked_at, "status": "not_signed_in", "pinned": False}
            if pg.locator("ytcp-chip:has-text('Unresponded'), ytcp-comment-thread, #clear-icon").count() > 0:
                break

        # Remove Studio's default `Response status: Unresponded` chip so creator/self comments appear
        try:
            unresp_del = pg.locator(
                "ytcp-chip:has-text('Unresponded') ytcp-icon-button#delete-icon, "
                "ytcp-chip:has-text('Unresponded') #delete-icon, "
                "ytcp-chip#chip-3 ytcp-icon-button#delete-icon, "
                "ytcp-chip#chip-3 button, "
                "ytcp-icon-button#delete-icon[aria-label='Remove']"
            ).first
            if unresp_del.count() > 0:
                unresp_del.click(timeout=4000)
                time.sleep(2.5)
            if pg.locator("ytcp-chip:has-text('Unresponded')").count() > 0:
                pg.evaluate(
                    """() => {
                        const chips = Array.from(document.querySelectorAll('ytcp-chip'));
                        for (const ch of chips) {
                            if (/unresponded/i.test(ch.innerText || '')) {
                                const del = ch.querySelector('#delete-icon, ytcp-icon-button, button');
                                if (del) del.click();
                            }
                        }
                    }"""
                )
                for _ in range(8):
                    time.sleep(0.5)
                    if pg.locator("ytcp-chip:has-text('Unresponded')").count() == 0 and (
                        pg.locator("ytcp-comment-thread, ytcp-comment").count() > 0 or _ >= 4
                    ):
                        break
        except Exception:
            pass

        body_txt = pg.evaluate("() => (document.body ? document.body.innerText : '')") or ""
        if "pinned by" in body_txt.lower():
            return {"video_id": video_id, "checked_at": checked_at, "status": "already_pinned", "pinned": True}

        if dry_run:
            return {"video_id": video_id, "checked_at": checked_at, "status": "dry_run_ready", "pinned": False}

        comment_row = pg.locator(
            "ytcp-comment-thread:has-text('@thesilentgamearchive'), "
            "ytcp-comment:has-text('@thesilentgamearchive'), "
            "ytcp-comment-thread:has-text('The Silent Game Archive'), "
            "ytcp-comment:has-text('The Silent Game Archive'), "
            "ytcp-comment-thread:has-text('@thesilentmobilearchive'), "
            "ytcp-comment:has-text('@thesilentmobilearchive'), "
            "ytcp-comment-thread:has-text('The Silent Mobile Archive'), "
            "ytcp-comment:has-text('The Silent Mobile Archive'), "
            "ytcp-comment-thread:has-text('@thesilentambiencearchive'), "
            "ytcp-comment:has-text('@thesilentambiencearchive'), "
            "ytcp-comment-thread:has-text('The Silent Ambience Archive'), "
            "ytcp-comment:has-text('The Silent Ambience Archive')"
        ).first
        if comment_row.count() > 0:
            menu_btn = comment_row.locator("button[aria-label*='Action menu' i], ytcp-icon-button[aria-label*='Action' i]").first
            if menu_btn.count() > 0:
                menu_btn.click(timeout=5000)
                time.sleep(1.0)
                pin_item = pg.locator("tp-yt-paper-item:has-text('Pin'), ytcp-text-menu tp-yt-paper-item:has-text('Pin')").first
                if pin_item.count() > 0:
                    pin_item.click(timeout=5000)
                    time.sleep(1.0)
                    conf_btn = pg.locator("ytcp-confirm-dialog ytcp-button:has-text('Pin'), tp-yt-paper-dialog button:has-text('Pin')").first
                    if conf_btn.count() > 0:
                        conf_btn.click(timeout=5000)
                        time.sleep(1.8)
                    return {"video_id": video_id, "checked_at": checked_at, "status": "pinned", "pinned": True}

        return {"video_id": video_id, "checked_at": checked_at, "status": "channel_comment_not_found_in_dom", "pinned": False}
    except Exception as e:
        return {"video_id": video_id, "checked_at": checked_at, "status": "error", "pinned": False, "error": str(e)[:200]}
    finally:
        if own_page is not None:
            try:
                own_page.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass


def sync_unpinned_channel_comments_studio(max_pins: int = 3, dry_run: bool = False, launch_if_closed: bool = False, channel_key: str = "main") -> dict:
    """Pins unpinned channel comments logged in `commented_videos.json` via Studio."""
    if not os.path.exists(COMMENTED_VIDEOS_PATH):
        return {"status": "ok", "pending_unpinned": 0, "pinned": 0, "results": []}
    with open(COMMENTED_VIDEOS_PATH, "r") as cf:
        c_data = json.load(cf)
    cmap = c_data.get("commented_video_ids", {})
    now_epoch_pin = time.time()
    future_sched_vids = _load_future_scheduled_video_ids()
    all_raw_unpinned = [
        (vid, meta) for vid, meta in cmap.items()
        if isinstance(meta, dict)
        and not meta.get("pinned_in_studio")
        and (not channel_key or (meta.get("target_channel_key") or "main") == channel_key)
    ]
    all_unpinned = [(vid, meta) for vid, meta in all_raw_unpinned if str(vid) not in future_sched_vids]
    skipped_unreleased = len(all_raw_unpinned) - len(all_unpinned)
    unpinned = [
        (vid, meta) for vid, meta in all_unpinned
        if (now_epoch_pin - _parse_iso_epoch((meta or {}).get("last_pin_attempt_at") or "")) >= 86400
    ]
    if not unpinned and all_unpinned:
        unpinned = all_unpinned
    unpinned.sort(
        key=lambda x: (
            _flagship_studio_priority((x[1] or {}).get("game_title") or (x[1] or {}).get("title") or ""),
            -_parse_iso_epoch((x[1] or {}).get("posted_at") or ""),
        )
    )
    if not unpinned:
        return {"status": "ok", "pending_unpinned": 0, "skipped_unreleased": skipped_unreleased, "pinned": 0, "results": []}

    if not dry_run and not launch_if_closed and not _is_cdp_chrome_running():
        return {"status": "skipped_cdp_offline", "pending_unpinned": len(unpinned), "skipped_unreleased": skipped_unreleased, "pinned": 0, "results": []}

    if dry_run and not _is_cdp_chrome_running():
        return {
            "status": "dry_run",
            "pending_unpinned": len(unpinned),
            "skipped_unreleased": skipped_unreleased,
            "pinned": 0,
            "results": [{"video_id": vid, "status": "dry_run_pending_cdp_offline", "pinned": False} for vid, _ in unpinned[:max_pins]],
        }

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    pinned_ids = set()
    pg, own_pg, pw_ctx = _open_studio_page(page=None, launch_if_closed=launch_if_closed)
    if pg is None:
        return {"status": "skipped_cdp_offline", "pending_unpinned": len(unpinned), "pinned": 0, "results": []}
    try:
        for vid, _ in unpinned[:max(1, int(max_pins))]:
            res = pin_channel_comment_studio(vid, page=pg, dry_run=dry_run, launch_if_closed=False)
            results.append(res)
            if res.get("pinned"):
                pinned_ids.add(vid)
    finally:
        if own_pg is not None:
            try:
                own_pg.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass

    pin_statuses = {r.get("video_id"): r.get("status") for r in results if r.get("video_id")}
    if pinned_ids or pin_statuses:
        for vid, st_p in pin_statuses.items():
            if vid in cmap and isinstance(cmap[vid], dict):
                if vid in pinned_ids:
                    cmap[vid]["pinned_in_studio"] = True
                    cmap[vid]["pinned_at"] = now_iso
                else:
                    cmap[vid]["last_pin_attempt_at"] = now_iso
                    cmap[vid]["last_pin_status"] = st_p
        _atomic_write_json(COMMENTED_VIDEOS_PATH, c_data)

    return {"status": "ok", "pending_unpinned": max(0, len(all_unpinned) - len(pinned_ids)), "pinned": len(pinned_ids), "results": results}


def is_valid_distinct_ab_pair(variant_a_path: str, variant_b_path: str, pkg: dict = None):
    """
    Validates that Thumbnail A and Thumbnail B are genuinely distinct, equal-quality
    Collector Posters (never identical/border-cropped clones or raw HUD screenshots).
    """
    if not variant_a_path or not variant_b_path:
        return False, "missing_inputs"
    if not (os.path.exists(variant_a_path) and os.path.exists(variant_b_path)):
        return False, "thumbnail_file_missing"
    if os.path.abspath(variant_a_path) == os.path.abspath(variant_b_path):
        return False, "identical_paths"
    if os.path.getsize(variant_a_path) > 2097152 or os.path.getsize(variant_b_path) > 2097152:
        return False, "thumbnail_over_2mb"

    has_distinct_flag = bool((pkg or {}).get("variant_b_distinct_collector"))
    ab_showdown_mode = str((pkg or {}).get("ab_showdown_mode") or "").strip().lower()
    vb_meta_p = f"{variant_b_path}.meta.json"
    if (not has_distinct_flag or not ab_showdown_mode) and os.path.exists(vb_meta_p):
        try:
            with open(vb_meta_p, "r", encoding="utf-8") as vmf:
                vm = json.load(vmf) or {}
            if not has_distinct_flag:
                has_distinct_flag = bool(vm.get("distinct_collector_poster"))
            if not ab_showdown_mode:
                ab_showdown_mode = str(vm.get("ab_showdown_mode") or "").strip().lower()
        except Exception:
            pass
    if not has_distinct_flag:
        return False, "variant_b_not_distinct_collector_poster"

    try:
        from PIL import Image, ImageChops, ImageStat
        import math
        with Image.open(variant_a_path) as im_a, Image.open(variant_b_path) as im_b:
            wa, ha = im_a.size
            wb, hb = im_b.size
            crop_a = im_a.convert("L").crop((int(wa * 0.04), int(ha * 0.20), int(wa * 0.96), int(ha * 0.94))).resize((160, 90), Image.Resampling.BILINEAR)
            crop_b = im_b.convert("L").crop((int(wb * 0.04), int(hb * 0.20), int(wb * 0.96), int(hb * 0.94))).resize((160, 90), Image.Resampling.BILINEAR)
            b_mean_luma = float(ImageStat.Stat(im_b.convert("L")).mean[0])
        if wb != 1920 or hb != 1080:
            return False, f"variant_b_invalid_dimensions ({wb}x{hb})"
        if b_mean_luma < 8.0:
            return False, f"variant_b_black_frame (luma={b_mean_luma:.1f})"
        mad = float(ImageStat.Stat(ImageChops.difference(crop_a, crop_b)).mean[0])
        pa = list(crop_a.getdata())
        pb = list(crop_b.getdata())
        n = float(len(pa))
        ma = sum(pa) / n
        mb = sum(pb) / n
        num = sum((a - ma) * (b - mb) for a, b in zip(pa, pb))
        den_a = math.sqrt(sum((a - ma) ** 2 for a in pa))
        den_b = math.sqrt(sum((b - mb) ** 2 for b in pb))
        corr = num / (den_a * den_b) if (den_a > 0 and den_b > 0) else 1.0
        if mad < 22.0 or corr >= 0.85:
            return False, f"clone_or_crop_variant_b (mad={mad:.1f}, corr={corr:.2f})"
    except Exception as img_err:
        return False, f"ab_image_compare_error: {img_err}"

    try:
        from thumbnail_critic import audit_thumbnail_integrity
        exp_g = (pkg or {}).get("game_title", "")
        exp_p = (pkg or {}).get("part_num")
        exp_s = (pkg or {}).get("dynamic_subtitle", "")
        exp_d = (pkg or {}).get("creation_date", "")
        chk_a = audit_thumbnail_integrity(variant_a_path, expected_game=exp_g, expected_part=exp_p, expected_subtitle=exp_s, expected_date=exp_d, use_vision_llm=False)
        if not chk_a.get("passed", True):
            return False, f"variant_a_failed_integrity: {chk_a.get('issues')}"
        if ab_showdown_mode != "watercolor_vs_gaming":
            chk_b = audit_thumbnail_integrity(variant_b_path, expected_game=exp_g, expected_part=exp_p, expected_subtitle=exp_s, expected_date=exp_d, use_vision_llm=False)
            filtered_b = [iss for iss in (chk_b.get("issues") or []) if "MISSING COLLECTOR POSTER BORDER" not in str(iss)]
            if filtered_b:
                return False, f"variant_b_failed_integrity: {filtered_b}"
    except Exception:
        pass

    return True, "ok"


def enable_thumbnail_ab_test_studio(
    video_id: str,
    variant_a_path: str,
    variant_b_path: str,
    page=None,
    dry_run: bool = False,
    launch_if_closed: bool = False,
    pkg: dict = None,
) -> dict:
    """Enables YouTube Studio's native 'Test & compare' A/B thumbnail experiment when both assets are distinct equal-quality Collector Posters."""
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not video_id or not variant_a_path or not variant_b_path:
        return {"video_id": video_id or "", "status": "error", "enabled": False, "error": "missing_inputs"}
    if not (os.path.exists(variant_a_path) and os.path.exists(variant_b_path)):
        return {"video_id": video_id, "status": "error", "enabled": False, "error": "thumbnail_file_missing"}
    if os.path.getsize(variant_a_path) > 2097152 or os.path.getsize(variant_b_path) > 2097152:
        return {"video_id": video_id, "status": "error", "enabled": False, "error": "thumbnail_over_2mb"}
    valid_ab, ab_reason = is_valid_distinct_ab_pair(variant_a_path, variant_b_path, pkg=pkg)
    if not valid_ab:
        return {"video_id": video_id, "checked_at": checked_at, "status": "skipped_invalid_ab_pair", "enabled": False, "error": ab_reason}

    own_page = None
    pw_ctx = None
    try:
        pg, own_page, pw_ctx = _open_studio_page(page=page, launch_if_closed=launch_if_closed)
        if pg is None:
            return {"video_id": video_id, "checked_at": checked_at, "status": "skipped_cdp_offline", "enabled": False}

        pg.goto("about:blank", wait_until="domcontentloaded", timeout=15000)
        pg.goto(f"https://studio.youtube.com/video/{video_id}/edit", wait_until="domcontentloaded", timeout=35000)

        body_txt = ""
        for _ in range(18):
            time.sleep(0.8)
            if "accounts.google.com" in (pg.url or "").lower():
                return {"video_id": video_id, "checked_at": checked_at, "status": "not_signed_in", "enabled": False}
            body_txt = pg.evaluate("() => (document.body ? document.body.innerText : '')") or ""
            if "thumbnail" in body_txt.lower() or "video details" in body_txt.lower():
                break

        if dry_run:
            return {"video_id": video_id, "checked_at": checked_at, "status": "dry_run_ready", "enabled": False}

        tc_btn = pg.locator(
            "button[aria-label='A/B Testing'], button#select-button:has-text('A/B Testing'), "
            "button:has-text('Test & compare'), ytcp-button:has-text('Test & compare'), [aria-label*='Test & compare' i]"
        ).first
        if tc_btn.count() == 0:
            return {"video_id": video_id, "checked_at": checked_at, "status": "test_compare_unavailable_on_channel", "enabled": False}

        tc_btn.click(timeout=5000)
        time.sleep(1.8)
        ab_dlg_txt = (
            pg.evaluate(
                """() => Array.from(document.querySelectorAll('ytcp-dialog, tp-yt-paper-dialog'))
                    .filter(d => d.offsetParent !== null)
                    .map(d => d.innerText || '')
                    .join('\\n')"""
            )
            or ""
        ).lower()
        if "help us keep youtube safe" in ab_dlg_txt or "lost access to advanced features" in ab_dlg_txt:
            try:
                pg.keyboard.press("Escape")
            except Exception:
                pass
            return {"video_id": video_id, "checked_at": checked_at, "status": "advanced_features_required", "enabled": False}
        # Select 'Thumbnail only' chip so Studio does not require a 2nd title
        thumb_only_tab = pg.locator(
            "ytcp-chip[role='radio']:has-text('Thumbnail only'), ytcp-chip#chip-1:has-text('Thumbnail only'), "
            "ytcp-dialog :text-is('Thumbnail only'), tp-yt-paper-radio-button:has-text('Thumbnail only'), button:has-text('Thumbnail only')"
        ).first
        if thumb_only_tab.count() > 0:
            thumb_only_tab.click(timeout=5000)
            time.sleep(1.2)

        file_inputs = pg.locator("ytcp-dialog:has(#set-test-button) input[type='file']")
        if file_inputs.count() == 0:
            file_inputs = pg.locator("ytcp-dialog input[type='file']")
        cnt = file_inputs.count()
        if cnt >= 2:
            file_inputs.nth(0).set_input_files(os.path.abspath(variant_a_path))
            time.sleep(1.2)
            file_inputs.nth(1).set_input_files(os.path.abspath(variant_b_path))
            # Wait up to 18s for both thumbnail uploads to complete so 'Set test' becomes enabled
            set_test_clicked = False
            for _ in range(18):
                time.sleep(1.0)
                set_test_btn = pg.locator(
                    "ytcp-button#set-test-button:not([disabled]):not([aria-disabled='true']), "
                    "button[aria-label='Set test']:not([disabled]):not([aria-disabled='true']), "
                    "ytcp-dialog button:has-text('Set test'):not([disabled])"
                ).first
                if set_test_btn.count() > 0:
                    try:
                        if set_test_btn.is_enabled():
                            set_test_btn.click(timeout=5000)
                            set_test_clicked = True
                            break
                    except Exception:
                        pass
            if set_test_clicked:
                for _ in range(10):
                    time.sleep(0.8)
                    save_btn = pg.locator("ytcp-button#save:not([disabled]):not([aria-disabled='true']), button[aria-label='Save']:not([disabled]):not([aria-disabled='true'])").first
                    if save_btn.count() > 0:
                        try:
                            if save_btn.is_enabled():
                                save_btn.click(timeout=5000)
                                time.sleep(2.5)
                                return {"video_id": video_id, "checked_at": checked_at, "status": "ab_test_enabled", "enabled": True}
                        except Exception:
                            pass

        try:
            pg.keyboard.press("Escape")
        except Exception:
            pass
        return {"video_id": video_id, "checked_at": checked_at, "status": "ab_test_upload_incomplete", "enabled": False}
    except Exception as e:
        return {"video_id": video_id, "checked_at": checked_at, "status": "error", "enabled": False, "error": str(e)[:200]}
    finally:
        if own_page is not None:
            try:
                own_page.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass


def sync_thumbnail_ab_tests_studio(max_tests: int = 1, dry_run: bool = False, launch_if_closed: bool = False, channel_key: str = "main") -> dict:
    """Enables YouTube Studio Test & Compare on uploaded episodes having verified Variant A & B posters."""
    cands = []
    for qp in sorted(glob.glob(os.path.join(QUEUE_DIR, "package_*.json")), key=os.path.getmtime, reverse=True):
        try:
            with open(qp, "r") as f:
                pkg = json.load(f)
            if channel_key and (pkg.get("target_channel_key") or "main") != channel_key:
                continue
            vid = pkg.get("youtube_video_id")
            va = pkg.get("thumbnail_path")
            vb = pkg.get("thumbnail_variant_b") or pkg.get("thumbnail_variant_b_path")
            if (
                vid and va and vb
                and va != vb
                and not pkg.get("studio_ab_test_enabled")
                and os.path.exists(va) and os.path.exists(vb)
                and is_valid_distinct_ab_pair(va, vb, pkg=pkg)[0]
            ):
                cands.append((qp, vid, va, vb, pkg))
        except Exception:
            continue
    cands.sort(
        key=lambda item: (
            _flagship_studio_priority(item[4].get("game_title") or item[4].get("title") or ""),
            -os.path.getmtime(item[0]),
        )
    )

    if not cands:
        return {"status": "ok", "pending_tests": 0, "enabled": 0, "results": []}
    if not dry_run and not launch_if_closed and not _is_cdp_chrome_running():
        return {"status": "skipped_cdp_offline", "pending_tests": len(cands), "enabled": 0, "results": []}
    if dry_run and not _is_cdp_chrome_running():
        return {
            "status": "dry_run",
            "pending_tests": len(cands),
            "enabled": 0,
            "results": [{"video_id": vid, "status": "dry_run_pending_cdp_offline", "enabled": False} for _, vid, _, _, _ in cands[:max_tests]],
        }

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    enabled_cnt = 0
    pg, own_pg, pw_ctx = _open_studio_page(page=None, launch_if_closed=launch_if_closed)
    if pg is None:
        return {"status": "skipped_cdp_offline", "pending_tests": len(cands), "enabled": 0, "results": []}
    try:
        for qp, vid, va, vb, pkg in cands[:max(1, int(max_tests))]:
            res = enable_thumbnail_ab_test_studio(vid, va, vb, page=pg, dry_run=dry_run, launch_if_closed=False, pkg=pkg)
            results.append(res)
            if res.get("enabled"):
                enabled_cnt += 1
                pkg["studio_ab_test_enabled"] = True
                pkg["studio_ab_test_at"] = now_iso
                _atomic_write_json(qp, pkg)
    finally:
        if own_pg is not None:
            try:
                own_pg.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass

    return {"status": "ok", "pending_tests": max(0, len(cands) - enabled_cnt), "enabled": enabled_cnt, "results": results}


def mark_series_playlist_studio(playlist_id: str, page=None, dry_run: bool = False, launch_if_closed: bool = False) -> dict:
    """Marks a YouTube playlist as an Official Series Playlist via YouTube Playlist Settings dialog."""
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not playlist_id or not str(playlist_id).startswith("PL"):
        return {"playlist_id": playlist_id or "", "status": "skipped_invalid_id", "marked": False}

    own_page = None
    pw_ctx = None
    try:
        pg, own_page, pw_ctx = _open_studio_page(page=page, launch_if_closed=launch_if_closed)
        if pg is None:
            return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "skipped_cdp_offline", "marked": False}

        pg.goto("about:blank", wait_until="domcontentloaded", timeout=15000)
        pg.goto(f"https://www.youtube.com/playlist?list={playlist_id}", wait_until="domcontentloaded", timeout=35000)

        for _ in range(15):
            time.sleep(0.8)
            if "accounts.google.com" in (pg.url or "").lower():
                return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "not_signed_in", "marked": False}
            if pg.locator("button[aria-label='More actions']:visible").count() > 0:
                break

        if dry_run:
            return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "dry_run_ready", "marked": False}

        more_btn = pg.locator("button[aria-label='More actions']:visible").first
        if more_btn.count() == 0:
            return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "more_actions_not_found", "marked": False}
        more_btn.click(timeout=4000)
        time.sleep(0.9)

        ps_item = pg.locator(
            "yt-list-item-view-model:has-text('Playlist Settings'):visible, "
            "ytd-menu-service-item-renderer:has-text('Playlist Settings'):visible, "
            "tp-yt-paper-item:has-text('Playlist Settings'):visible"
        ).first
        if ps_item.count() == 0:
            return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "playlist_settings_menu_not_found", "marked": False}
        ps_item.click(timeout=4000)
        time.sleep(1.8)

        series_row = pg.locator("yt-toggle-form-field-renderer:has-text('Set as official series')").first
        if series_row.count() > 0:
            tgl = series_row.locator("tp-yt-paper-toggle-button, [role='switch'], [role='checkbox']").first
            if tgl.count() > 0:
                already_on = bool(
                    tgl.evaluate(
                        "(el) => Boolean(el.checked || el.hasAttribute('checked') || el.getAttribute('aria-checked') === 'true')"
                    )
                )
                if already_on:
                    pg.keyboard.press("Escape")
                    time.sleep(0.5)
                    return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "already_official_series", "marked": True}
                tgl.click(timeout=4000)
                time.sleep(1.0)
                done_btn = pg.locator("tp-yt-paper-dialog button:has-text('Done'):visible, yt-dialog-view-model button:has-text('Done'):visible").first
                if done_btn.count() > 0:
                    done_btn.click(timeout=4000)
                    time.sleep(1.5)
                return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "marked_official_series", "marked": True}

        return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "series_toggle_not_found", "marked": False}
    except Exception as e:
        return {"playlist_id": playlist_id, "checked_at": checked_at, "status": "error", "marked": False, "error": str(e)[:200]}
    finally:
        if own_page is not None:
            try:
                own_page.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass


def sync_official_series_playlists_studio(max_playlists: int = 2, dry_run: bool = False, launch_if_closed: bool = False) -> dict:
    """Marks configured playlists from `channel_playlists.json` as Official Series Playlists in Studio."""
    if not os.path.exists(PLAYLISTS_PATH):
        return {"status": "ok", "pending_playlists": 0, "marked": 0, "results": []}
    with open(PLAYLISTS_PATH, "r") as pf:
        pmap = json.load(pf)
    st = {}
    if os.path.exists(PLAYLISTS_STUDIO_STATE_PATH):
        try:
            with open(PLAYLISTS_STUDIO_STATE_PATH, "r") as sf:
                st = json.load(sf)
        except Exception:
            st = {}

    pl_pairs = []
    seen = set()
    for game_key, raw_id in pmap.items():
        pid = str(raw_id or "").split("list=")[-1].strip()
        if pid.startswith("PL") and len(pid) >= 12 and pid not in seen and not (st.get(pid) or {}).get("official_series_enabled"):
            seen.add(pid)
            pl_pairs.append((_flagship_studio_priority(game_key), pid))
    pl_pairs.sort(key=lambda x: x[0])
    pl_ids = [pid for _, pid in pl_pairs]

    if not pl_ids:
        return {"status": "ok", "pending_playlists": 0, "marked": 0, "results": []}
    if not dry_run and not launch_if_closed and not _is_cdp_chrome_running():
        return {"status": "skipped_cdp_offline", "pending_playlists": len(pl_ids), "marked": 0, "results": []}
    if dry_run and not _is_cdp_chrome_running():
        return {
            "status": "dry_run",
            "pending_playlists": len(pl_ids),
            "marked": 0,
            "results": [{"playlist_id": pid, "status": "dry_run_pending_cdp_offline", "marked": False} for pid in pl_ids[:max_playlists]],
        }

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    marked_cnt = 0
    pg, own_pg, pw_ctx = _open_studio_page(page=None, launch_if_closed=launch_if_closed)
    if pg is None:
        return {"status": "skipped_cdp_offline", "pending_playlists": len(pl_ids), "marked": 0, "results": []}
    try:
        for pid in pl_ids[:max(1, int(max_playlists))]:
            res = mark_series_playlist_studio(pid, page=pg, dry_run=dry_run, launch_if_closed=False)
            results.append(res)
            if res.get("marked"):
                marked_cnt += 1
                st[pid] = {"official_series_enabled": True, "marked_at": now_iso}
    finally:
        if own_pg is not None:
            try:
                own_pg.close()
            except Exception:
                pass
        if pw_ctx is not None:
            try:
                pw_ctx.stop()
            except Exception:
                pass

    if marked_cnt:
        _atomic_write_json(PLAYLISTS_STUDIO_STATE_PATH, st)

    return {"status": "ok", "pending_playlists": max(0, len(pl_ids) - marked_cnt), "marked": marked_cnt, "results": results}


def _count_pending_studio_actions() -> dict:
    es_pending = 0
    if os.path.exists(END_SCREEN_BLUEPRINTS_PATH):
        try:
            es_pending = sum(
                1 for b in json.load(open(END_SCREEN_BLUEPRINTS_PATH)).get("blueprints", [])
                if b.get("video_id") and not b.get("studio_applied") and not b.get("studio_skipped_permanent")
            )
        except Exception:
            pass
    rel_pending = 0
    mp_path = os.path.join(BASE_DIR, "shorts_to_longform_mapping.json")
    if os.path.exists(mp_path):
        try:
            rel_pending = int(json.load(open(mp_path)).get("unlinked_count", 0))
        except Exception:
            pass
    pins_pending = 0
    if os.path.exists(COMMENTED_VIDEOS_PATH):
        try:
            cm = json.load(open(COMMENTED_VIDEOS_PATH)).get("commented_video_ids", {})
            pins_pending = sum(1 for m in cm.values() if isinstance(m, dict) and not m.get("pinned_in_studio"))
        except Exception:
            pass
    polls_pending = 0
    cs_path = os.path.join(BASE_DIR, "community_schedule.json")
    if os.path.exists(cs_path):
        try:
            polls_pending = sum(1 for p in json.load(open(cs_path)).get("scheduled_community_posts", []) if p.get("status") != "published")
        except Exception:
            pass
    return {
        "pending_endscreens": es_pending,
        "pending_related_shorts": rel_pending,
        "pending_comment_pins": pins_pending,
        "pending_community_polls": polls_pending,
    }


def run_studio_growth_sync(
    max_endscreens: int = 3,
    max_related: int = 3,
    max_pins: int = 3,
    max_ab_tests: int = 1,
    max_playlists: int = 2,
    dispatch_community: bool = True,
    dry_run: bool = False,
    launch_if_closed: bool = False,
) -> dict:
    """
    Unified YouTube Studio Growth Worker orchestrating all Studio-only controls:
    1. Refreshes `shorts_to_longform_mapping.json` locally (zero browser required)
    2. Links Shorts 'Related Video' pills (`sync_unlinked_shorts_related_videos`)
    3. Applies End-Screen blueprints (`sync_unapplied_endscreens_studio`)
    4. Pins channel navigation/poll comments (`sync_unpinned_channel_comments_studio`)
    5. Dispatches due Community Polls (`community_engine.dispatch_due_community_polls`)
    6. Enables native Thumbnail Test & Compare & marks Official Series Playlists
    """
    from shorts_manager import sync_shorts_to_longform_mapping
    try:
        sync_shorts_to_longform_mapping(BASE_DIR)
    except Exception:
        pass

    backlog = _count_pending_studio_actions()
    if not dry_run and not launch_if_closed and not _is_cdp_chrome_running():
        return {"status": "skipped_cdp_offline", **backlog}

    summary = {"status": "ok", "dry_run": dry_run, "backlog_before": backlog}
    try:
        summary["related_videos"] = sync_unlinked_shorts_related_videos(max_links=max_related, dry_run=dry_run, launch_if_closed=launch_if_closed)
    except Exception as e:
        summary["related_videos"] = {"status": "error", "error": str(e)[:120]}
    try:
        summary["endscreens"] = sync_unapplied_endscreens_studio(max_videos=max_endscreens, dry_run=dry_run, launch_if_closed=launch_if_closed)
    except Exception as e:
        summary["endscreens"] = {"status": "error", "error": str(e)[:120]}
    try:
        summary["comment_pins"] = sync_unpinned_channel_comments_studio(max_pins=max_pins, dry_run=dry_run, launch_if_closed=launch_if_closed)
    except Exception as e:
        summary["comment_pins"] = {"status": "error", "error": str(e)[:120]}
    try:
        summary["thumbnail_ab_tests"] = sync_thumbnail_ab_tests_studio(max_tests=max_ab_tests, dry_run=dry_run, launch_if_closed=launch_if_closed)
    except Exception as e:
        summary["thumbnail_ab_tests"] = {"status": "error", "error": str(e)[:120]}
    try:
        summary["series_playlists"] = sync_official_series_playlists_studio(max_playlists=max_playlists, dry_run=dry_run, launch_if_closed=launch_if_closed)
    except Exception as e:
        summary["series_playlists"] = {"status": "error", "error": str(e)[:120]}

    if dispatch_community and not dry_run:
        try:
            from community_engine import dispatch_due_community_polls
            dispatched = dispatch_due_community_polls(launch_browser=False, require_cdp_running=not launch_if_closed)
            summary["community_polls"] = {"dispatched": len(dispatched or [])}
        except Exception as e:
            summary["community_polls"] = {"status": "error", "error": str(e)[:120]}

    summary["backlog_after"] = _count_pending_studio_actions()
    return summary


def main() -> int:
    args = sys.argv[1:]
    if "--growth-sync" in args:
        dry_run = "--dry-run" in args
        res = run_studio_growth_sync(dry_run=dry_run, launch_if_closed="--launch" in args)
        print(json.dumps(res, indent=2))
        return 0
    if "--video" in args:
        idx = args.index("--video")
        if idx + 1 >= len(args):
            print("Usage: youtube_studio_auditor.py --video <VIDEO_ID>", file=sys.stderr)
            return 2
        res = audit_video_copyright_studio(args[idx + 1])
        print(json.dumps(res, indent=2))
        return 0 if res.get("clean") else 1

    # Default / --gta
    summary = audit_uploaded_gta_packages(only_unverified=False, max_videos=40)
    if summary.get("status") == "error" and summary.get("error"):
        print(f"ERROR: {summary['error']}", file=sys.stderr)
        return 2

    print("\n" + "=" * 78)
    print(f"LIVE YOUTUBE STUDIO /COPYRIGHT AUDIT — GTA VI ({summary['audited']} checked)")
    print("=" * 78)
    for r in summary.get("results", []):
        st = r["status"].upper()
        extra = ""
        if r.get("claims"):
            extra = " | " + "; ".join(
                f"{c.get('title')} - {c.get('artist')} ({c.get('timestamps')})" for c in r["claims"]
            )
        elif r.get("error"):
            extra = f" | err={r['error']}"
        print(f"  {r['label']:10s} [{r['video_id']}] -> {st:8s}{extra}")
    print("=" * 78)
    print(f"SUMMARY: {summary['clean']}/{summary['audited']} CLEAN | {len(summary['claimed'])} v3 CLAIM(S)")
    return 0 if not summary.get("claimed") else 1


if __name__ == "__main__":
    sys.exit(main())
