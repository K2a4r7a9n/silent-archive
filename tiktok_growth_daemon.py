#!/usr/bin/env python3
"""
The Silent Game Archive — TikTok Studio Viewer-Only Reply Manager (v2.0)
========================================================================
Clean, account-safe TikTok comment manager:
1. ZERO outbound hashtag auto-commenting, auto-liking, or auto-following (outbound bot 100% disabled).
2. ZERO self-comments on our own uploads (the video caption already carries the clean YouTube CTA).
3. ZERO browser localStorage / indexedDB security-key tampering (preserves native TikTok Studio session trust).
4. Checks `https://www.tiktok.com/tiktokstudio/comment` at most once every 2 hours in its own isolated tab
   and ONLY replies naturally when a real viewer leaves a genuine, brand-safe gaming comment.
5. Strict 0% forbidden terms ('walkthrough', 'walk-through', 'walkthru').
"""

import os
import re
import sys
import json
import time
import random
import urllib.request
from datetime import datetime, timezone
from tiktok_publisher import has_valid_tiktok_session, PROFILE_DIR, SESSION_FILE, sanitize_tiktok_text

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")
GROWTH_LEDGER_FILE = os.path.join(BASE_DIR, "tiktok_growth_ledger.json")

MAX_DAILY_VIEWER_REPLIES = 10
MAX_REPLIES_PER_CYCLE = 2
MIN_CHECK_INTERVAL_SEC = 7200  # Check viewer comments at most once every 2 hours

BRAND_SAFETY_BLOCKLIST = (
    "trump", "biden", "kamala", "harris", "obama", "vance", "putin", "zelensky", "netanyahu",
    "election", "democrat", "republican", "liberal", "conservative", "leftist", "right-wing",
    "maga", "socialist", "communist", "fascist", "zionist", "israel", "palestine", "gaza",
    "hamas", "idf", "ukraine", "iran", "abortion", "immigration", "deport", "politician",
    "gender", "men vs women", "women vs men", "male vs female", "feminist", "feminism",
    "misogyny", "misandry", "patriarchy", "incel", "redpill", "blackpill", "toxic masculinity",
    "body count", "cheating", "divorce", "pronouns", "woke", "anti-woke", "dei", "sweet baby",
    "culture war", "transgender", "lgbt", "racist", "racism", "sexist", "sexism",
    "drama", "exposed", "cancelled", "canceled", "allegations", "accused", "harassment",
    "lawsuit", "layoffs", "fired", "scandal", "controversy", "beef", "feud", "slop",
    "dead game", "trash game", "review bomb", "scam", "fraud", "toxic", "apology video",
    "predator", "groomer", "doxx", "swatted", "ragebait", "rage bait", "boycott",
    "giveaway", "crypto", "bitcoin", "solana", "nft", "nsfw", "18+", "onlyfans", "f4f",
    "promote it on", "dm me", "send pic", "check bio", "whatsapp", "telegram",
)

AI_BUZZWORDS = (
    "iconic", "psychological tension", "testament", "masterclass", "palpable", "undeniably",
    "truly shines", "atmosphere breathe", "visual direction", "elevates", "captivating",
    "symphony", "unparalleled", "breathtaking", "seamlessly", "delve", "tapestry",
    "showcase of", "hits different", "never gets old", "this game", "episode 1",
    "i suck", "im terrible", "i'm terrible", "skill issue on my part", "trash game", "dead game",
)


def is_brand_safe_tiktok_comment(text: str) -> bool:
    if not text:
        return False
    low = text.lower().strip()
    if len(low) < 2:
        return False
    for term in BRAND_SAFETY_BLOCKLIST:
        if len(term) <= 4:
            if re.search(rf"\b{re.escape(term)}\b", low):
                return False
        elif term in low:
            return False
    return True


def _load_gemini_key() -> str:
    val = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not val and os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE) as f:
                for line in f:
                    if line.startswith(("GEMINI_API_KEY=", "GOOGLE_API_KEY=")):
                        val = line.strip().split("=", 1)[1].strip(' "\'')
                        if val:
                            break
        except Exception:
            pass
    return val or ""


def load_growth_ledger() -> dict:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if os.path.exists(GROWTH_LEDGER_FILE):
        try:
            data = json.load(open(GROWTH_LEDGER_FILE))
            replied_ids = data.get("replied_comment_ids", [])
            last_check = int(data.get("last_viewer_check_epoch", 0) or 0)
            if data.get("date") == today:
                return {
                    "date": today,
                    "viewer_replies_today": int(data.get("viewer_replies_today", 0) or 0),
                    "replied_comment_ids": replied_ids,
                    "last_viewer_check_epoch": last_check,
                    "recent_replies": data.get("recent_replies", [])[-25:],
                }
            return {
                "date": today,
                "viewer_replies_today": 0,
                "replied_comment_ids": replied_ids[-500:],
                "last_viewer_check_epoch": last_check,
                "recent_replies": data.get("recent_replies", [])[-25:],
            }
        except Exception:
            pass
    return {
        "date": today,
        "viewer_replies_today": 0,
        "replied_comment_ids": [],
        "last_viewer_check_epoch": 0,
        "recent_replies": [],
    }


def save_growth_ledger(data: dict):
    with open(GROWTH_LEDGER_FILE, "w") as f:
        json.dump(data, f, indent=2)


def generate_viewer_reply(viewer_comment: str, video_caption: str = "") -> str:
    """Generates a genuine, friendly 5-to-14 word gamer reply to a real viewer's comment, grounded in the actual video caption."""
    if not is_brand_safe_tiktok_comment(viewer_comment):
        return ""

    api_key = _load_gemini_key()
    if api_key:
        try:
            from google import genai
            from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
            client = genai.Client(api_key=api_key, http_options={"timeout": 15000})
            prompt = (
                f"Our gaming TikTok post caption is:\n\"{video_caption[:220]}\"\n\n"
                f"A real viewer commented:\n\"{viewer_comment[:180]}\"\n\n"
                "Write a warm, natural, casual 5-to-14 word reply as the creator:\n"
                "1. If the comment is spam, bot promo, hostile, political, or nonsensical, output ONLY the exact word SKIP.\n"
                "2. Reply directly to what the viewer said in a friendly gamer voice.\n"
                "3. DO NOT pitch YouTube, DO NOT say 'link in bio', DO NOT say 'this game', and DO NOT invent episode numbers.\n"
                "4. NEVER use the word 'walkthrough', semicolons, or em-dashes.\n"
                "Output ONLY the reply text (or SKIP)."
            )
            for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                try:
                    res = guarded_generate_content(
                        client,
                        model=_m,
                        contents=prompt,
                        task="tiktok_reply",
                        thinking_budget=0,
                        max_output_tokens=120,
                    )
                    if res and res.text:
                        reply = (res.text or "").strip().strip('"\'')
                        if reply.upper().startswith("SKIP"):
                            return ""
                        reply = re.sub(r"https?://\S+", "", reply).strip()
                        reply = re.sub(r"#\S+", "", reply).strip()
                        reply = reply.replace("—", " ").replace(";", ",")
                        reply = sanitize_tiktok_text(reply)
                        if any(bw in reply.lower() for bw in AI_BUZZWORDS):
                            continue
                        if not is_brand_safe_tiktok_comment(reply):
                            continue
                        if 6 <= len(reply) <= 120:
                            return reply
                except GeminiBudgetExceeded:
                    break
                except Exception as gm_err:
                    err_s = str(gm_err)
                    if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s or "quota" in err_s.lower():
                        break
                    continue
        except Exception:
            pass

    return ""


def _attach_or_launch_chrome(p, headless: bool = True):
    import subprocess
    cdp_url = ""
    try:
        urllib.request.urlopen("http://127.0.0.1:9224/json", timeout=2)
        cdp_url = "http://127.0.0.1:9224"
    except Exception:
        os.makedirs(PROFILE_DIR, exist_ok=True)
        subprocess.run([
            "open", "-g", "-na", "Google Chrome", "--args",
            f"--user-data-dir={os.path.abspath(PROFILE_DIR)}",
            "--remote-debugging-port=9224",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ])
        for _ in range(8):
            time.sleep(1.0)
            try:
                urllib.request.urlopen("http://127.0.0.1:9224/json", timeout=2)
                cdp_url = "http://127.0.0.1:9224"
                break
            except Exception:
                pass

    if cdp_url:
        browser = p.chromium.connect_over_cdp(cdp_url)
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        return ctx, True

    browser = p.chromium.launch(channel="chrome", headless=headless, args=["--disable-blink-features=AutomationControlled"])
    ctx = browser.new_context(
        storage_state=SESSION_FILE if os.path.exists(SESSION_FILE) else None,
        viewport={"width": 1360, "height": 900},
    )
    return ctx, False


def delete_broken_creator_comments() -> dict:
    """
    One-time / on-demand cleanup utility: scans `https://www.tiktok.com/tiktokstudio/comment`
    and deletes:
    1. Broken self-comments authored by `thesilentgamearchive` (`Creator`) containing 'this game',
       wrong 'Episode X' numbers that mismatch the video's Episode Y, or test strings.
    2. Duplicate/multiple top-level `Creator` self-comments posted on the exact same video!
    """
    if not has_valid_tiktok_session():
        return {"status": "skipped_no_session", "deleted": []}

    from playwright.sync_api import sync_playwright
    deleted = []
    broken_markers = (
        "what part of this game",
        "this this game",
        "episode 1 is live on our youtube",
        "episode 1 is on our youtube",
        "episode 1 on our youtube",
        "episode 1 match on our youtube",
        "episode 1 is up on our youtube",
        "testing 120fps",
    )

    with sync_playwright() as p:
        ctx, is_cdp = _attach_or_launch_chrome(p, headless=True)
        page = ctx.new_page()
        try:
            page.goto("https://www.tiktok.com/tiktokstudio/comment", wait_until="domcontentloaded", timeout=25000)
            time.sleep(4.5)
            for _scroll in range(4):
                page.mouse.wheel(0, 900)
                time.sleep(0.8)
            page.mouse.wheel(0, -3600)
            time.sleep(0.8)

            for _pass in range(20):
                target_info = page.evaluate(
                    """(markers) => {
                        const spans = Array.from(document.querySelectorAll('span, button'));
                        const delBtns = spans.filter(e => e.innerText && e.innerText.trim() === 'Delete' && e.children.length === 0);
                        const seenCreatorVideos = new Set();
                        for (let idx = 0; idx < delBtns.length; idx++) {
                            let cur = delBtns[idx];
                            for (let i = 0; i < 9 && cur.parentElement; i++) {
                                cur = cur.parentElement;
                                const txt = cur.innerText || '';
                                if (txt.includes('Delete') && txt.includes('ago') && (txt.includes('#') || txt.length > 220)) break;
                            }
                            const rowTxt = (cur.innerText || '').trim();
                            const lines = rowTxt.split('\\n').map(s => s.trim()).filter(Boolean);
                            const low = rowTxt.toLowerCase();
                            const isCreator = low.includes('thesilentgamearchive') && low.includes('creator');
                            if (!isCreator) continue;

                            const delLineIdx = lines.lastIndexOf('Delete');
                            const commentPart = delLineIdx > 0 ? lines.slice(0, delLineIdx).join(' ') : rowTxt;
                            const videoPart = delLineIdx >= 0 ? lines.slice(delLineIdx + 1).join(' ') : '';
                            const vidKey = videoPart.slice(0, 80).toLowerCase();

                            // Check mismatched Episode numbers between Creator comment and Video caption
                            const cEp = commentPart.match(/Episode\\s+(\\d+)/i);
                            const vEp = videoPart.match(/Episode\\s+(\\d+)/i) || videoPart.match(/Part\\s+(\\d+)/i);
                            const epMismatch = Boolean(cEp && vEp && cEp[1] !== vEp[1]);

                            // Check duplicate Creator self-comments on the exact same video
                            let isDupCreatorOnSameVideo = false;
                            if (vidKey && vidKey.length >= 20) {
                                if (seenCreatorVideos.has(vidKey)) {
                                    isDupCreatorOnSameVideo = true;
                                } else {
                                    seenCreatorVideos.add(vidKey);
                                }
                            }

                            if (markers.some(m => commentPart.toLowerCase().includes(m)) || epMismatch || isDupCreatorOnSameVideo) {
                                delBtns[idx].scrollIntoView({block: 'center'});
                                delBtns[idx].click();
                                return rowTxt.replace(/\\n+/g, ' | ').slice(0, 220);
                            }
                        }
                        return null;
                    }""",
                    list(broken_markers),
                )
                if not target_info:
                    break
                time.sleep(1.2)
                page.evaluate(
                    """() => {
                        const modals = Array.from(document.querySelectorAll('[role="dialog"] button, .TUXModal-overlay button, div[data-floating-ui-portal] button, button'));
                        for (const b of modals) {
                            const t = (b.innerText || '').trim();
                            if ((t === 'Delete' || t === 'Confirm') && b.offsetParent !== null) {
                                b.click();
                                return true;
                            }
                        }
                        return false;
                    }"""
                )
                deleted.append(target_info)
                time.sleep(2.0)
        finally:
            try:
                page.close()
            except Exception:
                pass
            if not is_cdp:
                try:
                    ctx.close()
                except Exception:
                    pass

    return {"status": "cleaned", "deleted_count": len(deleted), "deleted": deleted}


def check_and_reply_tiktok_viewer_comments(headless: bool = True, force: bool = False) -> dict:
    """
    Checks `https://www.tiktok.com/tiktokstudio/comment` for real viewer comments (never our own Creator comments)
    and replies naturally to at most 2 new viewer comments per cycle.
    Outbound hashtag browsing / auto-commenting is 100% disabled.
    """
    if not has_valid_tiktok_session():
        return {"status": "skipped_no_session"}

    ledger = load_growth_ledger()
    now_ep = int(time.time())
    if not force and (now_ep - int(ledger.get("last_viewer_check_epoch", 0)) < MIN_CHECK_INTERVAL_SEC):
        return {
            "status": "interval_guard_skip",
            "next_check_in_min": round((MIN_CHECK_INTERVAL_SEC - (now_ep - int(ledger.get("last_viewer_check_epoch", 0)))) / 60, 1),
        }

    if ledger["viewer_replies_today"] >= MAX_DAILY_VIEWER_REPLIES:
        return {"status": "daily_viewer_reply_cap_reached", "replies_today": ledger["viewer_replies_today"]}

    ledger["last_viewer_check_epoch"] = now_ep
    save_growth_ledger(ledger)

    from playwright.sync_api import sync_playwright
    replied_this_cycle = []

    with sync_playwright() as p:
        ctx, is_cdp = _attach_or_launch_chrome(p, headless=headless)
        page = ctx.new_page()
        page.set_default_timeout(6000)
        try:
            page.goto("https://www.tiktok.com/tiktokstudio/comment", wait_until="domcontentloaded", timeout=25000)
            time.sleep(4.0)
            for _sc in range(4):
                page.mouse.wheel(0, 850)
                time.sleep(0.6)
            page.mouse.wheel(0, -3400)
            time.sleep(0.5)

            candidates = page.evaluate(
                """() => {
                    const spans = Array.from(document.querySelectorAll('span, button'));
                    const replyBtns = spans.filter(e => e.innerText && e.innerText.trim() === 'Reply' && e.children.length === 0);
                    const out = [];
                    for (let idx = 0; idx < replyBtns.length && out.length < 10; idx++) {
                        let row = replyBtns[idx];
                        for (let i = 0; i < 6 && row.parentElement; i++) {
                            row = row.parentElement;
                            const t = row.innerText || '';
                            if (t.includes('Delete') && t.includes('ago')) break;
                        }
                        const outer = row.parentElement ? (row.parentElement.innerText || '') : '';
                        const lines = (row.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
                        const author = lines[0] || '';
                        const isCreator = author.toLowerCase() === 'thesilentgamearchive' || lines.includes('Creator');
                        if (!isCreator && lines.length >= 4) {
                            out.push({
                                index: idx,
                                author: author,
                                lines: lines,
                                videoContext: outer.slice(0, 360)
                            });
                        }
                    }
                    return out;
                }"""
            )

            for cand in (candidates or []):
                if len(replied_this_cycle) >= MAX_REPLIES_PER_CYCLE:
                    break
                if ledger["viewer_replies_today"] >= MAX_DAILY_VIEWER_REPLIES:
                    break

                author = cand.get("author", "")
                lines = cand.get("lines", [])
                # Extract comment body (between '<time> ago' and like count / 'Reply')
                ago_idx = next((i for i, ln in enumerate(lines) if ln.endswith("ago") or re.match(r"^\d+-\d+$", ln)), 1)
                rep_idx = next((i for i, ln in enumerate(lines) if ln == "Reply"), len(lines))
                body_lines = [ln for ln in lines[ago_idx + 1:rep_idx] if not ln.isdigit() and ln != "·"]
                comment_body = " ".join(body_lines).strip()
                if not comment_body or not is_brand_safe_tiktok_comment(comment_body):
                    continue

                sig = f"{author}:{comment_body[:60]}"
                if sig in ledger["replied_comment_ids"]:
                    continue

                reply_txt = generate_viewer_reply(comment_body, cand.get("videoContext", ""))
                if not reply_txt:
                    ledger["replied_comment_ids"].append(sig)
                    save_growth_ledger(ledger)
                    continue

                clicked = page.evaluate(
                    """(targetIdx) => {
                        const spans = Array.from(document.querySelectorAll('span, button'));
                        const replyBtns = spans.filter(e => e.innerText && e.innerText.trim() === 'Reply' && e.children.length === 0);
                        if (replyBtns[targetIdx]) {
                            replyBtns[targetIdx].scrollIntoView({block: 'center'});
                            replyBtns[targetIdx].click();
                            return true;
                        }
                        return false;
                    }""",
                    cand["index"],
                )
                if not clicked:
                    continue
                time.sleep(1.0)
                inp = page.locator('div[contenteditable="true"], textarea, input[placeholder*="Reply" i]').first
                if inp.is_visible(timeout=2500):
                    inp.click(force=True)
                    time.sleep(0.4)
                    page.keyboard.insert_text(reply_txt)
                    time.sleep(0.6)
                    send_btn = page.locator('button:has-text("Post"), button:has-text("Send"), button:has-text("Reply")').last
                    if send_btn.is_visible(timeout=2000):
                        send_btn.click(force=True)
                        time.sleep(2.0)
                        ledger["replied_comment_ids"].append(sig)
                        ledger["viewer_replies_today"] += 1
                        ledger["recent_replies"].append({
                            "viewer": author,
                            "comment": comment_body[:100],
                            "reply": reply_txt,
                            "ts": datetime.now(timezone.utc).isoformat(),
                        })
                        replied_this_cycle.append({"viewer": author, "reply": reply_txt})
                        save_growth_ledger(ledger)
        except Exception as e:
            return {"status": "error", "error": str(e)}
        finally:
            try:
                page.close()
            except Exception:
                pass
            if not is_cdp:
                try:
                    ctx.close()
                except Exception:
                    pass

    return {
        "status": "checked_studio_comments",
        "viewer_replies_posted": len(replied_this_cycle),
        "replies": replied_this_cycle,
        "replies_today": ledger["viewer_replies_today"],
    }


# Backwards-compatible alias (outbound bot disabled; runs Studio viewer-comment check only)
def run_tiktok_engagement_cycle(headless: bool = True, video_title: str = "", max_clips: int = 0) -> dict:
    return check_and_reply_tiktok_viewer_comments(headless=headless, force=False)


run_tiktok_engagement_burst = run_tiktok_engagement_cycle


if __name__ == "__main__":
    if "--cleanup-broken-comments" in sys.argv:
        print(json.dumps(delete_broken_creator_comments(), indent=2))
    else:
        print(json.dumps(check_and_reply_tiktok_viewer_comments(headless=("--visible" not in sys.argv), force=("--force" in sys.argv)), indent=2))
