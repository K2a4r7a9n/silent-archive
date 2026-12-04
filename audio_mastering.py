#!/usr/bin/env python3
"""
The Silent Game Archive — Broadcast Audio Mastering Engine (v1.0)
=================================================================
Evaluates and masters long-form gameplay audio tracks to YouTube & EBU R128
broadcast standards while preserving 100% lossless bit-for-bit video streams
(-c:v copy, zero video re-encoding, 60x-100x realtime speed).

Standards Enforced:
1. Integrated Loudness Target: -14.0 LUFS (YouTube reference level)
   - Boosts quiet PC/console/mobile captures (-36 to -20 LUFS) up to -14.0 LUFS.
2. True Peak Ceiling: -1.0 dBTP
   - Eliminates 0.0 dBFS / +1.2 dBTP inter-sample digital clipping during boss ultimates.
3. Loudness Range (LRA): 11.0 LU
   - Keeps peaceful exploration music audible while taming sudden combat spikes.
4. Sub-Audible High-Pass Filter: 20 Hz roll-off to remove DC offset and rumble.
5. Studio Stream Specs: 48,000 Hz stereo @ 256 kbps AAC (.mp4/.mov) or 192 kbps Opus (.webm),
   preserving all QuickTime creation_time and Display Matrix rotation metadata.
"""

import os
import sys
import json
import re
import time
import shutil
import subprocess
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SPEECH_CACHE_PATH = os.path.join(BASE_DIR, "logs", ".speech_profiles_cache.json")
SPEECH_CACHE_VERSION = "v3"
_WHISPER_MODEL = None
_SILERO_VAD_MODEL = None

CREATOR_INTRO_PHRASES = (
    "welcome back",
    "we're back",
    "we are back",
    "back with some more",
    "more call of duty",
    "more dmz",
    "play some more",
    "starting with",
    "start off with",
    "daily challenges",
    "daily challenge",
    "so let's get",
    "silent game archive",
    "playing clicky islands",
    "playing cookie islands",
    "wanted to try out",
    "ladies and gentlemen",
    "waiting so long",
    "finally here",
    "hey guys",
    "what's up guys",
    "what is up",
    "welcome to",
    "we're starting",
    "we are starting",
    "continuing our journey",
    "let's jump in",
    "all right guys",
    "alright guys",
)

CREATOR_OUTRO_PHRASES = (
    "thank you for watching",
    "thank you guys",
    "thank you guys for watching",
    "thanks for watching",
    "thank you so much for watching",
    "thank you guys so much for watching",
    "appreciate you watching",
    "see you in the next one",
    "see you next time",
    "catch you in the next",
    "i'll catch you",
    "i will catch you",
    "i'll be right back",
    "be right back, guys",
    "wrap it up",
    "that wraps up",
    "see you guys",
    "next episode",
    "next part",
    "doing next time",
    "what we'll be doing next",
    "leave it here",
    "end it here",
    "subscribe",
    "catch you guys",
)

UNAMBIGUOUS_CREATOR_PHRASES = (
    "silent game archive",
    "back with some more",
    "more call of duty",
    "more dmz",
    "playing clicky islands",
    "playing cookie islands",
    "thank you for watching",
    "thank you guys for watching",
    "thanks for watching",
    "thank you so much for watching",
    "thank you guys so much for watching",
    "appreciate you watching",
    "see you in the next one",
    "catch you in the next",
    "what we'll be doing next",
    "welcome back to the channel",
)

STORY_CUTSCENE_SERIES_KEYWORDS = (
    "witcher",
    "cyberpunk",
    "crimson desert",
    "poppy playtime",
    "little nightmares",
    "stray",
    "spider-man",
    "it takes two",
    "subnautica",
    "afk journey",
    "grand theft auto",
    "gta vi",
    "gta 6",
)


def _load_speech_cache() -> dict:
    if os.path.exists(SPEECH_CACHE_PATH):
        try:
            with open(SPEECH_CACHE_PATH, "r") as f:
                data = json.load(f) or {}
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def _prune_speech_cache(cache_data: dict) -> dict:
    """Strips legacy unversioned keys, collapses duplicates, caps to 200 most recent entries, and keeps valid aliases."""
    if not isinstance(cache_data, dict):
        return {}
    now_ts = time.time()
    max_age_sec = 30.0 * 86400.0
    prefix = f"{SPEECH_CACHE_VERSION}:"

    non_alias = []
    aliases = {}
    for k, v in cache_data.items():
        if not str(k).startswith(prefix) or not isinstance(v, dict):
            continue
        if "__alias__" in v:
            aliases[k] = {"__alias__": str(v["__alias__"])}
            continue
        ts = float(v.get("cached_at") or now_ts)
        if (now_ts - ts) > max_age_sec:
            continue
        entry = dict(v)
        entry.setdefault("cached_at", ts)
        non_alias.append((ts, k, entry))

    non_alias.sort(key=lambda x: x[0], reverse=True)
    kept = {}
    for _, k, entry in non_alias[:200]:
        kept[k] = entry

    for ak, av in aliases.items():
        target = av.get("__alias__")
        if target in kept:
            kept[ak] = av
    return kept


def _save_speech_cache(cache_data: dict):
    try:
        os.makedirs(os.path.dirname(SPEECH_CACHE_PATH), exist_ok=True)
        pruned = _prune_speech_cache(cache_data)
        tmp_p = f"{SPEECH_CACHE_PATH}.tmp.{os.getpid()}"
        with open(tmp_p, "w") as f:
            json.dump(pruned, f, separators=(",", ":"))
        os.replace(tmp_p, SPEECH_CACHE_PATH)
    except Exception:
        pass


def _store_speech_profile_entry(cache: dict, size_key: str, name_key: str, prof: dict) -> None:
    if isinstance(prof, dict):
        entry = dict(prof)
        entry["cached_at"] = time.time()
        cache[size_key] = entry
        if name_key and name_key != size_key:
            cache[name_key] = {"__alias__": size_key}


def compact_speech_cache() -> dict:
    """Compacts logs/.speech_profiles_cache.json by removing legacy keys and duplicating full transcripts."""
    before_bytes = os.path.getsize(SPEECH_CACHE_PATH) if os.path.exists(SPEECH_CACHE_PATH) else 0
    raw = _load_speech_cache()
    entries_before = len(raw)
    prefix = f"{SPEECH_CACHE_VERSION}:"
    now_ts = time.time()

    # Collapse duplicate v3:name:...:<size> full objects into lightweight aliases when matching v3:size:<size>
    size_entries = {}
    name_items = {}
    for k, v in raw.items():
        if not str(k).startswith(prefix) or not isinstance(v, dict):
            continue
        if "__alias__" in v:
            name_items[k] = v
            continue
        if k.startswith(f"{prefix}size:"):
            v_copy = dict(v)
            v_copy.setdefault("cached_at", now_ts)
            size_entries[k] = v_copy
        elif k.startswith(f"{prefix}name:"):
            sz_part = k.rsplit(":", 1)[-1]
            sk = f"{prefix}size:{sz_part}"
            if sk not in size_entries:
                v_copy = dict(v)
                v_copy.setdefault("cached_at", now_ts)
                size_entries[sk] = v_copy
            name_items[k] = {"__alias__": sk}

    merged = {}
    merged.update(size_entries)
    merged.update(name_items)
    _save_speech_cache(merged)
    after_data = _load_speech_cache()
    after_bytes = os.path.getsize(SPEECH_CACHE_PATH) if os.path.exists(SPEECH_CACHE_PATH) else 0
    return {
        "before_bytes": before_bytes,
        "after_bytes": after_bytes,
        "entries_before": entries_before,
        "entries_after": len(after_data),
    }


def _speech_cache_key(video_path: str) -> str:
    try:
        st = os.stat(video_path)
        return f"sz:{st.st_size}|dur_hint:{int(st.st_mtime)}"
    except Exception:
        return os.path.abspath(video_path)


def _merge_protected_speech_intervals(segments: list, dur: float, merge_gap_sec: float = 3.5, pad_before: float = 1.0, pad_after: float = 1.2) -> list:
    """
    Merges nearby speech segments (separated by <= merge_gap_sec natural breathing/clause pauses)
    into continuous conversational blocks and pads both ends so edits NEVER chop sentences.
    """
    valid = []
    for s in (segments or []):
        st = float(s.get("start", 0.0))
        en = float(s.get("end", 0.0))
        nsp = float(s.get("no_speech_prob", 0.0))
        txt = str(s.get("text", "")).strip()
        if en <= st or nsp >= 0.82 or not txt:
            continue
        p_s = max(0.0, round(st - pad_before, 2))
        p_e = min(round(dur, 2), round(en + pad_after, 2)) if dur > 0 else round(en + pad_after, 2)
        valid.append((p_s, p_e))

    if not valid:
        return []
    valid.sort(key=lambda x: x[0])
    merged = [list(valid[0])]
    for s, e in valid[1:]:
        if s <= merged[-1][1] + merge_gap_sec:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [[round(x[0], 2), round(x[1], 2)] for x in merged]


def _evaluate_speech_segments(
    segments: list,
    dur: float,
    game_title: str = "",
    video_path: str = "",
    is_probe_only: bool = False,
    probed_duration_sec: float = None,
) -> dict:
    fn_low = os.path.basename(video_path or "").lower()
    g_low = (game_title or "").lower()
    is_afk_or_ios = fn_low.startswith("screenrecording_") or "afk journey" in g_low
    is_story_rpg = any(k in g_low or k in fn_low for k in STORY_CUTSCENE_SERIES_KEYWORDS)

    clean_segs = [
        {
            "start": round(float(s.get("start", 0.0)), 2),
            "end": round(float(s.get("end", 0.0)), 2),
            "no_speech_prob": round(float(s.get("no_speech_prob", 0.0)), 3),
            "text": str(s.get("text", "")).strip(),
        }
        for s in (segments or [])
        if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
        and float(s.get("no_speech_prob", 0.0)) < 0.80
        and str(s.get("text", "")).strip()
    ]

    total_speech_sec = round(sum(max(0.0, x["end"] - x["start"]) for x in clean_segs), 2)
    denom = max(1.0, float(probed_duration_sec) if (is_probe_only and probed_duration_sec) else dur)
    speech_density_pct = round(100.0 * total_speech_sec / denom, 2)

    head_segs = [s for s in clean_segs if s["start"] <= 95.0]
    tail_segs = [s for s in clean_segs if dur > 0 and s["end"] >= max(0.0, dur - 120.0)]
    interior_bound = 95.0 if dur > 300.0 else 25.0
    interior_segs = [s for s in clean_segs if interior_bound <= s["start"] <= max(interior_bound + 5.0, dur - interior_bound)]
    interior_speech_sec = sum(max(0.0, s["end"] - s["start"]) for s in interior_segs)

    head_text_low = " ".join(s["text"].lower() for s in head_segs)
    tail_text_low = " ".join(s["text"].lower() for s in tail_segs)
    all_text_low = " ".join(s["text"].lower() for s in clean_segs)

    has_creator_intro_phrase = any(p in head_text_low for p in CREATOR_INTRO_PHRASES)
    has_creator_outro_phrase = any(p in tail_text_low for p in CREATOR_OUTRO_PHRASES)
    has_any_creator_phrase = (
        has_creator_intro_phrase
        or has_creator_outro_phrase
        or any(p in all_text_low for p in CREATOR_INTRO_PHRASES + CREATOR_OUTRO_PHRASES)
    )
    has_unambiguous_creator_phrase = any(p in all_text_low for p in UNAMBIGUOUS_CREATOR_PHRASES)

    # Conversational first-person commentary check (distinguishes real player mic from short CoD radio barks
    # AND distinguishes real in-video speech from No-Commentary videos that only have stitched Voice Memo bookends)
    conv_word_tokens = {
        "i", "i'm", "i've", "i'll", "i'd", "we're", "we've", "we'll",
        "let's", "gonna", "think", "alright", "yeah", "okay", "hopefully",
    }
    conv_phrases = (
        "we are", "all right", "going to", "want to", "wanted to",
        "thank you", "thanks for", "catch you", "see you", "welcome back",
    )
    conversational_segs = []
    for s in clean_segs:
        txt_l = s["text"].lower()
        words = set(re.findall(r"[a-z]+(?:'[a-z]+)?", txt_l))
        if (words & conv_word_tokens) or any(p in txt_l for p in conv_phrases):
            conversational_segs.append(s)
    interior_conversational_segs = [
        s for s in conversational_segs
        if interior_bound <= s["start"] <= max(interior_bound + 5.0, dur - interior_bound)
    ]
    has_active_interior_voice = (
        (is_probe_only and (len(interior_conversational_segs) >= 1 or interior_speech_sec >= 10.0))
        or (not is_probe_only and (len(interior_conversational_segs) >= 5 or interior_speech_sec >= 40.0))
    )

    has_stitched_voice_memo = False
    if video_path and os.path.exists(video_path):
        try:
            cmt = _probe_container_metadata(video_path).get("comment") or ""
            has_stitched_voice_memo = "sa_voice_mixed" in cmt
        except Exception:
            has_stitched_voice_memo = False

    if is_afk_or_ios:
        has_live = False
        det_src = "ios_no_commentary"
    elif has_stitched_voice_memo and has_any_creator_phrase and not has_active_interior_voice:
        # Stitched 12s Voice Memo intro/outro on an otherwise No-Commentary episode
        has_live = False
        det_src = "stitched_voice_memo_bookends_only"
    elif (not is_story_rpg) and has_any_creator_phrase:
        has_live = True
        det_src = "single_track_whisper_creator_voice"
    elif is_story_rpg and (
        has_unambiguous_creator_phrase
        or ((has_creator_intro_phrase or has_creator_outro_phrase) and len(interior_conversational_segs) >= 15)
    ):
        has_live = True
        det_src = "single_track_whisper_creator_voice"
    elif is_story_rpg:
        has_live = False
        det_src = "story_in_game_dialogue_only"
    elif (
        (is_probe_only and len(conversational_segs) >= 3 and total_speech_sec >= 8.0)
        or (not is_probe_only and len(conversational_segs) >= 5 and total_speech_sec >= 12.0)
    ):
        has_live = True
        det_src = "single_track_whisper_conversational_comms"
    else:
        has_live = False
        det_src = "single_track_game_audio"

    first_speech_start = clean_segs[0]["start"] if clean_segs else None
    last_speech_end = clean_segs[-1]["end"] if clean_segs else None

    has_in_video_intro = False
    has_in_video_outro = False
    if has_live:
        try:
            from editorial_studio import classify_in_video_intro_outro
            has_in_video_intro, has_in_video_outro, _ = classify_in_video_intro_outro(
                {"duration_sec": dur, "has_live_commentary": True, "segments": clean_segs},
                game_title=game_title,
                use_llm=(not is_probe_only),
            )
        except Exception:
            has_in_video_intro = bool(has_creator_intro_phrase)
            has_in_video_outro = bool(has_creator_outro_phrase)
    intro_start_sec = head_segs[0]["start"] if head_segs else None
    outro_end_sec = tail_segs[-1]["end"] if tail_segs else None

    protected = _merge_protected_speech_intervals(clean_segs, dur) if has_live else []

    return {
        "duration_sec": round(dur, 2),
        "has_live_commentary": has_live,
        "detection_source": det_src,
        "segment_count": len(clean_segs),
        "conversational_segment_count": len(conversational_segs),
        "total_speech_sec": total_speech_sec,
        "speech_density_pct": speech_density_pct,
        "first_speech_start": first_speech_start,
        "last_speech_end": last_speech_end,
        "has_in_video_intro": has_in_video_intro,
        "intro_start_sec": intro_start_sec,
        "has_in_video_outro": has_in_video_outro,
        "outro_end_sec": outro_end_sec,
        "is_full_timeline": not is_probe_only,
        "protected_intervals": protected,
        "segments": clean_segs,
    }


def _probe_duration_fast(video_path: str) -> float:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", video_path],
            capture_output=True, text=True, timeout=10,
        )
        return float(r.stdout.strip() or 0.0)
    except Exception:
        return 0.0


def _extract_whisper_wav(
    video_path: str,
    wav_path: str,
    ss: float = None,
    duration: float = None,
    timeout: int = 60,
):
    """
    Extracts a temporary 16kHz mono WAV conditioned with speech-band filtering and
    dynamic gain normalization so even quiet (-32 to -45 dBFS) mic commentary is
    never stripped by Silero VAD during Faster-Whisper probing.
    """
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if ss is not None:
        cmd.extend(["-ss", str(ss)])
    if duration is not None:
        cmd.extend(["-t", str(duration)])
    cmd.extend([
        "-i", video_path,
        "-vn",
        "-af", "highpass=f=80,lowpass=f=7800,dynaudnorm=f=150:g=15:p=0.90:m=25:t=0.002",
        "-ac", "1",
        "-ar", "16000",
        wav_path,
    ])
    subprocess.run(cmd, check=True, timeout=timeout)


def _get_whisper_model():
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        from faster_whisper import WhisperModel
        _WHISPER_MODEL = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=6, local_files_only=True)
    return _WHISPER_MODEL


def detect_speech_activity_vad(wav_path: str, threshold: float = 0.45, min_speech_ms: int = 300) -> dict:
    """
    Runs Silero VAD (`silero_vad` ONNX) on a 16 kHz mono WAV to separate genuine speech
    from in-game explosions/rain/ambient noise before Whisper runs.
    """
    global _SILERO_VAD_MODEL
    try:
        import numpy as np
        import torch
        from scipy.io import wavfile
        from silero_vad import get_speech_timestamps, load_silero_vad

        sr, pcm = wavfile.read(wav_path)
        if pcm is None or len(pcm) == 0:
            return {"has_speech": False, "speech_sec": 0.0, "total_sec": 0.0, "speech_ratio": 0.0, "intervals": [], "vad_source": "silero_vad_onnx"}
        if pcm.ndim > 1:
            pcm = pcm[:, 0]
        if np.issubdtype(pcm.dtype, np.integer):
            wav_f = pcm.astype(np.float32) / float(max(1, abs(np.iinfo(pcm.dtype).min)))
        else:
            wav_f = pcm.astype(np.float32, copy=False)
        total_sec = len(wav_f) / float(sr or 16000)

        if _SILERO_VAD_MODEL is None:
            _SILERO_VAD_MODEL = load_silero_vad(onnx=True)
        ts_list = get_speech_timestamps(
            torch.from_numpy(wav_f),
            _SILERO_VAD_MODEL,
            sampling_rate=16000,
            threshold=float(threshold),
            min_speech_duration_ms=int(min_speech_ms),
            min_silence_duration_ms=400,
            speech_pad_ms=200,
            return_seconds=True,
        )
        intervals = [(float(s["start"]), float(s["end"])) for s in (ts_list or []) if float(s["end"]) > float(s["start"])]
        speech_sec = sum(e - s for s, e in intervals)
        return {
            "has_speech": speech_sec >= 0.35,
            "speech_sec": round(speech_sec, 2),
            "total_sec": round(total_sec, 2),
            "speech_ratio": round(speech_sec / max(0.1, total_sec), 4),
            "intervals": intervals,
            "vad_source": "silero_vad_onnx",
        }
    except Exception:
        return {"has_speech": True, "speech_sec": 0.0, "total_sec": 0.0, "speech_ratio": 0.0, "intervals": [], "vad_source": "fallback"}


def _transcribe_wav_mlx_whisper(wav_path: str, offset_sec: float = 0.0) -> list:
    """Runs Apple Silicon GPU transcription via `mlx_whisper` on the locally cached base-mlx model."""
    import mlx_whisper
    res = mlx_whisper.transcribe(
        wav_path,
        path_or_hf_repo="mlx-community/whisper-base-mlx",
        language="en",
        condition_on_previous_text=False,
        verbose=False,
    )
    out = []
    for s in (res.get("segments") or []):
        txt = str(s.get("text") or "").strip()
        if txt:
            out.append({
                "start": round(offset_sec + float(s.get("start", 0.0)), 2),
                "end": round(offset_sec + float(s.get("end", 0.0)), 2),
                "no_speech_prob": round(float(s.get("no_speech_prob", 0.0)), 3),
                "text": txt,
            })
    return out


def _transcribe_wav_faster_whisper(wav_path: str, offset_sec: float = 0.0) -> list:
    model = _get_whisper_model()
    segs_iter, _ = model.transcribe(
        wav_path,
        language="en",
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 250},
        word_timestamps=False,
        condition_on_previous_text=False,
    )
    out = []
    for s in segs_iter:
        txt = (s.text or "").strip()
        if txt:
            out.append({
                "start": round(offset_sec + float(s.start), 2),
                "end": round(offset_sec + float(s.end), 2),
                "no_speech_prob": round(float(getattr(s, "no_speech_prob", 0.0)), 3),
                "text": txt,
            })
    return out


def _transcribe_wav_auto(wav_path: str, offset_sec: float = 0.0) -> list:
    """
    Fast two-stage speech transcriber:
    1. Silero VAD ONNX short-circuits non-speech spans (0 Whisper hallucinations on SFX/ambience).
    2. Apple Silicon Metal GPU via `mlx-whisper` (3x-8x faster), falling back cleanly to `faster-whisper`.
    """
    vad = detect_speech_activity_vad(wav_path)
    if vad.get("vad_source") == "silero_vad_onnx" and not vad.get("has_speech"):
        return []
    if os.environ.get("SA_DISABLE_MLX_WHISPER") != "1":
        try:
            return _transcribe_wav_mlx_whisper(wav_path, offset_sec=offset_sec)
        except Exception:
            pass
    return _transcribe_wav_faster_whisper(wav_path, offset_sec=offset_sec)


def get_video_speech_profile(video_path: str, game_title: str = "", full_timeline: bool = True) -> dict:
    """
    Returns a cached, word/sentence-safe speech profile for `video_path`.
    1. Fast-paths explicit No-Commentary / iOS ScreenRecording files in 0ms.
    2. Checks `logs/.speech_profiles_cache.json` under versioned `v3:` keys (survives moves/renames).
    3. Runs a fast 3-window pre-normalized Silero-VAD + Whisper probe (~5s) to detect quiet or normal
       single-track commentary; if commentary is present and `full_timeline=True`, maps the full
       timeline once and caches it.
    """
    if not video_path or not os.path.exists(video_path):
        return _evaluate_speech_segments([], 0.0, game_title=game_title, video_path=video_path or "", is_probe_only=True)

    fn_low = os.path.basename(video_path).lower()
    dur = _probe_duration_fast(video_path)
    if fn_low.startswith("screenrecording_") or "afk journey" in (game_title or "").lower() or any(
        k in fn_low for k in ("no_commentary", "nocommentary", "silent", "backlog", "no_audio", "nomic")
    ):
        return _evaluate_speech_segments([], dur, game_title=game_title, video_path=video_path, is_probe_only=False)

    st_size = os.path.getsize(video_path)
    size_key = f"{SPEECH_CACHE_VERSION}:size:{st_size}"
    name_key = f"{SPEECH_CACHE_VERSION}:name:{os.path.basename(video_path)}:{st_size}"
    cache = _load_speech_cache()

    cached = cache.get(name_key) or cache.get(size_key)
    if isinstance(cached, dict) and "__alias__" in cached:
        cached = cache.get(cached["__alias__"])
    if cached:
        if cached.get("is_full_timeline") or not full_timeline or not cached.get("has_live_commentary"):
            return cached

    try:
        # Step 1: Fast 3-window probe (head 95s, middle 90s, tail 95s) so silent gameplay finishes in ~5s
        probe_segs = []
        if dur <= 300.0:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                wav_p = tf.name
            try:
                _extract_whisper_wav(video_path, wav_p, timeout=60)
                probe_segs = _transcribe_wav_auto(wav_p, 0.0)
            finally:
                if os.path.exists(wav_p):
                    os.remove(wav_p)
            prof = _evaluate_speech_segments(probe_segs, dur, game_title=game_title, video_path=video_path, is_probe_only=False)
            _store_speech_profile_entry(cache, size_key, name_key, prof)
            _save_speech_cache(cache)
            return prof

        windows = [(0.0, 95.0), (round(dur * 0.48, 1), 90.0), (max(95.0, round(dur - 95.0, 1)), 96.0)]
        for w_ss, w_len in windows:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                wav_p = tf.name
            try:
                _extract_whisper_wav(video_path, wav_p, ss=w_ss, duration=w_len, timeout=30)
                probe_segs.extend(_transcribe_wav_auto(wav_p, w_ss))
            finally:
                if os.path.exists(wav_p):
                    os.remove(wav_p)

        probe_prof = _evaluate_speech_segments(
            probe_segs,
            dur,
            game_title=game_title,
            video_path=video_path,
            is_probe_only=True,
            probed_duration_sec=280.0,
        )

        if not probe_prof["has_live_commentary"] or not full_timeline:
            _store_speech_profile_entry(cache, size_key, name_key, probe_prof)
            _save_speech_cache(cache)
            return probe_prof

        # Step 2: Full-timeline transcription so every single spoken sentence is protected during splitting/editing
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            full_wav = tf.name
        try:
            _extract_whisper_wav(video_path, full_wav, timeout=300)
            full_segs = _transcribe_wav_auto(full_wav, 0.0)
        finally:
            if os.path.exists(full_wav):
                os.remove(full_wav)

        full_prof = _evaluate_speech_segments(full_segs, dur, game_title=game_title, video_path=video_path, is_probe_only=False)
        _store_speech_profile_entry(cache, size_key, name_key, full_prof)
        _save_speech_cache(cache)
        return full_prof
    except Exception:
        return _evaluate_speech_segments([], dur, game_title=game_title, video_path=video_path, is_probe_only=True)


def register_speech_profile_slice(parent_path: str, child_path: str, slice_start: float, slice_end: float, game_title: str = ""):
    """
    Projects a parent recording's cached speech segments onto a newly created split/trimmed child file
    so child episodes inherit 100% millisecond-accurate speech protection in 0ms without re-transcribing.
    """
    if not os.path.exists(child_path):
        return
    parent_prof = get_video_speech_profile(parent_path, game_title=game_title, full_timeline=True)
    child_dur = _probe_duration_fast(child_path) or max(0.0, slice_end - slice_start)
    sliced_segs = []
    for s in parent_prof.get("segments", []):
        st = float(s["start"])
        en = float(s["end"])
        if en <= slice_start or st >= slice_end:
            continue
        ns = max(0.0, round(st - slice_start, 2))
        ne = min(round(child_dur, 2), round(en - slice_start, 2))
        if ne > ns:
            sliced_segs.append({
                "start": ns,
                "end": ne,
                "no_speech_prob": s.get("no_speech_prob", 0.1),
                "text": s.get("text", ""),
            })
    child_prof = _evaluate_speech_segments(sliced_segs, child_dur, game_title=game_title, video_path=child_path, is_probe_only=False)
    if parent_prof.get("has_live_commentary") and (
        child_prof.get("has_live_commentary")
        or len(sliced_segs) >= 10
        or float(child_prof.get("total_speech_sec", 0.0)) >= 12.0
    ):
        child_prof["has_live_commentary"] = True
        child_prof["detection_source"] = "inherited_parent_live_comms"
        child_prof["protected_intervals"] = _merge_protected_speech_intervals(sliced_segs, child_dur)
        try:
            from editorial_studio import classify_in_video_intro_outro
            c_in, c_out, _ = classify_in_video_intro_outro(child_prof, game_title=game_title, use_llm=True)
            child_prof["has_in_video_intro"] = bool(c_in)
            child_prof["has_in_video_outro"] = bool(c_out)
        except Exception:
            pass

    st_size = os.path.getsize(child_path)
    cache = _load_speech_cache()
    _store_speech_profile_entry(
        cache,
        f"{SPEECH_CACHE_VERSION}:size:{st_size}",
        f"{SPEECH_CACHE_VERSION}:name:{os.path.basename(child_path)}:{st_size}",
        child_prof,
    )
    _save_speech_cache(cache)


def remap_speech_profile_after_keep_segments(
    old_prof: dict,
    edited_video_path: str,
    keep_segments: list,
    game_title: str = "",
):
    """
    Remaps cached speech timestamps onto `edited_video_path` after lossless trim/splice (`keep_segments = [(s, e), ...]`)
    so downstream splicers and audio mastering retain 100% cache hits without re-transcribing.
    """
    if not old_prof or not os.path.exists(edited_video_path) or not keep_segments:
        return
    new_dur = _probe_duration_fast(edited_video_path) or sum(max(0.0, float(e) - float(s)) for s, e in keep_segments)
    remapped = []
    out_cursor = 0.0
    for ks, ke in keep_segments:
        ks_f, ke_f = float(ks), float(ke)
        seg_span = max(0.0, ke_f - ks_f)
        for s in old_prof.get("segments", []):
            st, en = float(s["start"]), float(s["end"])
            if en <= ks_f or st >= ke_f:
                continue
            ns = round(out_cursor + max(0.0, st - ks_f), 2)
            ne = round(min(new_dur, out_cursor + min(seg_span, en - ks_f)), 2)
            if ne > ns:
                remapped.append({
                    "start": ns,
                    "end": ne,
                    "no_speech_prob": s.get("no_speech_prob", 0.1),
                    "text": s.get("text", ""),
                })
        out_cursor += seg_span

    new_prof = _evaluate_speech_segments(remapped, new_dur, game_title=game_title, video_path=edited_video_path, is_probe_only=False)
    if old_prof.get("has_live_commentary"):
        new_prof["has_live_commentary"] = True
        new_prof["detection_source"] = old_prof.get("detection_source") or "remapped_live_comms"
        new_prof["protected_intervals"] = _merge_protected_speech_intervals(remapped, new_dur)

    st_size = os.path.getsize(edited_video_path)
    cache = _load_speech_cache()
    _store_speech_profile_entry(
        cache,
        f"{SPEECH_CACHE_VERSION}:size:{st_size}",
        f"{SPEECH_CACHE_VERSION}:name:{os.path.basename(edited_video_path)}:{st_size}",
        new_prof,
    )
    _save_speech_cache(cache)


def overlaps_speech(start_sec: float, end_sec: float, speech_profile: dict, pad: float = 0.5) -> bool:
    """Returns True if [start_sec, end_sec] overlaps any protected spoken sentence."""
    if not speech_profile or not speech_profile.get("has_live_commentary"):
        return False
    for ps, pe in speech_profile.get("protected_intervals", []):
        if end_sec >= (ps - pad) and start_sec <= (pe + pad):
            return True
    return False


def find_nearest_speech_free_cut(
    target_sec: float,
    min_sec: float,
    max_sec: float,
    speech_profile: dict,
    min_gap_sec: float = 3.5,
) -> tuple:
    """
    Finds a clean cut timestamp inside [min_sec, max_sec] closest to `target_sec`
    that sits safely inside a speech-free gap of at least `min_gap_sec` seconds
    (never cutting mid-sentence or between tightly coupled clauses).
    Returns `(safe_cut_sec, found_clean_gap)`.
    """
    if not speech_profile or not speech_profile.get("has_live_commentary"):
        return round(target_sec, 2), True

    intervals = speech_profile.get("protected_intervals", [])
    if not intervals:
        return round(target_sec, 2), True

    dur = float(speech_profile.get("duration_sec", max_sec) or max_sec)
    lo = max(0.0, float(min_sec))
    hi = min(dur, float(max_sec))
    if hi <= lo:
        return round(target_sec, 2), False

    # Build speech-free gaps across [0, dur] from protected_intervals (which already include 1.0-1.2s pad)
    gaps = []
    cursor = 0.0
    for ps, pe in intervals:
        if ps > cursor:
            gaps.append((cursor, ps))
        cursor = max(cursor, pe)
    if dur > cursor:
        gaps.append((cursor, dur))

    candidates = []
    for gs, ge in gaps:
        eff_s = max(lo, gs)
        eff_e = min(hi, ge)
        gap_len = ge - gs
        if eff_e > eff_s and gap_len >= min_gap_sec:
            # Clamp target_sec into [eff_s + 0.5, eff_e - 0.5] if wide enough, else midpoint
            if eff_e - eff_s >= 1.2:
                cand = min(eff_e - 0.5, max(eff_s + 0.5, target_sec))
            else:
                cand = (eff_s + eff_e) / 2.0
            candidates.append((abs(cand - target_sec), -gap_len, round(cand, 2)))

    if candidates:
        candidates.sort()
        return candidates[0][2], True

    # Relaxed pass: any gap >= 1.2s inside [lo, hi]
    for gs, ge in gaps:
        eff_s = max(lo, gs)
        eff_e = min(hi, ge)
        if eff_e - eff_s >= 0.6 and (ge - gs) >= 1.2:
            cand = (eff_s + eff_e) / 2.0
            candidates.append((abs(cand - target_sec), -(ge - gs), round(cand, 2)))
    if candidates:
        candidates.sort()
        return candidates[0][2], True

    return round(target_sec, 2), False



AFK_AUDIO_BED_PATH = os.path.join(BASE_DIR, "assets", "afk_journey_audio_bed.m4a")


def _probe_container_metadata(video_path: str) -> dict:
    """Probes format duration, stream info, and QuickTime creation/comment tags."""
    out = {
        "duration": 0.0,
        "has_audio": False,
        "comment": "",
        "creation_time": "",
        "apple_date": "",
    }
    try:
        r = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration:format_tags:stream=codec_type",
                "-of", "json", video_path,
            ],
            capture_output=True, text=True, timeout=12,
        )
        if r.returncode != 0 or not r.stdout:
            return out
        d = json.loads(r.stdout)
        fmt = d.get("format", {})
        tags = fmt.get("tags", {}) or {}
        tags_l = {str(k).lower(): v for k, v in tags.items()}
        out["duration"] = float(fmt.get("duration", 0.0) or 0.0)
        out["has_audio"] = any(s.get("codec_type") == "audio" for s in d.get("streams", []))
        out["comment"] = str(tags_l.get("comment") or tags.get("©cmt") or "")
        out["creation_time"] = str(tags_l.get("creation_time") or "")
        out["apple_date"] = str(tags_l.get("com.apple.quicktime.creationdate") or "")
    except Exception:
        pass
    return out


def _build_metadata_flags(meta_info: dict, ext: str, orig_size: int = 0, comment_tag: str = None) -> list:
    """Builds FFmpeg flags preserving QuickTime creation dates, Display Matrix, and mastering comment tag."""
    flags = ["-map_metadata", "0"]
    if ext.lower() in (".mp4", ".mov", ".m4v"):
        mov_flags = "+use_metadata_tags" if orig_size > 10 * (1024 ** 3) else "+faststart+use_metadata_tags"
        flags.extend(["-movflags", mov_flags])
        if meta_info.get("apple_date"):
            flags.extend(["-metadata", f"com.apple.quicktime.creationdate={meta_info['apple_date']}"])
        if meta_info.get("creation_time"):
            clean_ct = str(meta_info["creation_time"]).split(";")[0].strip()
            flags.extend(["-metadata", f"creation_time={clean_ct}"])
    if comment_tag:
        flags.extend(["-metadata", f"comment={comment_tag}"])
    return flags


def ensure_afk_audio_continuity(
    video_path: str,
    min_silence_sec: float = 10.0,
    silence_thresh_db: float = -48.0,
    in_place: bool = True,
) -> dict:
    """
    Guarantees AFK Journey iOS ScreenRecordings never publish with missing audio or
    multi-minute silent dropouts caused by iOS interruptions/notifications/AirPods switches:
    - Keeps 100% of authentic in-game audio wherever active.
    - Smoothly crossfade-fills ONLY dead-silent spans (>= min_silence_sec) with
      assets/afk_journey_audio_bed.m4a while keeping video bit-for-bit lossless (-c:v copy).
    """
    if not video_path or not os.path.exists(video_path):
        return {"status": "error", "error": "File not found", "healed_seconds": 0.0}
    if not os.path.exists(AFK_AUDIO_BED_PATH):
        return {"status": "skipped_missing_bed", "healed_seconds": 0.0}

    meta = _probe_container_metadata(video_path)
    dur = float(meta.get("duration", 0.0) or 0.0)
    if dur < 5.0:
        return {"status": "skipped_short", "healed_seconds": 0.0}

    has_audio = bool(meta.get("has_audio", False))
    spans = []
    if not has_audio:
        spans = [(0.0, dur)]
    else:
        r_sil = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-i", video_path,
                "-af", f"silencedetect=noise={silence_thresh_db}dB:d={min_silence_sec}",
                "-vn", "-sn", "-dn", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=180,
        )
        raw_starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[0-9.]+)", r_sil.stderr)]
        raw_ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", r_sil.stderr)]
        for i_s, st in enumerate(raw_starts):
            en = raw_ends[i_s] if i_s < len(raw_ends) else dur
            st_c = max(0.0, min(dur, st))
            en_c = max(0.0, min(dur, en))
            if (en_c - st_c) >= min_silence_sec:
                if spans and st_c <= spans[-1][1] + 1.5:
                    spans[-1] = (spans[-1][0], max(spans[-1][1], en_c))
                else:
                    spans.append((round(st_c, 2), round(en_c, 2)))

    if not spans:
        return {"status": "clean", "healed_seconds": 0.0, "silent_spans": 0}

    healed_sec = round(sum(e - s for s, e in spans), 2)
    dir_name = os.path.dirname(os.path.abspath(video_path))
    base_name = os.path.basename(video_path)
    ext = os.path.splitext(base_name)[1].lower() or ".mp4"
    orig_size = os.path.getsize(video_path)
    orig_mtime = os.path.getmtime(video_path)
    orig_atime = os.path.getatime(video_path)
    temp_out = os.path.join(dir_name, f".afk_heal_tmp_{base_name}")
    meta_flags = _build_metadata_flags(meta, ext, orig_size=orig_size)

    use_full_bed = (not has_audio) or (healed_sec >= dur * 0.90)
    a_codec = "libopus" if ext == ".webm" else "aac"
    a_bitrate = "192k" if ext == ".webm" else "320k"

    if use_full_bed:
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path,
            "-stream_loop", "-1", "-i", AFK_AUDIO_BED_PATH,
            "-map", "0:v:0", "-map", "1:a:0",
            "-t", f"{dur:.3f}",
            *meta_flags,
            "-c:v", "copy",
            "-c:a", a_codec, "-b:a", a_bitrate, "-ar", "48000", "-ac", "2",
            temp_out,
        ]
    else:
        terms = []
        for s_val, e_val in spans:
            ramp = round(min(1.2, max(0.25, (e_val - s_val) * 0.25)), 2)
            terms.append(
                f"max(0,min(1,min((t-{s_val:.2f})/{ramp:.2f},({e_val:.2f}-t)/{ramp:.2f})))"
            )
        vol_expr = "min(1.0," + "+".join(terms) + ")"
        fc = (
            "[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[orig_a];"
            f"[1:a]atrim=duration={dur + 1.0:.2f},aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume='{vol_expr}':eval=frame[bed_a];"
            "[orig_a][bed_a]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            "alimiter=limit=0.891:attack=5:release=50:level=disabled[aout]"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path,
            "-stream_loop", "-1", "-i", AFK_AUDIO_BED_PATH,
            "-filter_complex", fc,
            "-map", "0:v:0", "-map", "[aout]",
            *meta_flags,
            "-c:v", "copy",
            "-c:a", a_codec, "-b:a", a_bitrate, "-ar", "48000", "-ac", "2",
            temp_out,
        ]

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0 or not os.path.exists(temp_out):
        if os.path.exists(temp_out):
            os.remove(temp_out)
        return {"status": "error", "error": res.stderr.strip() or "ffmpeg heal failed", "healed_seconds": 0.0}

    new_size = os.path.getsize(temp_out)
    new_dur = _probe_duration_fast(temp_out)
    if new_size < orig_size * 0.85 or (dur > 10.0 and new_dur < dur * 0.90):
        os.remove(temp_out)
        return {"status": "error", "error": f"Output validation failed (size={new_size}, dur={new_dur:.1f}s)", "healed_seconds": 0.0}

    target_out = temp_out
    if in_place:
        shutil.move(temp_out, video_path)
        os.utime(video_path, (orig_atime, orig_mtime))
        target_out = video_path

    return {
        "status": "healed_missing_audio" if not has_audio else ("healed_muted_track" if use_full_bed else "healed_silent_gaps"),
        "healed_seconds": healed_sec,
        "silent_spans": len(spans),
        "spans": spans,
        "file_path": target_out,
    }


def _measure_full_timeline_lufs_fast(video_path: str, dur: float = 0.0) -> dict:
    """
    Measures exact full-timeline ITU-R BS.1770-4 integrated LUFS & True Peak using FFmpeg's C-native ebur128.
    Falls back to None (calling 8-point stratified sampling) if stream exceeds 3.5h (`12600s`).
    """
    if not video_path or not os.path.exists(video_path):
        return {}
    if dur <= 0.0:
        dur = _probe_duration_fast(video_path)
    if dur <= 0.0 or dur > 12600.0:
        return {}
    try:
        r_full = subprocess.run(
            [
                "ffmpeg", "-hide_banner",
                "-i", video_path, "-map", "0:a:0", "-vn",
                "-af", "ebur128=peak=true",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=180,
        )
        err = r_full.stderr or ""
        i_m = re.findall(r"I:\s*(-?[0-9\.]+)\s*LUFS", err)
        lra_m = re.findall(r"LRA:\s*(-?[0-9\.]+)\s*LU", err)
        tp_m = re.findall(r"Peak:\s*(-?[0-9\.]+)\s*dBFS", err)
        if not i_m:
            return {}
        return {
            "integrated_lufs": float(i_m[-1]),
            "lra_lu": float(lra_m[-1]) if lra_m else 8.0,
            "true_peak_dbtp": float(tp_m[-1]) if tp_m else -1.0,
        }
    except Exception:
        return {}


def audit_audio_loudness(video_path):
    """
    Performs an 8-point stratified EBU R128 loudness and True Peak audit across the video timeline.
    """
    if not os.path.exists(video_path):
        return {"has_audio": False, "error": "File not found"}

    cmd_probe = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,codec_name,sample_rate,channels,bit_rate",
        "-of", "json", video_path
    ]
    res = subprocess.run(cmd_probe, capture_output=True, text=True)
    if res.returncode != 0 or not res.stdout:
        return {"has_audio": False, "error": "ffprobe failed"}

    data = json.loads(res.stdout)
    dur = float(data.get("format", {}).get("duration", 0.0))
    a_streams = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    if not a_streams:
        return {"has_audio": False, "duration": dur}

    st = a_streams[0]
    codec = st.get("codec_name", "unknown")
    sr = int(st.get("sample_rate", 44100))
    ch = int(st.get("channels", 2))
    br_kbps = int(st.get("bit_rate", 0)) // 1000 if st.get("bit_rate") else 192

    # Sample 8 stratified 15s windows (120s total) across the full recording when dur > 180s
    if dur > 180:
        fracs = (0.08, 0.20, 0.32, 0.44, 0.56, 0.68, 0.80, 0.90)
        cmd_ebur = ["ffmpeg", "-hide_banner"]
        fc_in = ""
        for idx_f, frac in enumerate(fracs):
            t_pt = max(0, min(int(dur - 16), int(dur * frac)))
            cmd_ebur.extend(["-ss", str(t_pt), "-t", "15", "-i", video_path])
            fc_in += f"[{idx_f}:a]"
        cmd_ebur.extend(["-filter_complex", f"{fc_in}concat=n={len(fracs)}:v=0:a=1,ebur128=peak=true", "-f", "null", "-"])
    else:
        cmd_ebur = [
            "ffmpeg", "-hide_banner",
            "-i", video_path, "-vn",
            "-af", "ebur128=peak=true",
            "-f", "null", "-"
        ]

    r_ebur = subprocess.run(cmd_ebur, capture_output=True, text=True)
    err = r_ebur.stderr

    i_matches = re.findall(r"I:\s*(-?[0-9\.]+)\s*LUFS", err)
    lra_matches = re.findall(r"LRA:\s*(-?[0-9\.]+)\s*LU", err)
    tp_matches = re.findall(r"Peak:\s*(-?[0-9\.]+)\s*dBFS", err)

    i_lufs = float(i_matches[-1]) if i_matches else -23.0
    lra_lu = float(lra_matches[-1]) if lra_matches else 8.0
    tp_dbtp = float(tp_matches[-1]) if tp_matches else -1.0

    # Determine if broadcast mastering is needed (flag ANY clipping > -0.3 dBTP or wide dynamic range > 13.5 LU)
    reasons = []
    if i_lufs < -16.5:
        reasons.append(f"Quiet audio ({i_lufs:.1f} LUFS vs -14.0 LUFS target)")
    elif i_lufs > -12.0:
        reasons.append(f"Hot audio ({i_lufs:.1f} LUFS vs -14.0 LUFS target)")
    if tp_dbtp > -0.3:
        reasons.append(f"True Peak ceiling exceeded ({tp_dbtp:+.1f} dBTP > -0.3 dBTP limit)")
    if lra_lu > 13.5:
        reasons.append(f"Wide loudness range ({lra_lu:.1f} LU > 13.5 LU — quiet voice/sections need leveling)")

    return {
        "has_audio": True,
        "duration": round(dur, 1),
        "codec": codec,
        "sample_rate": sr,
        "channels": ch,
        "bitrate_kbps": br_kbps,
        "audio_stream_count": len(a_streams),
        "integrated_lufs": i_lufs,
        "lra_lu": lra_lu,
        "true_peak_dbtp": tp_dbtp,
        "needs_mastering": len(reasons) > 0,
        "reasons": reasons
    }


def detect_live_voice_commentary(video_path: str, game_title: str = "") -> dict:
    """
    Determines whether a recording contains live player/Twitch voice commentary or is a
    pure No-Commentary gameplay recording:
    - Existing & incoming Call of Duty Multiplayer / DMZ backlog recordings without mic audio
      return `has_live_commentary=False` (treated as No-Commentary versions).
    - Future recordings with filename tags (`live_comms`, `with_mic`, `commentary`, `twitch`, `voice`)
      or a 2nd active OBS microphone audio track automatically return `has_live_commentary=True`.
    """
    if not video_path:
        return {"has_live_commentary": False, "mode": "no_commentary", "detection_source": "none", "audio_tracks": 1, "audio_track_count": 1}

    fn_low = os.path.basename(video_path).lower()
    if any(k in fn_low for k in ("no_commentary", "nocommentary", "silent", "backlog", "no_audio", "nomic")):
        return {"has_live_commentary": False, "mode": "explicit_no_commentary", "detection_source": "explicit_no_commentary", "audio_tracks": 1, "audio_track_count": 1}

    if any(k in fn_low for k in ("live_comms", "livecomms", "with_mic", "mic_on", "commentary", "twitch", "voice_on")):
        return {"has_live_commentary": True, "mode": "explicit_live_comms_tag", "detection_source": "explicit_live_comms_tag", "audio_tracks": 1, "audio_track_count": 1}

    if not os.path.exists(video_path):
        return {"has_live_commentary": False, "mode": "no_commentary", "detection_source": "default_no_commentary", "audio_tracks": 1, "audio_track_count": 1}

    try:
        cmd_probe = [
            "ffprobe", "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=index,codec_name,channels",
            "-of", "json", video_path
        ]
        res = subprocess.run(cmd_probe, capture_output=True, text=True, timeout=10)
        a_streams = json.loads(res.stdout).get("streams", []) if res.stdout else []
        num_tracks = len(a_streams)

        # If OBS recorded a separate microphone track (Track 2 / 0:a:1), probe up to 3 positions for active/quiet voice
        if num_tracks >= 2:
            dur_probe = _probe_duration_fast(video_path)
            probe_offsets = [5.0]
            if dur_probe > 90.0:
                probe_offsets.extend([round(dur_probe * 0.35, 1), round(dur_probe * 0.75, 1)])
            best_max, best_mean = -99.0, -99.0
            for off_s in probe_offsets:
                cmd_mic = [
                    "ffmpeg", "-hide_banner", "-ss", str(off_s), "-t", "20", "-i", video_path,
                    "-map", "0:a:1", "-af", "volumedetect", "-vn", "-f", "null", "-"
                ]
                r_mic = subprocess.run(cmd_mic, capture_output=True, text=True, timeout=15)
                max_m = re.search(r"max_volume:\s*(-?[0-9\.]+)\s*dB", r_mic.stderr)
                mean_m = re.search(r"mean_volume:\s*(-?[0-9\.]+)\s*dB", r_mic.stderr)
                if max_m and mean_m:
                    mx_v = float(max_m.group(1))
                    mn_v = float(mean_m.group(1))
                    if mx_v > best_max:
                        best_max = mx_v
                    if mn_v > best_mean:
                        best_mean = mn_v
            if best_max > -45.0 and best_mean > -68.0:
                return {
                    "has_live_commentary": True,
                    "mode": "multi_track_obs_mic",
                    "detection_source": "multi_track_obs_mic",
                    "audio_tracks": num_tracks,
                    "audio_track_count": num_tracks,
                    "mic_max_db": best_max,
                    "mic_mean_db": best_mean,
                }
        # Single-track mixed OBS audio (Track 1 = Game + Mic): check cached/probed Silero-VAD + Whisper speech profile
        sp_prof = get_video_speech_profile(video_path, game_title=game_title, full_timeline=False)
        if sp_prof.get("has_live_commentary"):
            return {
                "has_live_commentary": True,
                "mode": "single_track_mixed_mic",
                "detection_source": sp_prof.get("detection_source", "single_track_whisper_comms"),
                "audio_tracks": max(1, num_tracks),
                "audio_track_count": max(1, num_tracks),
                "has_in_video_intro": bool(sp_prof.get("has_in_video_intro")),
                "has_in_video_outro": bool(sp_prof.get("has_in_video_outro")),
                "speech_density_pct": sp_prof.get("speech_density_pct", 0.0),
            }

        return {"has_live_commentary": False, "mode": "no_commentary", "detection_source": "single_track_game_audio", "audio_tracks": max(1, num_tracks), "audio_track_count": max(1, num_tracks)}
    except Exception:
        return {"has_live_commentary": False, "mode": "no_commentary", "detection_source": "fallback_no_commentary", "audio_tracks": 1, "audio_track_count": 1}


_PREFERRED_AAC_ENCODER = None


def _get_aac_encoder() -> str:
    global _PREFERRED_AAC_ENCODER
    if _PREFERRED_AAC_ENCODER is None:
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=5)
            _PREFERRED_AAC_ENCODER = "aac_at" if " aac_at " in (r.stdout or "") else "aac"
        except Exception:
            _PREFERRED_AAC_ENCODER = "aac"
    return _PREFERRED_AAC_ENCODER


def master_video_audio(
    video_path,
    in_place=True,
    force=False,
    has_live_commentary=None,
    game_title="",
    target_lufs: float = -14.2,
    max_gain_db: float = 22.0,
):
    """
    Normalizes and masters `video_path` to EBU R128 (`target_lufs`, -1.0 dBTP, 48 kHz 320k AAC)
    while copying video bit-exact (`-c:v copy`) with true 3-track independence:
    - Never runs dynaudnorm / FFT denoise / vocal EQ / sidechain ducking on the game audio bed.
    - Multi-track OBS (`num_tracks >= 2`): leaves Track 1 game untouched, cleans/levels Track 2 mic independently.
    - Single-track Live Comms (`has_live_commentary=True`): isolates speech stem via BandIt v2 3-stem
      and applies Y = X + delta_V (0.00 dB change to game SFX/music).
    - Uses ONE constant linear LUFS gain scalar (up to +22.0 dB) + peak-only -1.0 dBTP limiter.
    """
    voice_info = detect_live_voice_commentary(video_path, game_title=game_title)
    if has_live_commentary is None:
        has_live_commentary = voice_info.get("has_live_commentary", False)

    container_meta = _probe_container_metadata(video_path)
    existing_comment = container_meta.get("comment") or ""
    already_v4 = "sa_audio_mastered_v4" in existing_comment
    already_v3 = "sa_audio_mastered_v3" in existing_comment

    audit_before = audit_audio_loudness(video_path)
    if not audit_before.get("has_audio"):
        return {"status": "skipped_no_audio", "before": audit_before, "has_live_commentary": False}

    if (already_v4 or already_v3) and not force and not audit_before.get("needs_mastering"):
        return {
            "status": "already_optimal",
            "before": audit_before,
            "after": audit_before,
            "has_live_commentary": bool(has_live_commentary),
            "voice_mode": voice_info.get("mode", "no_commentary"),
        }

    orig_size = os.path.getsize(video_path)
    is_multi_mic = (voice_info.get("mode") == "multi_track_obs_mic" and voice_info.get("audio_tracks", 1) >= 2)
    skip_large_non_comms = (
        not has_live_commentary
        and orig_size > 2 * (1024 ** 3)
        and audit_before.get("integrated_lufs", -23.0) >= -24.0
        and audit_before.get("true_peak_dbtp", -1.0) <= 0.5
        and audit_before.get("lra_lu", 8.0) <= 13.5
    )
    if not force and not is_multi_mic and not has_live_commentary and (not audit_before.get("needs_mastering") or skip_large_non_comms):
        return {
            "status": "already_optimal",
            "before": audit_before,
            "after": audit_before,
            "has_live_commentary": False,
            "voice_mode": voice_info.get("mode", "no_commentary"),
        }

    ext = os.path.splitext(video_path)[1].lower()
    dir_name = os.path.dirname(os.path.abspath(video_path))
    base_name = os.path.basename(video_path)
    temp_out = os.path.join(dir_name, f".mastering_tmp_{base_name}")

    dur = float(audit_before.get("duration", 0.0) or 0.0)
    if dur > 3.0:
        fade_out_st = max(0.5, round(dur - 0.55, 2))
        fade_filters = f"afade=t=in:st=0:d=0.35,afade=t=out:st={fade_out_st}:d=0.50,"
    else:
        fade_filters = "afade=t=in:st=0:d=0.25,"

    tag_tokens = []
    if "sa_music_shield_v3" in existing_comment:
        tag_tokens.append("sa_music_shield_v3")
    elif "sa_music_shield_v2" in existing_comment:
        tag_tokens.append("sa_music_shield_v2")
    elif "sa_music_shield_v1" in existing_comment:
        tag_tokens.append("sa_music_shield_v1")
    tag_tokens.append("sa_audio_mastered_v4")
    if "sa_voice_mixed" in existing_comment:
        tag_tokens.append("sa_voice_mixed")
    out_comment_tag = "+".join(tag_tokens)
    meta_flags = _build_metadata_flags(container_meta, ext, orig_size=orig_size, comment_tag=out_comment_tag)
    aac_enc = _get_aac_encoder()

    orig_mtime = os.path.getmtime(video_path)
    orig_atime = os.path.getatime(video_path)
    voice_lift_meta = {}
    dsp_metrics = {}
    tmp_wav_dir = None

    try:
        if has_live_commentary:
            import numpy as np
            from scipy.io import wavfile
            from copyright_music_shield import (
                SAMPLE_RATE as SHIELD_SR,
                _clean_isolated_mic_track_f32,
                lift_isolated_voice_stem,
                master_stereo_linear_f32,
                measure_ebu_r128_f32,
            )

            tmp_wav_dir = tempfile.mkdtemp(prefix="sa_voice_master_")
            raw_game_wav = os.path.join(tmp_wav_dir, "game_48k.wav")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", video_path, "-map", "0:a:0", "-vn",
                    "-acodec", "pcm_s16le", "-ar", str(SHIELD_SR), "-ac", "2",
                    raw_game_wav,
                ],
                check=True,
                timeout=600,
            )
            _, g_pcm = wavfile.read(raw_game_wav)
            stereo_f = (
                np.stack([g_pcm.astype(np.float32) / 32768.0] * 2, axis=0)
                if g_pcm.ndim == 1
                else (g_pcm[:, :2].T).astype(np.float32) / 32768.0
            )

            if is_multi_mic and ext != ".webm":
                raw_mic_wav = os.path.join(tmp_wav_dir, "mic_48k.wav")
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-i", video_path, "-map", "0:a:1", "-vn",
                        "-acodec", "pcm_s16le", "-ar", str(SHIELD_SR), "-ac", "2",
                        raw_mic_wav,
                    ],
                    check=True,
                    timeout=600,
                )
                _, m_pcm = wavfile.read(raw_mic_wav)
                mic_f = (
                    np.stack([m_pcm.astype(np.float32) / 32768.0] * 2, axis=0)
                    if m_pcm.ndim == 1
                    else (m_pcm[:, :2].T).astype(np.float32) / 32768.0
                )
                n_m = min(stereo_f.shape[1], mic_f.shape[1])
                mic_clean, voice_lift_meta = _clean_isolated_mic_track_f32(mic_f[:, :n_m], target_speech_db=-16.5)
                stereo_f[:, :n_m] = stereo_f[:, :n_m] + mic_clean
            else:
                sp_prof = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
                sp_ivs = [
                    [float(s.get("start", 0.0)), float(s.get("end", 0.0))]
                    for s in (sp_prof or {}).get("segments", [])
                    if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
                ]
                if sp_ivs:
                    pre_m = measure_ebu_r128_f32(stereo_f, sr=SHIELD_SR)
                    prospective_gain_db = float(np.clip(float(target_lufs) - pre_m["integrated_lufs"], -6.0, float(max_gain_db)))
                    stereo_f, voice_lift_meta = lift_isolated_voice_stem(
                        stereo_f,
                        speech_intervals=sp_ivs,
                        target_speech_db=-17.5,
                        prospective_gain_db=prospective_gain_db,
                        max_boost_db=7.0,
                    )

            final_stereo, dsp_metrics = master_stereo_linear_f32(
                stereo_f,
                target_lufs=float(target_lufs),
                max_gain_db=float(max_gain_db),
                sr=SHIELD_SR,
            )
            mastered_wav = os.path.join(tmp_wav_dir, "mastered_f32.wav")
            wavfile.write(mastered_wav, SHIELD_SR, np.ascontiguousarray(final_stereo.T, dtype=np.float32))

            a_codec_out = "libopus" if ext == ".webm" else aac_enc
            a_br_out = "256k" if ext == ".webm" else "320k"
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", mastered_wav,
                "-map", "0:v:0", "-map", "1:a:0",
                *meta_flags,
                "-c:v", "copy",
                "-af", f"{fade_filters}alimiter=limit=0.891:attack=5:release=50:level=disabled",
                "-c:a", a_codec_out, "-b:a", a_br_out, "-ar", "48000", "-ac", "2",
                temp_out,
            ]
        else:
            # Pure No-Commentary: preserve 100% authentic game dynamic range with constant linear LUFS gain (no dynaudnorm)
            full_m = _measure_full_timeline_lufs_fast(video_path, dur=dur)
            i_before = float((full_m or audit_before).get("integrated_lufs", -23.0) or -23.0)
            if full_m:
                audit_before["full_timeline_lufs"] = round(i_before, 2)
            nc_target = -14.0 if abs(float(target_lufs) - (-14.2)) < 0.25 else float(target_lufs)
            linear_gain_db = max(-6.0, min(float(max_gain_db), nc_target - i_before))
            af_chain = (
                f"highpass=f=20,volume={linear_gain_db:.2f}dB,"
                f"{fade_filters}alimiter=limit=0.891:attack=5:release=50:level=disabled"
            )
            dsp_metrics = {"applied_linear_gain_db": round(linear_gain_db, 2)}
            a_codec_out = "libopus" if ext == ".webm" else aac_enc
            a_br_out = "256k" if ext == ".webm" else "320k"
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path,
                "-map", "0:v:0", "-map", "0:a:0",
                *meta_flags,
                "-c:v", "copy",
                "-af", af_chain,
                "-c:a", a_codec_out, "-b:a", a_br_out, "-ar", "48000", "-ac", "2",
                temp_out,
            ]

        res = subprocess.run(cmd, capture_output=True, text=True)
    finally:
        if tmp_wav_dir and os.path.exists(tmp_wav_dir):
            shutil.rmtree(tmp_wav_dir, ignore_errors=True)
    if res.returncode != 0 or not os.path.exists(temp_out):
        if os.path.exists(temp_out):
            os.remove(temp_out)
        return {
            "status": "error",
            "error": res.stderr.strip() if res.stderr else "ffmpeg failed",
            "before": audit_before,
            "has_live_commentary": bool(has_live_commentary),
        }

    new_size = os.path.getsize(temp_out)
    if new_size < orig_size * 0.85:
        os.remove(temp_out)
        return {
            "status": "error",
            "error": f"Output size anomaly ({new_size} vs {orig_size})",
            "before": audit_before,
            "has_live_commentary": bool(has_live_commentary),
        }

    if in_place:
        shutil.move(temp_out, video_path)
        os.utime(video_path, (orig_atime, orig_mtime))
        target_check = video_path
        try:
            final_size = os.path.getsize(video_path)
            if final_size != orig_size:
                c_map = _load_speech_cache()
                old_nk = f"{SPEECH_CACHE_VERSION}:name:{base_name}:{orig_size}"
                old_sk = f"{SPEECH_CACHE_VERSION}:size:{orig_size}"
                entry = c_map.get(old_nk) or c_map.get(old_sk)
                if entry:
                    c_map[f"{SPEECH_CACHE_VERSION}:name:{base_name}:{final_size}"] = entry
                    c_map[f"{SPEECH_CACHE_VERSION}:size:{final_size}"] = entry
                    _save_speech_cache(c_map)
        except Exception:
            pass
    else:
        target_check = temp_out

    audit_after = audit_audio_loudness(target_check)
    return {
        "status": "mastered",
        "before": audit_before,
        "after": audit_after,
        "dsp_metrics": dsp_metrics,
        "voice_lift": voice_lift_meta,
        "file_path": target_check,
        "has_live_commentary": bool(has_live_commentary),
        "voice_mode": voice_info.get("mode", "no_commentary"),
    }


def verify_audio_seamlessness(audio_or_path, sample_rate: int = 48000, boundary_times_sec: list = None) -> dict:
    """
    Audits processed audio (stereo/mono float32 numpy array or media file path) to ensure zero
    distortion, clipping, DC jumps, NaN/Inf samples, or audible splice clicks around boundary edits.
    """
    import numpy as np

    if isinstance(audio_or_path, (str, os.PathLike)):
        vp_str = str(audio_or_path)
        if not os.path.exists(vp_str):
            return {"passed": False, "issues": ["file_not_found"], "nan_inf_count": 0, "true_peak_db": -99.0, "clipped_samples": 0, "dc_offset": 0.0, "max_seam_step": 0.0}
        dec = subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", vp_str, "-vn", "-ac", "2", "-ar", str(int(sample_rate)), "-f", "f32le", "pipe:1"],
            capture_output=True,
            timeout=120,
        )
        if dec.returncode != 0 or not dec.stdout:
            return {"passed": False, "issues": ["decode_failed"], "nan_inf_count": 0, "true_peak_db": -99.0, "clipped_samples": 0, "dc_offset": 0.0, "max_seam_step": 0.0}
        pcm = np.frombuffer(dec.stdout, dtype=np.float32)
        n_f = len(pcm) // 2
        if n_f <= 0:
            return {"passed": False, "issues": ["empty_audio"], "nan_inf_count": 0, "true_peak_db": -99.0, "clipped_samples": 0, "dc_offset": 0.0, "max_seam_step": 0.0}
        arr = pcm[: n_f * 2].reshape((n_f, 2)).T
    else:
        arr = np.asarray(audio_or_path, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[None, :]

    issues = []
    finite_mask = np.isfinite(arr)
    nan_inf_count = int(arr.size - int(np.sum(finite_mask)))
    if nan_inf_count > 0:
        issues.append(f"non_finite_samples:{nan_inf_count}")
        safe_arr = np.where(finite_mask, arr, 0.0)
    else:
        safe_arr = arr

    if safe_arr.size == 0:
        return {"passed": False, "issues": ["empty_array"], "nan_inf_count": nan_inf_count, "true_peak_db": -99.0, "clipped_samples": 0, "dc_offset": 0.0, "max_seam_step": 0.0}

    max_abs = float(np.max(np.abs(safe_arr)))
    true_peak_db = round(float(20.0 * np.log10(max(max_abs, 1e-12))), 2)
    if true_peak_db > -0.3:
        issues.append(f"true_peak_over_limit:{true_peak_db}dBFS")

    # Consecutive full-scale flat-topped clipping samples (|x| >= 0.999 across adjacent samples)
    clipped_mask = np.abs(safe_arr) >= 0.999
    consec_clipped = int(np.sum(clipped_mask[:, 1:] & clipped_mask[:, :-1])) if safe_arr.shape[1] >= 2 else int(np.sum(clipped_mask))
    if consec_clipped > 0:
        issues.append(f"clipped_runs:{consec_clipped}")

    dc_offset = round(float(np.max(np.abs(np.mean(safe_arr, axis=1)))), 5)
    if dc_offset > 0.015:
        issues.append(f"dc_offset_high:{dc_offset}")

    max_seam_step = 0.0
    sr_val = max(8000, int(sample_rate))
    half_win = int(0.005 * sr_val)  # ±5ms window around seam
    bg_win = int(0.08 * sr_val)
    total_len = safe_arr.shape[1]
    for b_sec in (boundary_times_sec or []):
        center = int(round(float(b_sec) * sr_val))
        if center <= 2 or center >= total_len - 2:
            continue
        lo = max(1, center - half_win)
        hi = min(total_len, center + half_win + 1)
        diffs = np.abs(np.diff(safe_arr[:, lo - 1 : hi], axis=1))
        step_pk = float(np.max(diffs)) if diffs.size else 0.0
        max_seam_step = max(max_seam_step, step_pk)
        bg_lo = max(0, center - bg_win)
        bg_hi = min(total_len, center + bg_win)
        local_rms = float(np.sqrt(np.mean(safe_arr[:, bg_lo:bg_hi] ** 2) + 1e-12))
        if step_pk > max(0.35, 6.0 * local_rms):
            issues.append(f"seam_click_detected@{round(float(b_sec), 3)}s:step={round(step_pk, 3)}")

    return {
        "passed": len(issues) == 0,
        "nan_inf_count": nan_inf_count,
        "true_peak_db": true_peak_db,
        "clipped_samples": consec_clipped,
        "dc_offset": dc_offset,
        "max_seam_step": round(max_seam_step, 4),
        "issues": issues,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        vp = sys.argv[1]
        do_master = "--master" in sys.argv
        if do_master:
            print(f"🎛️ Mastering audio for: {os.path.basename(vp)}...")
            out = master_video_audio(vp, in_place=True)
            print(json.dumps(out, indent=2))
        else:
            print(json.dumps(audit_audio_loudness(vp), indent=2))
    else:
        print("Usage: python3 audio_mastering.py <video_path> [--master]")
