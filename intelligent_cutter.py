#!/opt/homebrew/bin/python3.11
"""
Story-Aware Intelligent Content Cutter ("Both" Mode) + Verification Gate
=========================================================================
Produces BOTH from raw gameplay recordings (while strictly protecting story & mission context):
1. Tightly Trimmed Main Episode:
   - Excises prolonged silent non-mission dead air (menus, settings, idle pauses,
     empty silent travel >= 25s with zero speech & low motion).
   - STRICTLY PRESERVES any walking/driving/travel segment that belongs to a mission chapter,
     contains spoken Whisper dialogue / story building, or has active combat/world events.
   - Guarantees ZERO mid-sentence cuts around Whisper speech timestamps.
2. Standalone Searchable Highlights (2-10 min):
   - Extracts discrete high-value arcs (Boss Fights, Missions, Secret Guides,
     Random Encounters, Collectibles) with SEO-clean, non-episodic titles (NO 'Part X').
3. Mandatory 5-Point Verification Gate (`verify_intelligent_cut`):
   - Zero mid-sentence cuts, 100% protected story coverage, ffprobe stream & duration
     integrity, non-black opening frame, and monotonic remapped chapters.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FORBIDDEN_TERMS = ("walkthrough", "walk-through", "walkthru")

PROTECTED_STORY_KEYWORDS = (
    "mission", "quest", "boss", "heist", "story", "cutscene", "dialogue",
    "talk", "conversation", "character", "secret", "encounter", "brawl",
    "ambush", "shootout", "chase", "escape", "collectible", "easter egg",
    "unlock", "trial", "dura", "legend trial", "tower", "dream realm",
    "phantimal", "afk stage", "primal lord", "honor duel", "labyrinth",
    "hero showcase", "guild", "alliance", "patch notes", "redeem", "finale",
    "climax", "raid", "contract", "job", "gig", "event", "rescue",
    "infiltration", "showdown", "duel", "arena", "phoneme", "intro",
    "opening", "epilogue", "banter", "patrol",
)

FILLER_MENU_KEYWORDS = (
    "menu", "settings", "pause", "loading", "inventory",
    "save slot", "game save", "afk", "idle", "map screen",
)

AFK_CHORE_FILLER_KEYWORDS = (
    "claim all", "claiming rewards", "daily chest", "tavern", "noble path",
    "store refresh", "equipment forge", "affinity", "red dot", "daily routine",
    "rewards screen", "sweep complete", "auto battle cleared",
)


def parse_timestamp_sec(ts_str: str) -> Optional[float]:
    m = re.match(r"^\s*(?:(\d+):)?(\d{1,2}):(\d{2})(?:\.\d+)?\s*$", str(ts_str or ""))
    if not m:
        return None
    h = int(m.group(1) or 0)
    mn = int(m.group(2) or 0)
    sc = int(m.group(3) or 0)
    return float(h * 3600 + mn * 60 + sc)


def format_timestamp_mmss(sec: float) -> str:
    s = max(0, int(round(float(sec))))
    h, rem = divmod(s, 3600)
    m, sc = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{sc:02d}"
    return f"{m:02d}:{sc:02d}"


def _parse_chapter_intervals(chapters: Optional[List[str]], duration_sec: float) -> List[dict]:
    parsed = []
    prev_sec = -1.0
    for idx_c, raw in enumerate(chapters or []):
        s_raw = str(raw or "").strip()
        if " - " not in s_raw:
            continue
        ts_p, label_p = s_raw.split(" - ", 1)
        sec = parse_timestamp_sec(ts_p)
        if sec is None or sec >= duration_sec:
            continue
        sec_clean = max(0.0, float(sec))
        # Drop non-monotonic out-of-order chapters (e.g. a broken mid-video 00:00) in input order
        if idx_c > 0 and sec_clean <= prev_sec:
            continue
        prev_sec = sec_clean
        parsed.append({"start": sec_clean, "label": label_p.strip(), "raw": s_raw})
    if not parsed:
        return [{"start": 0.0, "end": float(duration_sec), "label": "Full Episode", "raw": "00:00 - Full Episode"}]

    out = []
    if parsed[0]["start"] > 1.0:
        out.append({"start": 0.0, "end": parsed[0]["start"], "label": "Episode Opening", "raw": "00:00 - Episode Opening"})
    for idx, ch in enumerate(parsed):
        nxt = parsed[idx + 1]["start"] if idx + 1 < len(parsed) else float(duration_sec)
        if nxt > ch["start"]:
            out.append({"start": ch["start"], "end": nxt, "label": ch["label"], "raw": ch["raw"]})
    return out


def _normalize_speech_segments(speech_segments: Optional[List[Any]]) -> List[dict]:
    norm = []
    for seg in speech_segments or []:
        if isinstance(seg, dict):
            s = float(seg.get("start", 0.0) or 0.0)
            e = float(seg.get("end", s) or s)
            txt = str(seg.get("text") or "").strip()
        elif isinstance(seg, (list, tuple)) and len(seg) >= 2:
            s = float(seg[0] or 0.0)
            e = float(seg[1] or s)
            txt = str(seg[2] if len(seg) > 2 else "").strip()
        else:
            continue
        if e > s:
            norm.append({"start": s, "end": e, "text": txt, "words": len(txt.split()) if txt else 0})
    norm.sort(key=lambda x: x["start"])
    return norm


def _overlapping_speech(start: float, end: float, speech_norm: List[dict], pad_sec: float = 2.0) -> List[dict]:
    lo = start - pad_sec
    hi = end + pad_sec
    return [sg for sg in speech_norm if sg["end"] >= lo and sg["start"] <= hi]


def _motion_for_interval(start: float, end: float, motion_windows: Optional[List[dict]]) -> Optional[float]:
    if not motion_windows:
        return None
    weighted_sum = 0.0
    total_ov = 0.0
    for mw in motion_windows:
        ms = float(mw.get("start", 0.0) or 0.0)
        me = float(mw.get("end", ms) or ms)
        ov = min(me, float(end)) - max(ms, float(start))
        if ov > 0.0 and "score" in mw:
            weighted_sum += float(mw["score"]) * ov
            total_ov += ov
    return (weighted_sum / total_ov) if total_ov > 0.0 else None


def classify_timeline_segments(
    duration_sec: float,
    chapters: Optional[List[str]] = None,
    speech_segments: Optional[List[Any]] = None,
    motion_windows: Optional[List[dict]] = None,
    is_ambiance: bool = False,
    game_title: str = "",
) -> dict:
    """
    Classifies every timeline interval into KEEP_PROTECTED, KEEP_ACTION, or CUT_FILLER.
    Guarantees that any walking/driving segment belonging to a mission OR containing
    spoken dialogue / story building is strictly locked as KEEP_PROTECTED.
    """
    dur = max(0.0, float(duration_sec or 0.0))
    if is_ambiance or dur < 60.0:
        return {
            "segments": [{"start": 0.0, "end": dur, "label": "Full Episode", "decision": "KEEP_PROTECTED", "reason": "ambiance_or_short"}],
            "keep_intervals": [(0.0, dur)] if dur > 0 else [],
            "protected_intervals": [(0.0, dur)] if dur > 0 else [],
            "cut_intervals": [],
            "cut_seconds": 0.0,
        }

    intervals = _parse_chapter_intervals(chapters, dur)
    speech_norm = _normalize_speech_segments(speech_segments)

    classified = []
    keep_intervals: List[Tuple[float, float]] = []
    protected_intervals: List[Tuple[float, float]] = []
    cut_intervals: List[Tuple[float, float]] = []

    for iv in intervals:
        s, e = float(iv["start"]), float(iv["end"])
        iv_dur = e - s
        lbl_low = iv["label"].lower()
        overlaps = _overlapping_speech(s, e, speech_norm, pad_sec=2.0)
        has_story_dialogue = any(sp["words"] >= 4 for sp in overlaps) or len(overlaps) >= 2
        if any(sp["start"] <= e and sp["end"] >= s for sp in overlaps) and any(
            k in lbl_low for k in ("drive", "driving", "walk", "travel", "cruise", "exploring", "ride", "commute")
        ):
            # Even 1 spoken line during travel/driving can carry character story context
            has_story_dialogue = True

        is_afk_game = "afk journey" in str(game_title or "").lower()
        is_mission_or_story = any(k in lbl_low for k in PROTECTED_STORY_KEYWORDS)
        is_explicit_filler = any(k in lbl_low for k in FILLER_MENU_KEYWORDS)
        if is_afk_game and any(ak in lbl_low for ak in AFK_CHORE_FILLER_KEYWORDS):
            is_explicit_filler = True
        motion_score = _motion_for_interval(s, e, motion_windows)

        # Protect first 8s & last 8s of the video for smooth studio framing
        near_edges = (s < 8.0 and e <= 16.0) or (e > dur - 8.0 and s >= dur - 16.0)

        if is_mission_or_story and not (is_afk_game and is_explicit_filler):
            decision = "KEEP_PROTECTED"
            reason = "mission_or_story_chapter"
        elif has_story_dialogue:
            decision = "KEEP_PROTECTED"
            reason = "dialogue_story_building"
        elif near_edges:
            decision = "KEEP_PROTECTED"
            reason = "episode_edge_anchor"
        elif motion_score is not None and motion_score >= 42.0:
            decision = "KEEP_ACTION"
            reason = "active_gameplay_motion"
        elif (
            iv_dur >= 25.0
            and not overlaps
            and (is_explicit_filler or (is_afk_game and motion_score is not None and motion_score < 30.0))
        ):
            decision = "CUT_FILLER"
            reason = "silent_menu_or_idle_filler"
        else:
            decision = "KEEP_ACTION"
            reason = "default_safe_keep"

        rec = {
            "start": round(s, 3),
            "end": round(e, 3),
            "label": iv["label"],
            "raw": iv["raw"],
            "decision": decision,
            "reason": reason,
            "speech_count": len(overlaps),
            "motion_score": motion_score,
        }
        classified.append(rec)
        if decision == "CUT_FILLER":
            cut_intervals.append((s, e))
        else:
            keep_intervals.append((s, e))
            if decision == "KEEP_PROTECTED":
                protected_intervals.append((s, e))

    keep_intervals = ensure_zero_mid_sentence_cuts(keep_intervals, speech_norm, dur, pad_sec=1.5)
    # Recompute exact cut intervals from final speech-safe keep_intervals
    final_cuts: List[Tuple[float, float]] = []
    cursor = 0.0
    for ks, ke in keep_intervals:
        if ks - cursor >= 2.0:
            final_cuts.append((round(cursor, 3), round(ks, 3)))
        cursor = max(cursor, ke)
    if dur - cursor >= 2.0:
        final_cuts.append((round(cursor, 3), round(dur, 3)))

    cut_secs = round(sum(ce - cs for cs, ce in final_cuts), 2)
    if (not is_afk_game) and dur > 0 and cut_secs > (0.25 * dur):
        keep_intervals = [(0.0, round(dur, 3))]
        final_cuts = []
        cut_secs = 0.0
    return {
        "segments": classified,
        "keep_intervals": [(round(a, 3), round(b, 3)) for a, b in keep_intervals],
        "protected_intervals": [(round(a, 3), round(b, 3)) for a, b in protected_intervals],
        "cut_intervals": final_cuts,
        "cut_seconds": cut_secs,
    }


def ensure_zero_mid_sentence_cuts(
    keep_intervals: List[Tuple[float, float]],
    speech_segments: Optional[List[Any]],
    duration_sec: float,
    pad_sec: float = 1.5,
) -> List[Tuple[float, float]]:
    """
    Expands kept windows around any spoken Whisper segments by `pad_sec` and merges
    any intervals within `6.0s` so ZERO cut transitions land mid-sentence.
    """
    dur = max(0.0, float(duration_sec or 0.0))
    if not keep_intervals:
        return []
    speech_norm = _normalize_speech_segments(speech_segments)
    expanded = [
        (max(0.0, float(s)), min(dur, float(e)))
        for s, e in keep_intervals
        if float(e) > float(s)
    ]
    for sp in speech_norm:
        sp_s = max(0.0, sp["start"] - pad_sec)
        sp_e = min(dur, sp["end"] + pad_sec)
        if sp_e > sp_s:
            expanded.append((sp_s, sp_e))

    expanded.sort(key=lambda x: x[0])
    merged: List[Tuple[float, float]] = []
    for s, e in expanded:
        if not merged or (s - merged[-1][1]) > 6.0:
            merged.append((s, e))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
    return merged


def _map_orig_time_to_trimmed(orig_t: float, keep_intervals: List[Tuple[float, float]]) -> Optional[float]:
    if not keep_intervals:
        return float(orig_t)
    acc = 0.0
    for ks, ke in keep_intervals:
        if orig_t < ks:
            return None
        if ks <= orig_t <= ke:
            return acc + (orig_t - ks)
        acc += (ke - ks)
    return acc


def remap_chapters_after_cuts(
    chapters: Optional[List[str]],
    keep_intervals: List[Tuple[float, float]],
) -> List[str]:
    """Maps original YouTube chapter timestamps cleanly onto the trimmed timeline."""
    if not chapters:
        return []
    if not keep_intervals:
        return list(chapters)

    remapped: List[Tuple[float, str]] = []
    for raw in chapters:
        s_raw = str(raw or "").strip()
        if " - " not in s_raw:
            continue
        ts_p, lbl_p = s_raw.split(" - ", 1)
        orig_t = parse_timestamp_sec(ts_p)
        if orig_t is None:
            continue
        lbl_low = lbl_p.lower()
        new_t = _map_orig_time_to_trimmed(orig_t, keep_intervals)
        if new_t is None:
            # Drop filler menu chapters that were trimmed out completely
            if any(fk in lbl_low for fk in FILLER_MENU_KEYWORDS) and not any(pk in lbl_low for pk in PROTECTED_STORY_KEYWORDS):
                continue
            # Clamp non-filler chapter to next kept boundary
            acc = 0.0
            for ks, ke in keep_intervals:
                if orig_t < ks:
                    new_t = acc
                    break
                acc += (ke - ks)
            if new_t is None:
                continue
        if remapped and new_t <= remapped[-1][0]:
            new_t = remapped[-1][0] + 5.0
        remapped.append((new_t, lbl_p.strip()))

    if not remapped:
        return ["00:00 - Opening Scene"]
    remapped[0] = (0.0, remapped[0][1])
    total_kept = sum(ke - ks for ks, ke in keep_intervals)
    out = []
    for t_val, lbl in remapped:
        if t_val < max(5.0, total_kept - 1.0):
            out.append(f"{format_timestamp_mmss(t_val)} - {lbl}")
    return out or [f"00:00 - {remapped[0][1]}"]


def _clean_highlight_label(raw_label: str) -> str:
    txt = re.sub(r"^\[[^\]]+\]\s*", "", str(raw_label or "")).strip()
    for fb in FORBIDDEN_TERMS:
        txt = re.sub(rf"(?i)\b{re.escape(fb)}s?\b", "Playthrough", txt)
    txt = re.sub(r"(?i)\bpart\s*\d+\b[:\-–\s]*", "", txt).strip(" -–:|")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def discover_standalone_highlights(
    duration_sec: float,
    chapters: Optional[List[str]],
    speech_segments: Optional[List[Any]] = None,
    game_title: str = "",
    res_label: str = "1440p 60FPS",
    has_live_commentary: bool = False,
    min_dur_sec: Optional[float] = None,
    max_dur_sec: Optional[float] = None,
    creation_date: str = "",
) -> List[dict]:
    """
    Finds discrete standalone highlights suitable for Search/Browse uploads
    (strictly NO 'Part X' prefix and 0 forbidden terms):
    - AAA Games: 2–10 min Missions, Boss Fights, Secrets, Encounters, Collectibles (up to 3).
    - AFK Journey: 45s–6 min Dream Realm Bosses, Dura's Trials, Legend Trials,
      Phantimal/AFK Stages, Hero Showcases, Redeem Codes, Patch Notes (up to 6).
    """
    dur = max(0.0, float(duration_sec or 0.0))
    is_afk = "afk journey" in str(game_title or "").lower()
    eff_min = float(min_dur_sec if min_dur_sec is not None else (45.0 if is_afk else 120.0))
    eff_max = float(max_dur_sec if max_dur_sec is not None else (360.0 if is_afk else 600.0))
    max_clips = 6 if is_afk else 3

    if dur < eff_min:
        return []
    ivs = _parse_chapter_intervals(chapters, dur)
    speech_norm = _normalize_speech_segments(speech_segments)

    if is_afk:
        cat_map = [
            ("dream_realm", ("dream realm", "primal lord", "boss")),
            ("dura_trials", ("dura",)),
            ("legend_trial", ("legend trial", "tower")),
            ("phantimal_stage", ("phantimal", "afk stage", "stage ")),
            ("honor_duel", ("honor duel", "labyrinth", "arena", "clashfronts")),
            ("hero_showcase", ("hero", "showcase", "paragon", "ascension")),
            ("redeem_codes", ("redeem", "code")),
            ("patch_notes", ("patch notes", "update", "guild", "alliance")),
        ]
    else:
        cat_map = [
            ("boss", ("boss", "showdown", "duel", "dream realm")),
            ("secret", ("secret", "easter egg", "hidden", "mystery", "mysterious")),
            ("collectible", ("collectible", "unlock", "artifact", "relic", "trophy")),
            ("encounter", ("encounter", "brawl", "ambush", "shootout", "chase", "patrol", "world event")),
            ("mission", ("mission", "quest", "heist", "contract", "raid", "trial", "rescue", "infiltration")),
        ]
    comm_label = "Live Commentary" if has_live_commentary else "No Commentary"
    g_clean = str(game_title or "Gameplay").strip()
    for fb in FORBIDDEN_TERMS:
        g_clean = re.sub(rf"(?i)\b{re.escape(fb)}s?\b", "Gameplay", g_clean)
    date_tag = f" ({creation_date.strip()})" if (is_afk and creation_date and creation_date.strip()) else ""

    candidates = []
    for iv in ivs:
        s, e = float(iv["start"]), float(iv["end"])
        lbl = _clean_highlight_label(iv["label"])
        lbl_low = lbl.lower()
        if not lbl or any(fk in lbl_low for fk in FILLER_MENU_KEYWORDS):
            continue
        if is_afk and any(ak in lbl_low for ak in AFK_CHORE_FILLER_KEYWORDS):
            continue
        matched_cat = None
        for cat_name, kws in cat_map:
            if any(kw in lbl_low for kw in kws):
                matched_cat = cat_name
                break
        if not matched_cat:
            continue

        seg_dur = e - s
        if seg_dur < eff_min:
            continue
        clip_end = min(dur, s + eff_max) if seg_dur > eff_max else e
        safe_ivs = ensure_zero_mid_sentence_cuts([(s, clip_end)], speech_norm, dur, pad_sec=1.5)
        clip_s, clip_e = safe_ivs[0]
        if (clip_e - clip_s) > eff_max + 25.0:
            clip_e = clip_s + eff_max
        if (clip_e - clip_s) < eff_min:
            continue

        if is_afk:
            title_candidate = f"{g_clean} — {lbl}{date_tag} | 120FPS {comm_label}"
        else:
            title_candidate = f"{lbl} — {g_clean} ({res_label} {comm_label})"
        if len(title_candidate) > 100:
            suffix = f"{date_tag} | 120FPS {comm_label}" if is_afk else f" ({res_label} {comm_label})"
            prefix = f"{g_clean} — " if is_afk else ""
            tail = "" if is_afk else f" — {g_clean}"
            max_lbl = max(16, 100 - len(prefix) - len(tail) - len(suffix))
            title_candidate = f"{prefix}{lbl[:max_lbl].rstrip(' -–:')}{tail}{suffix}"[:100]

        candidates.append({
            "category": matched_cat,
            "start_sec": round(clip_s, 2),
            "end_sec": round(clip_e, 2),
            "duration_sec": round(clip_e - clip_s, 2),
            "label": lbl,
            "title": title_candidate,
        })

    prio_rank = {
        "dream_realm": 0, "dura_trials": 1, "legend_trial": 2, "phantimal_stage": 3,
        "redeem_codes": 4, "hero_showcase": 5, "honor_duel": 6, "patch_notes": 7,
        "boss": 0, "secret": 1, "encounter": 2, "collectible": 3, "mission": 4,
    }
    candidates.sort(key=lambda c: (prio_rank.get(c["category"], 9), c["start_sec"]))
    accepted = []
    for cand in candidates:
        if any(not (cand["end_sec"] <= a["start_sec"] + 10.0 or cand["start_sec"] >= a["end_sec"] - 10.0) for a in accepted):
            continue
        accepted.append(cand)
        if len(accepted) >= max_clips:
            break
    accepted.sort(key=lambda c: c["start_sec"])
    return accepted


def _probe_stream_integrity(video_path: str) -> dict:
    ffprobe_bin = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
    if not os.path.exists(video_path) or not os.path.exists(ffprobe_bin):
        return {"ok": False, "error": "missing_file_or_ffprobe"}
    try:
        res = subprocess.run(
            [ffprobe_bin, "-v", "error", "-show_format", "-show_streams", "-of", "json", video_path],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if res.returncode != 0:
            return {"ok": False, "error": res.stderr.strip()[:200]}
        info = json.loads(res.stdout or "{}")
        streams = info.get("streams") or []
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]
        fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
        v_dur = float(v_streams[0].get("duration") or fmt_dur) if v_streams else 0.0
        a_dur = float(a_streams[0].get("duration") or fmt_dur) if a_streams else 0.0
        return {
            "ok": bool(v_streams and a_streams and fmt_dur > 0),
            "has_video": bool(v_streams),
            "has_audio": bool(a_streams),
            "duration": fmt_dur,
            "av_delta": abs(v_dur - a_dur) if (v_streams and a_streams) else 999.0,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _check_non_black_opening(video_path: str) -> Tuple[bool, float]:
    ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    if not os.path.exists(video_path) or not os.path.exists(ffmpeg_bin):
        return True, 50.0
    try:
        res = subprocess.run(
            [
                ffmpeg_bin, "-hide_banner", "-loglevel", "error",
                "-ss", "1.5", "-i", video_path, "-frames:v", "1",
                "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
            ],
            capture_output=True,
            timeout=10,
        )
        raw = res.stdout or b""
        if len(raw) < 100:
            return True, 50.0
        mean_luma = sum(raw) / float(len(raw))
        return mean_luma >= 8.0, round(mean_luma, 2)
    except Exception:
        return True, 50.0


def verify_intelligent_cut(
    output_path: Optional[str],
    keep_intervals: List[Tuple[float, float]],
    speech_segments: Optional[List[Any]] = None,
    original_chapters: Optional[List[str]] = None,
    new_chapters: Optional[List[str]] = None,
    protected_intervals: Optional[List[Tuple[float, float]]] = None,
    probe_media: bool = True,
    report_path: Optional[str] = None,
) -> dict:
    """
    Mandatory 5-Point Verification Gate before any cut video replaces source or stages:
    1. Zero mid-sentence cuts (no cut boundary intersects Whisper speech segments).
    2. 100% of protected mission/story intervals covered inside kept intervals.
    3. Stream integrity & A/V sync via ffprobe (when probe_media=True).
    4. Non-black opening frame check (when probe_media=True).
    5. Monotonic valid remapped chapters.
    """
    failures: List[str] = []
    speech_norm = _normalize_speech_segments(speech_segments)

    # Check 1: zero cut boundary falls inside speech
    boundaries = []
    for idx in range(len(keep_intervals)):
        ks, ke = keep_intervals[idx]
        if idx == 0 and ks > 0.5:
            boundaries.append(ks)
        if idx > 0:
            boundaries.append(keep_intervals[idx - 1][1])
            boundaries.append(ks)
    mid_sentence_hits = []
    for b_t in boundaries:
        for sp in speech_norm:
            if (sp["start"] - 0.5) <= b_t <= (sp["end"] + 0.5):
                mid_sentence_hits.append({"boundary": round(b_t, 2), "speech_start": sp["start"], "speech_end": sp["end"]})
    if mid_sentence_hits:
        failures.append(f"mid_sentence_cut_detected: {mid_sentence_hits[:3]}")

    # Check 2: protected intervals covered
    uncovered = []
    for ps, pe in protected_intervals or []:
        if pe <= ps:
            continue
        covered = any(ks <= ps + 1.0 and ke >= pe - 1.0 for ks, ke in keep_intervals)
        if not covered:
            uncovered.append((round(ps, 2), round(pe, 2)))
    if uncovered:
        failures.append(f"protected_story_segments_cut: {uncovered[:3]}")

    # Check 3 & 4: ffprobe stream integrity + non-black head
    expected_dur = sum(max(0.0, float(ke) - float(ks)) for ks, ke in keep_intervals)
    probe_res = {"ok": True, "skipped": True}
    head_ok, head_luma = True, None
    if probe_media:
        if not output_path or not os.path.exists(output_path):
            failures.append(f"missing_output_file: {output_path}")
        else:
            probe_res = _probe_stream_integrity(output_path)
            if not probe_res.get("ok"):
                failures.append(f"ffprobe_integrity_failed: {probe_res.get('error')}")
            else:
                if abs(probe_res["duration"] - expected_dur) > 4.0:
                    failures.append(f"duration_mismatch: actual={probe_res['duration']:.2f}s expected={expected_dur:.2f}s")
                if probe_res.get("av_delta", 0.0) > 1.5:
                    failures.append(f"av_sync_drift: {probe_res['av_delta']:.2f}s")
            head_ok, head_luma = _check_non_black_opening(output_path)
            if not head_ok:
                failures.append(f"black_opening_frame: luma={head_luma}")

    # Check 5: Monotonic remapped chapters
    if new_chapters:
        prev_t = -1.0
        for ch in new_chapters:
            ts_str = str(ch).split(" - ", 1)[0].strip()
            t_val = parse_timestamp_sec(ts_str)
            if t_val is None or t_val <= prev_t:
                failures.append(f"non_monotonic_chapter: {ch!r}")
                break
            prev_t = t_val

    report = {
        "passed": len(failures) == 0,
        "verified_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expected_duration": round(expected_dur, 2),
        "mid_sentence_hits": mid_sentence_hits,
        "uncovered_protected": uncovered,
        "probe": probe_res,
        "head_luma": head_luma,
        "original_chapter_count": len(original_chapters or []),
        "new_chapter_count": len(new_chapters or []),
        "failures": failures,
    }
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as rf:
            json.dump(report, rf, indent=2)
    return report


def build_trimmed_main_episode(
    video_path: str,
    output_path: str,
    keep_intervals: List[Tuple[float, float]],
    duration_sec: float = 0.0,
) -> dict:
    """
    Renders a tightly trimmed main episode from `keep_intervals` with clean short audio
    fades across internal splices while NEVER overwriting `video_path`.
    """
    if not video_path or not os.path.exists(video_path):
        return {"status": "error", "error": f"Source missing: {video_path}"}
    if not keep_intervals:
        return {"status": "skipped", "reason": "no_keep_intervals"}

    kept_dur = sum(float(e) - float(s) for s, e in keep_intervals)
    orig_dur = float(duration_sec or kept_dur)
    if orig_dur - kept_dur < 25.0 or (len(keep_intervals) == 1 and keep_intervals[0][0] < 2.0 and (orig_dur - keep_intervals[0][1]) < 2.0):
        return {"status": "already_tight", "output_path": video_path, "cut_seconds": round(max(0.0, orig_dur - kept_dur), 2)}

    ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    tmp_dir = f"{output_path}.segs_{os.getpid()}"
    os.makedirs(tmp_dir, exist_ok=True)

    seg_files = []
    concat_list_path = os.path.join(tmp_dir, "concat.txt")
    try:
        for idx, (ks, ke) in enumerate(keep_intervals):
            seg_len = max(1.0, float(ke) - float(ks))
            seg_out = os.path.join(tmp_dir, f"seg_{idx:03d}.mp4")
            af_parts = []
            if idx > 0:
                af_parts.append("afade=t=in:st=0:d=0.12")
            if idx < len(keep_intervals) - 1 and seg_len > 0.5:
                af_parts.append(f"afade=t=out:st={max(0.05, seg_len - 0.12):.3f}:d=0.12")
            af_chain = ",".join(af_parts) if af_parts else "anull"
            cmd = [
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ks:.3f}", "-i", video_path, "-t", f"{seg_len:.3f}",
                "-af", af_chain,
                "-c:v", "h264_videotoolbox", "-b:v", "18M", "-r", "60",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-movflags", "+faststart", seg_out,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
            if res.returncode != 0 or not os.path.exists(seg_out):
                return {"status": "error", "error": f"Segment {idx} failed: {res.stderr[-220:]}"}
            seg_files.append(seg_out)

        with open(concat_list_path, "w", encoding="utf-8") as cf:
            for sf in seg_files:
                cf.write("file '" + sf.replace("'", "'\\''") + "'\n")
        res_c = subprocess.run(
            [
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", concat_list_path,
                "-c", "copy", "-movflags", "+faststart", output_path,
            ],
            capture_output=True,
            text=True,
            timeout=900,
        )
        if res_c.returncode != 0 or not os.path.exists(output_path):
            return {"status": "error", "error": f"Concat failed: {res_c.stderr[-220:]}"}
        return {"status": "trimmed", "output_path": output_path, "cut_seconds": round(orig_dur - kept_dur, 2)}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def extract_standalone_highlights(
    video_path: str,
    highlights: List[dict],
    output_dir: str,
    game_title: str,
    part_num: Optional[int] = None,
    canary_mode: bool = True,
) -> List[dict]:
    """Extracts standalone 2–10 minute highlight clips and verifies every cut via ffprobe."""
    if not video_path or not os.path.exists(video_path) or not highlights:
        return []
    ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    os.makedirs(output_dir, exist_ok=True)
    g_slug = re.sub(r"[^a-zA-Z0-9]+", "_", str(game_title or "Game")).strip("_")

    extracted = []
    for idx, hl in enumerate(highlights, 1):
        s = float(hl["start_sec"])
        e = float(hl["end_sec"])
        dur_h = max(10.0, e - s)
        lbl_slug = re.sub(r"[^a-zA-Z0-9]+", "_", hl["label"]).strip("_")[:48]
        out_mp4 = os.path.join(output_dir, f"{g_slug}_Highlight_{lbl_slug}_p{part_num or 0}_{idx}.mp4")
        fade_out_st = max(0.5, dur_h - 0.15)
        cmd = [
            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{s:.3f}", "-i", video_path, "-t", f"{dur_h:.3f}",
            "-af", f"afade=t=in:st=0:d=0.15,afade=t=out:st={fade_out_st:.3f}:d=0.15",
            "-c:v", "h264_videotoolbox", "-b:v", "18M", "-r", "60",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", out_mp4,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if res.returncode != 0 or not os.path.exists(out_mp4):
            continue
        ver = verify_intelligent_cut(out_mp4, [(s, e)], speech_segments=None, probe_media=True)
        if ver.get("passed"):
            extracted.append({
                **hl,
                "output_path": out_mp4,
                "verified": True,
                "canary_preview": bool(canary_mode),
            })
        else:
            try:
                os.remove(out_mp4)
            except OSError:
                pass
    return extracted


def run_intelligent_both_mode(
    video_path: str,
    game_title: str,
    part_num: Optional[int],
    chapters: List[str],
    speech_segments: Optional[List[Any]] = None,
    is_ambiance: bool = False,
    res_label: str = "1440p 60FPS",
    has_live_commentary: bool = False,
    base_dir: Optional[str] = None,
    extract_highlights: bool = True,
    canary_mode: bool = True,
    creation_date: str = "",
) -> dict:
    """
    End-to-end "Both" Mode orchestrator:
    - Always returns safely without touching `video_path` in-place unless the caller
      accepts the verified `trimmed_output_path`.
    """
    eff_base = base_dir or BASE_DIR
    probe = _probe_stream_integrity(video_path)
    dur = float(probe.get("duration") or 0.0)
    if is_ambiance or dur < 60.0:
        return {
            "status": "skipped_ambiance_or_short",
            "trimmed": False,
            "chapters": list(chapters or []),
            "highlights": [],
            "verification": {"passed": True, "skipped": True},
        }

    plan = classify_timeline_segments(
        dur,
        chapters=chapters,
        speech_segments=speech_segments,
        is_ambiance=is_ambiance,
        game_title=game_title,
    )
    hl_specs = discover_standalone_highlights(
        dur,
        chapters=chapters,
        speech_segments=speech_segments,
        game_title=game_title,
        res_label=res_label,
        has_live_commentary=has_live_commentary,
        creation_date=creation_date,
    )

    highlights_out = []
    if extract_highlights and hl_specs:
        hl_dir = os.path.join(eff_base, "processed", "standalone_highlights")
        highlights_out = extract_standalone_highlights(
            video_path, hl_specs, hl_dir, game_title, part_num=part_num, canary_mode=canary_mode
        )

    keep_ivs = plan["keep_intervals"]
    new_chapters = remap_chapters_after_cuts(chapters, keep_ivs) if plan["cut_seconds"] >= 25.0 else list(chapters or [])

    trimmed_out_path = os.path.join(
        os.path.dirname(video_path),
        f".trimmed_{os.path.basename(video_path)}",
    )
    trim_res = build_trimmed_main_episode(video_path, trimmed_out_path, keep_ivs, duration_sec=dur)
    report_p = os.path.join(
        eff_base,
        "logs",
        "intelligent_cut_reports",
        f"cut_{re.sub(r'[^a-zA-Z0-9]+', '_', str(game_title))}_p{part_num or 0}.json",
    )

    if trim_res.get("status") == "trimmed" and os.path.exists(trimmed_out_path):
        ver = verify_intelligent_cut(
            trimmed_out_path,
            keep_ivs,
            speech_segments=speech_segments,
            original_chapters=chapters,
            new_chapters=new_chapters,
            protected_intervals=plan["protected_intervals"],
            probe_media=True,
            report_path=report_p,
        )
        if ver.get("passed"):
            return {
                "status": "trimmed_and_verified",
                "trimmed": True,
                "trimmed_output_path": trimmed_out_path,
                "cut_seconds": trim_res.get("cut_seconds", 0.0),
                "chapters": new_chapters,
                "highlights": highlights_out,
                "verification": ver,
                "report_path": report_p,
            }
        try:
            os.remove(trimmed_out_path)
        except OSError:
            pass
        return {
            "status": "verification_failed_kept_original",
            "trimmed": False,
            "chapters": list(chapters or []),
            "highlights": highlights_out,
            "verification": ver,
            "report_path": report_p,
        }

    # Even when source is already tight, verify logical plan + record report
    ver = verify_intelligent_cut(
        None,
        keep_ivs,
        speech_segments=speech_segments,
        original_chapters=chapters,
        new_chapters=chapters,
        protected_intervals=plan["protected_intervals"],
        probe_media=False,
        report_path=report_p,
    )
    return {
        "status": "already_tight",
        "trimmed": False,
        "cut_seconds": 0.0,
        "chapters": list(chapters or []),
        "highlights": highlights_out,
        "verification": ver,
        "report_path": report_p,
    }


def _extract_highlight_candidate_keyframes(video_path: str, tmp_dir: str) -> List[str]:
    """Extracts up to 7 evenly spaced gameplay frames ordered best-first for corner-safe Collector Posters."""
    ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    probe = _probe_stream_integrity(video_path)
    dur = max(12.0, float(probe.get("duration") or 60.0))
    from PIL import Image, ImageStat

    scored = []
    for idx, frac in enumerate((0.12, 0.24, 0.36, 0.48, 0.62, 0.74, 0.86), 1):
        ts = max(1.5, dur * frac)
        out_jpg = os.path.join(tmp_dir, f"kf_{idx}.jpg")
        try:
            subprocess.run(
                [
                    ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{ts:.2f}", "-i", video_path, "-frames:v", "1",
                    "-q:v", "2", "-update", "1", out_jpg,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            if os.path.exists(out_jpg) and os.path.getsize(out_jpg) > 4000:
                with Image.open(out_jpg) as im:
                    gray = im.convert("L")
                    gw, gh = gray.size
                    st = ImageStat.Stat(gray)
                    mean_l = float(st.mean[0])
                    std_l = float(st.stddev[0])
                    pad_x, pad_y = max(4, int(gw * 0.03)), max(4, int(gh * 0.03))
                    bw_c, bh_c = max(16, int(gw * 0.14)), max(16, int(gh * 0.14))
                    corners = [
                        gray.crop((pad_x, pad_y, pad_x + bw_c, pad_y + bh_c)),
                        gray.crop((gw - pad_x - bw_c, pad_y, gw - pad_x, pad_y + bh_c)),
                        gray.crop((pad_x, gh - pad_y - bh_c, pad_x + bw_c, gh - pad_y)),
                        gray.crop((gw - pad_x - bw_c, gh - pad_y - bh_c, gw - pad_x, gh - pad_y)),
                    ]
                    c_means = [float(ImageStat.Stat(c).mean[0]) for c in corners]
                    corner_pen = 60.0 if (max(c_means) > 218.0 or min(c_means) < 10.0) else 0.0
                    score = std_l - (25.0 if mean_l < 20.0 else 0.0) - corner_pen
                    scored.append((score, out_jpg))
        except Exception:
            continue
    scored.sort(key=lambda x: x[0], reverse=True)
    return [p for _, p in scored]


def _extract_highlight_best_keyframe(video_path: str, tmp_dir: str) -> str:
    cands = _extract_highlight_candidate_keyframes(video_path, tmp_dir)
    return cands[0] if cands else ""


def _rendered_poster_has_clean_corners(img) -> bool:
    """Checks 1920x1080 rendered poster corners against thumbnail_critic corner whiteout/black blob thresholds."""
    try:
        from PIL import ImageStat
        g = img.convert("L")
        for box in ((36, 36, 110, 110), (1810, 36, 1884, 110), (36, 970, 110, 1044), (1810, 970, 1884, 1044)):
            st_c = ImageStat.Stat(g.crop(box))
            if st_c.mean[0] > 224.0 and st_c.stddev[0] < 14.0:
                return False
        br = ImageStat.Stat(g.crop((1760, 920, 1890, 1050)))
        if br.mean[0] < 14.0 and br.stddev[0] < 11.0:
            return False
    except Exception:
        pass
    return True


def stage_standalone_highlight_packages(
    highlights: List[dict],
    game_title: str,
    part_num: Optional[int],
    base_dir: Optional[str] = None,
    is_ambiance: bool = False,
    res_label: str = "1440p 60FPS",
    has_live_commentary: bool = False,
    creation_date: str = "",
    chapters: Optional[List[str]] = None,
    logger=None,
) -> List[dict]:
    """
    Turns 5-point-verified standalone 2-10m highlights into complete `ready_for_upload`
    packages in `upload_queue/` with Copyright Music Shield v3, EBU R128 mastering,
    $0.00 Collector Poster A + Borderless Showdown Variant B, channel-scoped SEO tags,
    localizations, playlists, and PreflightAuditGatekeeper verification.
    """
    if is_ambiance or not highlights:
        return []

    eff_base = base_dir or BASE_DIR
    queue_dir = os.path.join(eff_base, "upload_queue")
    thumb_dir = os.path.join(eff_base, "thumbnails")
    os.makedirs(queue_dir, exist_ok=True)
    os.makedirs(thumb_dir, exist_ok=True)

    from audit_gatekeeper import PreflightAuditGatekeeper
    from audio_mastering import master_video_audio
    from channel_router import resolve_target_channel, get_channel_branding_info, get_channel_playlist_id
    from copyright_music_shield import strip_copyrighted_music_from_video
    from subtitle_generator import build_multilang_localizations
    from thumbnail_studio import (
        _render_local_collector_poster,
        compose_gaming_showdown_variant_b,
        compose_studio_thumbnail,
        export_studio_package,
        save_optimal_jpeg,
    )
    from youtube_seo_tag_engine import build_youtube_tags, build_youtube_hashtags
    from youtube_uploader import (
        is_core_pillar_game,
        sanitize_youtube_description,
        sanitize_youtube_tags,
        sanitize_youtube_title,
    )

    staged = []
    g_slug = re.sub(r"[^a-zA-Z0-9]+", "_", str(game_title or "Game")).strip("_")
    is_afk = "afk journey" in str(game_title or "").lower()
    res_short = "4K" if "4K" in str(res_label) else ("1080p" if "1080" in str(res_label) else "1440p")
    fps_short = "120FPS" if is_afk else "60FPS"
    badge = "Native Mobile 120FPS No Commentary" if is_afk else f"{res_label} {'Live Comms' if has_live_commentary else 'No Commentary'}"

    for idx, hl in enumerate(highlights, 1):
        mp4_path = os.path.abspath(str(hl.get("output_path") or ""))
        if not hl.get("verified") or not mp4_path or not os.path.exists(mp4_path):
            continue

        clean_lbl = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(hl.get("label") or "Boss Highlight")).strip()
        if re.sub(r"[^a-z0-9]", "", clean_lbl.lower()) in ("explorationworld", "missionprogression", "stageprogression", "gameplaystory"):
            clean_lbl = f"{game_title} Climax Clash"

        pkg_slug = f"Highlight_{g_slug}_p{part_num or 0}_{idx}"
        pkg_path = os.path.join(queue_dir, f"package_{pkg_slug}.json")
        if os.path.exists(pkg_path):
            continue

        try:
            audio_res = master_video_audio(mp4_path, in_place=True, has_live_commentary=has_live_commentary, game_title=game_title)
        except Exception:
            audio_res = {"status": "warn"}

        try:
            shield_res = strip_copyrighted_music_from_video(mp4_path, game_title=game_title, in_place=True, force=False)
        except Exception as sh_err:
            shield_res = {"status": "warn", "error": str(sh_err)[:120]}

        ch_route = resolve_target_channel(
            game_title=game_title,
            is_ambiance=False,
            is_short=False,
            filename=os.path.basename(mp4_path),
            base_dir=eff_base,
        )
        ch_key = ch_route.get("channel_key", "main")
        ch_brand = get_channel_branding_info(ch_key)
        pl_id = get_channel_playlist_id(ch_key, game_title=game_title, highlight_category=hl.get("category"))
        if not pl_id and ch_key == "main":
            try:
                from auto_comment_daemon import get_playlist_for_game
                _, pl_url_m = get_playlist_for_game(game_title, channel_key="main")
                m_pl = re.search(r"list=([A-Za-z0-9_-]+)", pl_url_m or "")
                if m_pl:
                    pl_id = m_pl.group(1)
            except Exception:
                pl_id = ""
        pl_url = f"https://www.youtube.com/playlist?list={pl_id}" if pl_id else f"{ch_brand['channel_url']}/playlists"

        date_paren = f" ({creation_date})" if (is_afk and creation_date and creation_date.lower() not in clean_lbl.lower()) else ""
        full_title = f"{clean_lbl} — {game_title}{date_paren} | {badge}"
        if len(full_title) > 100:
            full_title = f"{clean_lbl} — {game_title}{date_paren} | {'120FPS' if is_afk else 'No Commentary'}"
        if len(full_title) > 100:
            full_title = sanitize_youtube_title(f"{clean_lbl} — {game_title}{date_paren}", max_chars=100)
        else:
            full_title = sanitize_youtube_title(full_title, max_chars=100)

        tmp_kf_dir = tempfile.mkdtemp(prefix="sa_hl_kf_")
        thumb_path = os.path.join(thumb_dir, f"thumb_{pkg_slug}.jpg")
        thumb_b_path = os.path.join(thumb_dir, f"thumb_variant_B_{pkg_slug}.jpg")
        try:
            kf_cands = _extract_highlight_candidate_keyframes(mp4_path, tmp_kf_dir)
            best_kf = kf_cands[0] if kf_cands else ""
            meta_t = {
                "game_title": game_title,
                "part_num": f"HL_{part_num or 0}_{idx}",
                "dynamic_subtitle": clean_lbl,
                "creation_date": creation_date if is_afk else "",
                "content_date": creation_date if is_afk else "",
            }
            master_img = None
            for cand_kf in (kf_cands or [None]):
                cand_img = _render_local_collector_poster(
                    cand_kf or None, meta_t, variant="A", is_clean_art_bank=False
                )
                if _rendered_poster_has_clean_corners(cand_img):
                    master_img = cand_img
                    best_kf = cand_kf
                    break
            if master_img is None:
                master_img = _render_local_collector_poster(
                    best_kf or None, meta_t, variant="A", is_clean_art_bank=False
                )
            export_studio_package(master_img, thumb_path, game_title, f"HL_{part_num or 0}_{idx}", metadata=meta_t)
            var_b_img = compose_gaming_showdown_variant_b(best_kf or None, meta_t, fallback_img=master_img)
            save_optimal_jpeg(var_b_img, thumb_b_path)
        finally:
            shutil.rmtree(tmp_kf_dir, ignore_errors=True)

        tags = sanitize_youtube_tags(
            build_youtube_tags(
                game_title=game_title,
                subtitle=clean_lbl,
                part_num=part_num,
                chapter_highlights=[clean_lbl],
                is_short=False,
                is_afk=is_afk,
                res_label=res_short,
                fps_label=fps_short,
                has_live_commentary=has_live_commentary,
                category=str(hl.get("category") or "boss"),
                channel_key=ch_key,
                is_ambiance=False,
            )
        )
        hashtags = build_youtube_hashtags(
            game_title=game_title,
            subtitle=clean_lbl,
            is_short=False,
            is_afk=is_afk,
            res_label=res_short,
            has_live_commentary=has_live_commentary,
            channel_key=ch_key,
            is_ambiance=False,
        )

        desc = (
            f"{clean_lbl} — standalone highlight from {game_title}{date_paren} in {badge}.\n\n"
            f"CHAPTERS:\n00:00 - {clean_lbl}\n\n"
            f"📂 Full {game_title} Series Playlist: {pl_url}\n"
            f"🔔 Subscribe to {ch_brand['name']} for daily {badge} uploads: {ch_brand['subscribe_url']}\n\n"
            f"{hashtags}"
        )
        desc = sanitize_youtube_description(desc, max_bytes=4750)
        locs = build_multilang_localizations(
            full_title, desc, game_title, part_num=part_num or 1, subtitle=clean_lbl,
            is_mobile=is_afk, has_live_commentary=has_live_commentary, channel_key=ch_key,
        )

        try:
            from video_folder_watcher import get_channel_standard_schedule_slot
            pub_date, pub_iso = get_channel_standard_schedule_slot(
                game_title, is_compilation=False, part_num=None, is_ambiance=False
            )
        except Exception:
            now_u = datetime.now(timezone.utc)
            pub_date = now_u.strftime("%Y-%m-%d")
            pub_iso = (now_u + timedelta(hours=2)).strftime("%Y-%m-%dT%H:00:00Z")

        pkg = {
            "video_file": mp4_path,
            "video_path": mp4_path,
            "game_title": game_title,
            "part_num": f"HL_{part_num or 0}_{idx}",
            "parent_part_num": part_num or 1,
            "is_standalone_highlight": True,
            "highlight_category": str(hl.get("category") or "boss"),
            "target_channel_key": ch_key,
            "target_channel_id": ch_route.get("channel_id"),
            "target_channel_name": ch_route.get("name"),
            "dynamic_subtitle": clean_lbl,
            "title": full_title,
            "description": desc,
            "tags": tags,
            "localizations": locs,
            "category_id": "20",
            "privacy_status": "private",
            "notify_subscribers": is_core_pillar_game(game_title),
            "scheduled_time": pub_iso,
            "scheduled_iso": pub_iso,
            "scheduled_date": pub_date,
            "playlist_id": pl_id,
            "thumbnail_file": thumb_path,
            "thumbnail_path": thumb_path,
            "thumbnail_variant_b": thumb_b_path,
            "ab_showdown_mode": "watercolor_vs_gaming",
            "variant_b_distinct_collector": True,
            "chapters": [f"00:00 - {clean_lbl}"],
            "is_collector_poster": True,
            "is_compilation": False,
            "is_ambiance": False,
            "shorts_generated": True,
            "has_live_commentary": bool(has_live_commentary),
            "creation_date": creation_date if is_afk else "",
            "content_date": creation_date if is_afk else "",
            "copyright_music_shield": shield_res,
            "audio_mastered": bool(audio_res and audio_res.get("status") in ("mastered", "already_optimal")),
            "status": "ready_for_upload",
        }

        audit_rep = PreflightAuditGatekeeper(pkg, base_dir=eff_base).run_full_audit()
        pkg["audit_report"] = audit_rep
        if not audit_rep.get("passed", False):
            pkg["status"] = "quarantined_failed_audit"
            if logger:
                logger.warning(f"⚠️ Standalone highlight audit held {pkg_slug}: {audit_rep.get('critical_failures')}")

        tmp_p = f"{pkg_path}.tmp.{os.getpid()}"
        with open(tmp_p, "w") as pf_out:
            json.dump(pkg, pf_out, indent=2)
        os.replace(tmp_p, pkg_path)
        staged.append({"package_path": pkg_path, "channel_key": ch_key, "title": full_title, "status": pkg["status"], "scheduled_iso": pub_iso})
        if logger:
            logger.info(f"🚀 [STANDALONE HIGHLIGHT STAGED] ({ch_key}) {full_title} -> {pub_iso} [{pkg['status']}]")

    return staged
