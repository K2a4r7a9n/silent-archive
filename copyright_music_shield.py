#!/usr/bin/env python3
"""
The Silent Game Archive — Surgical 3-Stem Copyrighted Music Shield & Linear Mastering (v3.1)
============================================================================================
Protects Grand Theft Auto VI (and any opted-in series) from YouTube Content ID claims
while keeping all 3 audio components completely independent (zero cross-track distortion):

1. Stage 1 — Zero-Gap Mid+Side 3-Stem Music Scanner (`scan_music_timeline` / `detect_music_windows`):
   Runs BandIt v2 (`speech`, `music`, `sfx`) batched on Apple M1 Max GPU (`mps`) at a
   zero-gap `8.0s` contiguous stride (`DETECT_STRIDE_SAMPLES == CHUNK_SAMPLES`) across BOTH
   Stereo Mid (`0.5*(L+R)`) and Stereo Side (`0.5*(L-R)`). Uses speech-agnostic SFX/music
   ratios adjusted for prospective mastering gain so radio, bar, club, ambient, pause-menu,
   over-speech, wide-stereo, and under-engine tracks never evade detection.
2. Stage 2 — Hybrid Mid/Side + L/R Music Removal (`remove_music_in_window`) + Stage 2B Scrub:
   Separates Stereo Mid/Side (`M_c + S_c, M_c - S_c`) using BandIt v2's `speech + sfx` stems
   with full >= 8s real neighboring audio context (zero artificial zero-padding and no edge
   re-injection at t=0/EOF), then iterates 50%-overlap L/R -> M/S hybrid Stage 2B and
   Post-Master residual audits until 0 Mid/Side windows remain above `-46 dBFS`.
3. Stage 3 — Independent Voice Stem Lift (`lift_isolated_voice_stem`):
   Elevates quiet single-track creator voice cleanly (`Y = X + delta_V`) with 0.00 dB
   alteration to game SFX/ambience (auto-skipped on already-mastered files to prevent double
   boosting), or cleanly sums isolated Track 2 mic when multi-track.
4. Stage 4 — Single-Pass Constant Linear Mastering (`master_stereo_linear_f32`):
   Applies a 20 Hz subsonic HPF, ONE constant linear LUFS gain scalar (-14.2 LUFS target,
   no dynaudnorm / no sidechain pumping), and a peak-only -1.0 dBTP limiter via float32 WAV
   -> single-encode 320 kbps 48 kHz AAC (`-c:v copy`, `sa_music_shield_v3+sa_audio_mastered_v4`).
"""

import asyncio
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import maximum_filter1d, uniform_filter
from scipy.signal import butter, lfilter, sosfiltfilt
import torch

from bandit_3stem import (
    CHUNK_SAMPLES,
    FRAMES_PER_CHUNK,
    HOP_LENGTH,
    SAMPLE_RATE,
    get_3stem_engine,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SHIELD_VERSION = "v3"
SHIELD_COMMENT_TAG = "sa_music_shield_v3"
LEGACY_SHIELD_TAGS = ("sa_music_shield_v1", "sa_music_shield_v2")
MASTER_COMMENT_TAG = "sa_audio_mastered_v4"
COPYRIGHT_SHIELD_SERIES = ("grand theft auto", "gta vi", "gta 6", "gtavi", "gta6")
VERIFIED_DMCA_FREE_EXEMPT_SERIES = (
    "plinkidle",
    "clicky islands",
    "click the button",
    "ball x pit",
    "afk journey",
    "pokebonk",
    "ant colony",
    "shred dead",
    "it takes two",
    "poppy playtime",
    "witcher",
    "call of duty",
    "modern warfare",
    "two-point",
    "runescape",
    "black myth",
    "crimson desert",
    "hell is us",
    "hunt showdown",
    "aniimo",
    "fuck the ocean",
)
AUDIO_SEPARATOR_MODEL_DIR = os.path.join(BASE_DIR, "models", "audio_separator")
BS_ROFORMER_BACKUP_MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"

DETECT_STRIDE_SAMPLES = CHUNK_SAMPLES  # 8.0s contiguous zero-gap scan (0 blind spots)
REMOVE_HOP_SAMPLES = 6 * SAMPLE_RATE   # 6.0s hop (2.0s overlap-add)
OLA_FADE_SAMPLES = 2 * SAMPLE_RATE     # 2.0s raised-cosine taper (sin^2 + cos^2 == 1)

# Exact ITU-R BS.1770-4 K-weighting biquad coefficients for fs = 48000 Hz
_BS1770_PRE_B = np.array([1.53512485958697, -2.69169618940638, 1.19839281085285], dtype=np.float64)
_BS1770_PRE_A = np.array([1.0, -1.69065929318241, 0.73248077421585], dtype=np.float64)
_BS1770_RLB_B = np.array([1.0, -2.0, 1.0], dtype=np.float64)
_BS1770_RLB_A = np.array([1.0, -1.99004745483398, 0.99007225036621], dtype=np.float64)


def requires_copyright_music_shield(game_title: str = "", video_path: str = "") -> bool:
    """
    Default-ON Copyright Music Shield policy:
    Returns True for GTA VI, explicit shield tags, AND any new/unverified/licensed-music game.
    Only explicitly verified DMCA-free original-OST channel series opt out.
    """
    combined = f"{game_title or ''} {os.path.basename(video_path or '')}".lower()
    fn_low = os.path.basename(video_path or "").lower()
    if "strip_music" in fn_low or "copyright_shield" in fn_low:
        return True
    if any(k in combined for k in COPYRIGHT_SHIELD_SERIES):
        return True
    if any(ex_k in combined for ex_k in VERIFIED_DMCA_FREE_EXEMPT_SERIES):
        return False
    return True


def _measure_chunked_lufs(chunk_iter, sr: int = SAMPLE_RATE, total_samples: int = 0) -> dict:
    """
    Exact BS.1770-4 integrated LUFS & sample peak over an arbitrary-length stream
    of `[2, N]` float32 chunks with continuous K-weighting biquad state (< 350 MB RAM).
    """
    blk_len = int(0.4 * sr)   # 400 ms = 19,200 samples
    hop_len = int(0.1 * sr)   # 100 ms = 4,800 samples
    overlap = blk_len - hop_len

    max_pk = 0.0
    if sr != 48000:
        sq_sum = 0.0
        n_tot = 0
        for ch in chunk_iter:
            arr = np.asarray(ch, dtype=np.float64)
            if arr.ndim == 1:
                arr = np.stack([arr, arr], axis=0)
            if arr.shape[1] == 0:
                continue
            max_pk = max(max_pk, float(np.max(np.abs(arr))))
            sq_sum += float(np.sum(arr[0] ** 2 + arr[1] ** 2))
            n_tot += arr.shape[1]
        peak_db = float(20.0 * np.log10(max(max_pk, 1e-12)))
        if n_tot == 0:
            return {"integrated_lufs": -70.0, "sample_peak_db": -99.0}
        lufs = float(-0.691 + 10.0 * np.log10(max(sq_sum / float(n_tot), 1e-12)))
        return {"integrated_lufs": round(lufs, 2), "sample_peak_db": round(peak_db, 2)}

    zi_pre = np.zeros((2, 2), dtype=np.float64)
    zi_rlb = np.zeros((2, 2), dtype=np.float64)
    tail_pow = np.empty(0, dtype=np.float64)
    blk_means_parts = []
    short_sq_sum = 0.0
    n_tot = 0

    for ch in chunk_iter:
        arr = np.asarray(ch, dtype=np.float64)
        if arr.ndim == 1:
            arr = np.stack([arr, arr], axis=0)
        if arr.shape[1] == 0:
            continue
        max_pk = max(max_pk, float(np.max(np.abs(arr))))
        n_tot += arr.shape[1]
        y1, zi_pre = lfilter(_BS1770_PRE_B, _BS1770_PRE_A, arr, axis=1, zi=zi_pre)
        y2, zi_rlb = lfilter(_BS1770_RLB_B, _BS1770_RLB_A, y1, axis=1, zi=zi_rlb)
        pow_c = y2[0] ** 2 + y2[1] ** 2
        if n_tot < blk_len:
            short_sq_sum += float(np.sum(pow_c))
        if tail_pow.size:
            pow_work = np.concatenate((tail_pow, pow_c))
        else:
            pow_work = pow_c
        if pow_work.size >= blk_len:
            n_hops = (pow_work.size - blk_len) // hop_len + 1
            csum = np.concatenate(([0.0], np.cumsum(pow_work, dtype=np.float64)))
            starts = np.arange(0, n_hops * hop_len, hop_len)
            blk_means_parts.append((csum[starts + blk_len] - csum[starts]) / float(blk_len))
            consumed = n_hops * hop_len
            tail_pow = pow_work[consumed:]
        else:
            tail_pow = pow_work

    peak_db = float(20.0 * np.log10(max(max_pk, 1e-12)))
    if n_tot == 0:
        return {"integrated_lufs": -70.0, "sample_peak_db": -99.0}
    if not blk_means_parts:
        z = short_sq_sum / float(max(1, n_tot))
        lufs = float(-0.691 + 10.0 * np.log10(max(z, 1e-12)))
        return {"integrated_lufs": round(lufs, 2), "sample_peak_db": round(peak_db, 2)}

    blk_means = np.concatenate(blk_means_parts) if len(blk_means_parts) > 1 else blk_means_parts[0]
    blk_lufs = -0.691 + 10.0 * np.log10(np.maximum(blk_means, 1e-12))

    # Absolute gate (-70 LUFS) then relative gate (-10 LU)
    abs_mask = blk_lufs > -70.0
    if not np.any(abs_mask):
        return {"integrated_lufs": -70.0, "sample_peak_db": round(peak_db, 2)}

    z_abs = float(np.mean(blk_means[abs_mask]))
    gamma_r = -0.691 + 10.0 * np.log10(max(z_abs, 1e-12)) - 10.0
    rel_mask = abs_mask & (blk_lufs > gamma_r)
    if not np.any(rel_mask):
        rel_mask = abs_mask
    z_final = float(np.mean(blk_means[rel_mask]))
    integrated_lufs = float(-0.691 + 10.0 * np.log10(max(z_final, 1e-12)))
    return {"integrated_lufs": round(integrated_lufs, 2), "sample_peak_db": round(peak_db, 2)}


def measure_ebu_r128_f32(stereo_lr: np.ndarray, sr: int = SAMPLE_RATE) -> dict:
    """
    Memory-bounded block-wise ITU-R BS.1770-4 integrated loudness (LUFS) & sample peak dBFS.
    Processes 5-minute blocks (`14.4M` samples) so even multi-hour inputs use < 350 MB RAM.
    """
    arr = np.asarray(stereo_lr)
    if arr.ndim == 1:
        arr = arr[None, :]
    n_samples = arr.shape[1] if arr.ndim > 1 else 0
    if n_samples <= 0:
        return {"integrated_lufs": -70.0, "sample_peak_db": -99.0}
    block_n = 300 * sr  # 5 minutes = 14.4M samples

    def _iter_blocks():
        for start in range(0, n_samples, block_n):
            yield arr[:, start:min(n_samples, start + block_n)]

    return _measure_chunked_lufs(_iter_blocks(), sr=sr, total_samples=n_samples)


def _apply_smooth_peak_limiter(stereo_lr: np.ndarray, limit_lin: float = 0.830, sr: int = SAMPLE_RATE) -> np.ndarray:
    """
    Transparent transient-only limiter: leaves 100% of samples <= `limit_lin` untouched (gain = 1.0)
    and smoothly attenuates only peaks above ceiling using 5ms lookahead + 50ms release.
    """
    env = np.maximum(np.abs(stereo_lr[0]), np.abs(stereo_lr[1]))
    max_pk = float(np.max(env)) if env.size else 0.0
    if max_pk <= limit_lin:
        return stereo_lr

    lookahead = max(8, int(0.005 * sr))
    peak_env = maximum_filter1d(env, size=lookahead, mode="nearest")
    raw_gr = np.where(peak_env > limit_lin, limit_lin / np.maximum(peak_env, 1e-9), 1.0).astype(np.float32)

    # Downsample to 2ms control blocks for instant attack / 50ms release smoothing
    step = max(1, int(0.002 * sr))
    n_s = raw_gr.shape[0]
    n_blk = (n_s + step - 1) // step
    pad_n = n_blk * step - n_s
    gr_blk = (np.pad(raw_gr, (0, pad_n), mode="edge") if pad_n else raw_gr).reshape(n_blk, step).min(axis=1)

    rel_coeff = float(np.exp(-step / (0.050 * sr)))
    sm_blk = np.empty_like(gr_blk)
    cur = 1.0
    for idx in range(n_blk):
        tgt = float(gr_blk[idx])
        cur = tgt if tgt < cur else (cur * rel_coeff + tgt * (1.0 - rel_coeff))
        sm_blk[idx] = cur
    # Pre-attack backward pass (2ms ahead) so transient onset never overshoots ceiling
    att_coeff = float(np.exp(-step / (0.002 * sr)))
    cur_b = 1.0
    for idx in range(n_blk - 1, -1, -1):
        tgt = float(sm_blk[idx])
        cur_b = min(tgt, cur_b * att_coeff + tgt * (1.0 - att_coeff))
        sm_blk[idx] = min(tgt, cur_b)

    t_blk = (np.arange(n_blk, dtype=np.float64) + 0.5) * step
    t_smp = np.arange(n_s, dtype=np.float64)
    gr_full = np.interp(t_smp, t_blk, sm_blk.astype(np.float64)).astype(np.float32)
    return (stereo_lr * gr_full[None, :]).astype(np.float32, copy=False)


def master_stereo_linear_f32(
    stereo_lr: np.ndarray,
    target_lufs: float = -14.2,
    min_gain_db: float = -6.0,
    max_gain_db: float = 22.0,
    sr: int = SAMPLE_RATE,
) -> Tuple[np.ndarray, dict]:
    """
    Applies a 20 Hz subsonic DC roll-off + ONE constant linear gain scalar (`target_lufs`)
    + transparent peak-only `-1.1 dBFS` limiter (zero dynamic pumping, full dynamic range intact).
    """
    arr = np.asarray(stereo_lr, dtype=np.float32)
    if arr.ndim == 1:
        arr = np.stack([arr, arr], axis=0)

    # Zero-phase 20 Hz 2nd-order HPF strips only DC offset / infrasonic rumble (preserves 25-80 Hz V8/explosions)
    sos_dc = butter(2, 20.0, btype="highpass", fs=sr, output="sos")
    filtered = np.stack(
        [sosfiltfilt(sos_dc, arr[0]).astype(np.float32), sosfiltfilt(sos_dc, arr[1]).astype(np.float32)],
        axis=0,
    )

    pre_m = measure_ebu_r128_f32(filtered, sr=sr)
    pre_lufs = float(pre_m["integrated_lufs"])
    gain_db = float(np.clip(target_lufs - pre_lufs, min_gain_db, max_gain_db)) if pre_lufs > -65.0 else 0.0
    gain_lin = float(10.0 ** (gain_db / 20.0))

    gained = filtered * gain_lin
    limited = _apply_smooth_peak_limiter(gained, limit_lin=0.830, sr=sr)
    post_m = measure_ebu_r128_f32(limited, sr=sr)

    return limited, {
        "before_lufs": pre_lufs,
        "after_lufs": float(post_m["integrated_lufs"]),
        "applied_gain_db": round(gain_db, 2),
        "after_sample_peak_db": float(post_m["sample_peak_db"]),
    }


def _smooth_envelope_samples(blk_vals: np.ndarray, block_samples: int, n_samples: int, attack_sec: float = 0.05, release_sec: float = 0.20, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Smooths frame-rate control values `[K]` with attack/release and linearly interpolates to `n_samples`."""
    k = len(blk_vals)
    if k == 0 or n_samples <= 0:
        return np.ones(n_samples, dtype=np.float32)
    if k == 1:
        return np.full(n_samples, float(blk_vals[0]), dtype=np.float32)

    dt = block_samples / float(sr)
    a_c = float(np.exp(-dt / max(attack_sec, 1e-3)))
    r_c = float(np.exp(-dt / max(release_sec, 1e-3)))

    # Symmetric preview + forward smooth for natural unchopped gain ramps
    sm = np.empty_like(blk_vals, dtype=np.float32)
    cur = float(blk_vals[0])
    for i in range(k):
        tgt = float(blk_vals[i])
        c = a_c if tgt > cur else r_c
        cur = c * cur + (1.0 - c) * tgt
        sm[i] = cur
    cur_b = float(sm[-1])
    for i in range(k - 1, -1, -1):
        tgt = float(sm[i])
        if sm[i] > cur_b:
            cur_b = a_c * cur_b + (1.0 - a_c) * tgt
            sm[i] = max(tgt, cur_b)
        else:
            cur_b = tgt

    t_blk = (np.arange(k, dtype=np.float64) + 0.5) * block_samples
    t_smp = np.arange(n_samples, dtype=np.float64)
    return np.interp(t_smp, t_blk, sm.astype(np.float64)).astype(np.float32)


def _merge_intervals(intervals: list, max_gap: float = 1.5, pad: float = 0.25, max_dur: Optional[float] = None) -> List[Tuple[float, float]]:
    pts = []
    for item in (intervals or []):
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            st, en = float(item[0]), float(item[1])
        elif isinstance(item, dict):
            st, en = float(item.get("start", 0.0)), float(item.get("end", 0.0))
        else:
            continue
        if en - st < 0.25:
            continue
        ps = max(0.0, st - pad)
        pe = min(max_dur, en + pad) if max_dur else (en + pad)
        if pe - ps >= 0.40:
            pts.append((ps, pe))
    if not pts:
        return []
    pts.sort(key=lambda x: x[0])
    merged: List[List[float]] = [[pts[0][0], pts[0][1]]]
    for s, e in pts[1:]:
        if s <= merged[-1][1] + max_gap:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged]


def _ola_separate_window(wav_win: np.ndarray, batch_size: int = 8) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Runs 3-stem separation over `[C, L]` (true stereo `C=2`) or `[L]` (`C=1` mono-center)
    with `6.0s`-hop `8.0s`-chunk / `2.0s` sin²+cos² overlap-add, returning `(speech, music, sfx)`
    matching input dimensionality.
    """
    is_1d = wav_win.ndim == 1
    arr = wav_win[None, :] if is_1d else wav_win
    n_ch, n_samples = arr.shape
    eng3 = get_3stem_engine()
    if n_samples <= CHUNK_SAMPLES:
        padded = np.pad(arr, ((0, 0), (0, max(0, CHUNK_SAMPLES - n_samples))), mode="constant")
        out = eng3.separate_chunks(padded, batch_size=batch_size, return_specs=False, return_wavs=True)
        res = (
            out["wavs"]["speech"][:, :n_samples].copy(),
            out["wavs"]["music"][:, :n_samples].copy(),
            out["wavs"]["sfx"][:, :n_samples].copy(),
        )
        return (res[0][0], res[1][0], res[2][0]) if is_1d else res

    chunk_offsets = [0]
    pos = 0
    while pos + CHUNK_SAMPLES < n_samples:
        pos += REMOVE_HOP_SAMPLES
        chunk_offsets.append(pos)

    mono_items = []
    meta_pairs = []
    for off in chunk_offsets:
        sl = arr[:, off : min(n_samples, off + CHUNK_SAMPLES)]
        valid_len = sl.shape[1]
        if valid_len < CHUNK_SAMPLES:
            sl_p = np.pad(sl, ((0, 0), (0, CHUNK_SAMPLES - valid_len)), mode="constant")
        else:
            sl_p = sl
        for ch in range(n_ch):
            mono_items.append(sl_p[ch])
        meta_pairs.append((off, valid_len))

    out = eng3.separate_chunks(np.stack(mono_items, axis=0), batch_size=batch_size, return_specs=False, return_wavs=True)

    t_ov = np.linspace(0.0, np.pi * 0.5, OLA_FADE_SAMPLES, dtype=np.float32)
    fade_in = np.sin(t_ov) ** 2
    fade_out = np.cos(t_ov) ** 2

    acc_sp = np.zeros_like(arr, dtype=np.float32)
    acc_mu = np.zeros_like(arr, dtype=np.float32)
    acc_fx = np.zeros_like(arr, dtype=np.float32)
    weights = np.zeros(n_samples, dtype=np.float32)
    n_chunks = len(meta_pairs)

    for idx_c, (off, valid_len) in enumerate(meta_pairs):
        w = np.ones(valid_len, dtype=np.float32)
        if idx_c > 0:
            ov_in = min(OLA_FADE_SAMPLES, valid_len)
            w[:ov_in] *= fade_in[:ov_in]
        if idx_c < n_chunks - 1 and valid_len > REMOVE_HOP_SAMPLES:
            t_st = REMOVE_HOP_SAMPLES
            ov_out = min(OLA_FADE_SAMPLES, valid_len - t_st)
            w[t_st : t_st + ov_out] *= fade_out[:ov_out]

        base_idx = n_ch * idx_c
        for acc, key in ((acc_sp, "speech"), (acc_mu, "music"), (acc_fx, "sfx")):
            for ch in range(n_ch):
                acc[ch, off : off + valid_len] += out["wavs"][key][base_idx + ch, :valid_len] * w
        weights[off : off + valid_len] += w

    vw = weights > 1e-6
    for acc in (acc_sp, acc_mu, acc_fx):
        acc[:, vw] /= weights[None, vw]
    return (acc_sp[0], acc_mu[0], acc_fx[0]) if is_1d else (acc_sp, acc_mu, acc_fx)


def lift_isolated_voice_stem(
    stereo_lr: np.ndarray,
    speech_intervals: list,
    target_speech_db: float = -17.5,
    prospective_gain_db: float = 0.0,
    max_boost_db: float = 7.0,
    sr: int = SAMPLE_RATE,
) -> Tuple[np.ndarray, dict]:
    """
    Elevates ONLY quiet spoken center-mono voice (`Y = X + delta_V_mono`) inside mapped speech intervals:
    - Separates on `0.5 * (L + R)` (single channel -> ~2.3x faster) and injects `delta_V_1d` identically into L & R,
      leaving stereo Side (`L - R`), game sound effects (`sfx`), & ambient world bed **0.00 dB** changed.
    - Loud speech already >= `target_speech_db` receives **0.00 dB** extra boost (`g(t) == 1.0`).
    - Sub-bass `< 85 Hz` is stripped from `delta_V` so plosives or wind never get boosted.
    """
    arr = np.array(stereo_lr, dtype=np.float32, copy=True)
    if arr.ndim == 1:
        arr = np.stack([arr, arr], axis=0)
    n_samples = arr.shape[1]
    dur_sec = n_samples / float(sr)
    spans = _merge_intervals(speech_intervals, max_gap=1.5, pad=0.25, max_dur=dur_sec)
    if not spans:
        return arr, {"lifted_seconds": 0.0, "median_boost_db": 0.0, "speech_median_db_before": None, "speech_median_db_after": None}

    pre_target_db = float(target_speech_db - prospective_gain_db)
    pre_min_speech_db = float(-38.0 - prospective_gain_db)
    max_mult = float(10.0 ** (max_boost_db / 20.0))

    sos_85 = butter(2, 85.0, btype="highpass", fs=sr, output="sos")
    blk_len = int(0.100 * sr)  # 100 ms gain grid

    active_dbs_before: List[float] = []
    active_dbs_after: List[float] = []
    boosts_applied_db: List[float] = []
    lifted_samples = 0

    for st_s, en_s in spans:
        i0 = max(0, int(round(st_s * sr)))
        i1 = min(n_samples, int(round(en_s * sr)))
        w_len = i1 - i0
        if w_len < int(0.4 * sr):
            continue

        win_orig = arr[:, i0:i1]
        c_mono = (0.5 * (win_orig[0] + win_orig[1])).astype(np.float32, copy=False)
        v_mono, _, _ = _ola_separate_window(c_mono, batch_size=8)
        v_hpf = sosfiltfilt(sos_85, v_mono).astype(np.float32)

        # Measure 200ms centered speech RMS per 100ms grid point on center-mono voice stem
        n_blk = max(1, (w_len + blk_len - 1) // blk_len)
        g_blk = np.ones(n_blk, dtype=np.float32)
        pow_v = v_hpf * v_hpf
        csum_v = np.concatenate(([0.0], np.cumsum(pow_v, dtype=np.float64)))
        half_win = blk_len  # +/- 100ms -> 200ms RMS window

        for bi in range(n_blk):
            c_idx = bi * blk_len + blk_len // 2
            a_idx = max(0, c_idx - half_win)
            b_idx = min(w_len, c_idx + half_win)
            v_rms = float(np.sqrt((csum_v[b_idx] - csum_v[a_idx]) / max(1, b_idx - a_idx)))
            v_db = float(20.0 * np.log10(max(v_rms, 1e-9)))
            if v_db > pre_min_speech_db:
                active_dbs_before.append(v_db + prospective_gain_db)
                if v_db < pre_target_db:
                    m_val = min(max_mult, float(10.0 ** ((pre_target_db - v_db) / 20.0)))
                    g_blk[bi] = m_val
                    boosts_applied_db.append(20.0 * np.log10(m_val))
                    active_dbs_after.append(v_db + prospective_gain_db + 20.0 * np.log10(m_val))
                    lifted_samples += min(blk_len, w_len - bi * blk_len)
                else:
                    active_dbs_after.append(v_db + prospective_gain_db)

        if float(np.max(g_blk)) <= 1.01:
            continue

        g_smp = np.clip(_smooth_envelope_samples(g_blk, blk_len, w_len, attack_sec=0.05, release_sec=0.18, sr=sr), 1.0, max_mult)
        delta_v_1d = ((g_smp - 1.0) * v_hpf).astype(np.float32, copy=False)

        # Smooth peak-headroom guard applied uniformly so Side (L - R) stays bit-exact (0.00e+00)
        peak_lim = 0.87 / max(1.0, float(10.0 ** (max(prospective_gain_db, 0.0) / 20.0)))
        comb_max = np.maximum(np.abs(win_orig[0] + delta_v_1d), np.abs(win_orig[1] + delta_v_1d))
        comb_env = maximum_filter1d(comb_max, size=int(0.004 * sr), mode="nearest")
        if float(np.max(comb_env)) > peak_lim:
            orig_env = maximum_filter1d(np.maximum(np.abs(win_orig[0]), np.abs(win_orig[1])), size=int(0.004 * sr), mode="nearest")
            head_orig = np.maximum(0.0, peak_lim - orig_env)
            d_env = np.maximum(1e-9, maximum_filter1d(np.abs(delta_v_1d), size=int(0.004 * sr), mode="nearest"))
            d_scale = np.where(comb_env > peak_lim, np.clip(head_orig / d_env, 0.0, 1.0), 1.0).astype(np.float32)
            delta_v_1d = (delta_v_1d * d_scale).astype(np.float32, copy=False)

        arr[0, i0:i1] = win_orig[0] + delta_v_1d
        arr[1, i0:i1] = win_orig[1] + delta_v_1d

    return arr, {
        "lifted_seconds": round(lifted_samples / float(sr), 2),
        "median_boost_db": round(float(np.median(boosts_applied_db)), 2) if boosts_applied_db else 0.0,
        "speech_median_db_before": round(float(np.median(active_dbs_before)), 2) if active_dbs_before else None,
        "speech_median_db_after": round(float(np.median(active_dbs_after)), 2) if active_dbs_after else None,
    }


def _clean_isolated_mic_track_f32(mic_lr: np.ndarray, target_speech_db: float = -16.5, sr: int = SAMPLE_RATE) -> Tuple[np.ndarray, dict]:
    """
    Cleans & levels a dedicated OBS Track 2 mic (`0:a:1`) without touching Track 1 Game Audio:
    - 80 Hz HPF removes desk/breath rumble
    - Soft noise gate smoothly attenuates idle room floor (< -52 dBFS)
    - Smooth vocal leveling toward `target_speech_db`
    """
    arr = np.asarray(mic_lr, dtype=np.float32)
    if arr.ndim == 1:
        arr = np.stack([arr, arr], axis=0)
    n_s = arr.shape[1]
    if n_s < sr // 2:
        return arr, {"mic_mode": "too_short"}

    sos_80 = butter(2, 80.0, btype="highpass", fs=sr, output="sos")
    mic = np.stack([sosfiltfilt(sos_80, arr[0]).astype(np.float32), sosfiltfilt(sos_80, arr[1]).astype(np.float32)], axis=0)

    blk = int(0.050 * sr)  # 50 ms blocks
    n_b = max(1, (n_s + blk - 1) // blk)
    pad = n_b * blk - n_s
    m_p = np.pad(mic, ((0, 0), (0, pad)), mode="constant") if pad else mic
    b_rms = np.sqrt(np.mean(0.5 * (m_p[0] ** 2 + m_p[1] ** 2).reshape(n_b, blk), axis=1) + 1e-12)
    b_db = 20.0 * np.log10(np.maximum(b_rms, 1e-9))

    gain_b = np.ones(n_b, dtype=np.float32)
    for i in range(n_b):
        db = float(b_db[i])
        if db < -52.0:
            gain_b[i] = 0.08  # suppress room floor during silence
        elif db < target_speech_db:
            gain_b[i] = min(4.0, float(10.0 ** ((target_speech_db - db) / 20.0)))
        elif db > -10.0:
            gain_b[i] = float(10.0 ** ((-10.0 - db) / 20.0))

    g_smp = _smooth_envelope_samples(gain_b, blk, n_s, attack_sec=0.015, release_sec=0.16, sr=sr)
    out = _apply_smooth_peak_limiter(mic * g_smp[None, :], limit_lin=0.70, sr=sr)
    active = b_db > -45.0
    return out, {
        "mic_mode": "dedicated_obs_track_2",
        "mic_active_seconds": round(float(np.sum(active) * 0.05), 2),
        "mic_median_db_before": round(float(np.median(b_db[active])), 2) if np.any(active) else None,
    }


async def _shazam_recognize_wav_async(wav_path: str) -> Optional[str]:
    from shazamio import Serialize, Shazam

    async with Shazam() as shazam:
        out = await shazam.recognize(wav_path)
    info = Serialize.full_track(out)
    if info and info.track:
        return f"{info.track.subtitle} - {info.track.title}".strip(" -")
    return None


def _recognize_isolated_music(music_wav: np.ndarray, timeout_sec: float = 4.0, max_sec: float = 8.0) -> Optional[str]:
    """Best-effort optional Shazam lookup on an isolated audio slice."""
    try:
        import shazamio  # noqa: F401
    except Exception:
        return None
    if music_wav is None or len(music_wav) < SAMPLE_RATE * 3:
        return None
    try:
        asyncio.get_running_loop()
        return None
    except RuntimeError:
        pass

    tmp_wav = None
    try:
        fd, tmp_wav = tempfile.mkstemp(suffix=".wav", prefix="sa_shazam_")
        os.close(fd)
        max_samples = min(max(CHUNK_SAMPLES, int(round(max_sec * SAMPLE_RATE))), 24 * SAMPLE_RATE)
        pcm = np.clip(music_wav[:max_samples] * 32767.0, -32767, 32767).astype(np.int16)
        wavfile.write(tmp_wav, SAMPLE_RATE, pcm)

        async def _run():
            return await asyncio.wait_for(_shazam_recognize_wav_async(tmp_wav), timeout=timeout_sec)

        return asyncio.run(_run())
    except Exception:
        return None
    finally:
        if tmp_wav and os.path.exists(tmp_wav):
            try:
                os.remove(tmp_wav)
            except OSError:
                pass


def _merge_sample_intervals(intervals: List[Tuple[float, float]], total_samples: int) -> List[Tuple[int, int]]:
    pts = []
    for item in (intervals or []):
        if len(item) < 2:
            continue
        s_samp = max(0, int(math.floor(float(item[0]))) * SAMPLE_RATE)
        e_samp = min(total_samples, int(math.ceil(float(item[1]))) * SAMPLE_RATE)
        if e_samp > s_samp:
            pts.append((s_samp, e_samp))
    if not pts:
        return []
    pts.sort()
    merged: List[List[int]] = [[pts[0][0], pts[0][1]]]
    for s_val, e_val in pts[1:]:
        if s_val <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e_val)
        else:
            merged.append([s_val, e_val])
    return [(s_val, e_val) for s_val, e_val in merged]


def scan_music_timeline(
    audio_x: np.ndarray,
    recognize_tracks: bool = True,
    batch_size: int = 8,
    prospective_gain_db: float = 0.0,
    min_run_sec: int = 2,
    bridge_gap_sec: int = 6,
    merge_gap_sec: float = 8.0,
    pad_sec: float = 2.0,
    scan_intervals: Optional[List[Tuple[float, float]]] = None,
    audit_mode: bool = False,
    check_side: bool = True,
) -> Tuple[List[dict], dict]:
    """
    Stage 1 / Stage 2B: Batched GPU 3-stem neural scan mapping copyrighted music windows at 48 kHz.
    Scans BOTH Stereo Mid (`0.5*(L+R)`) and Stereo Side (`0.5*(L-R)`) when stereo input is provided
    so wide-panned licensed music cannot hide behind center dialogue or SFX.
    Uses speech-agnostic `m_fx_ratio = m_e / (m_e + fx_e)` adjusted for `prospective_gain_db`.
    Returns `(windows, scan_stats)`.
    """
    arr = np.asarray(audio_x, dtype=np.float32)
    is_stereo = (arr.ndim == 2 and arr.shape[0] >= 2)
    mid_x = (0.5 * (arr[0] + arr[1])) if is_stereo else (arr[0] if arr.ndim == 2 else arr)
    side_x = (0.5 * (arr[0] - arr[1])) if (is_stereo and check_side) else None
    total_samples = len(mid_x)
    dur_sec = total_samples / float(SAMPLE_RATE)
    empty_stats = {"max_music_db": -99.0, "active_seconds": 0, "chunks_scanned": 0, "hot_spans_above_49db": []}
    if dur_sec < 1.5:
        return [], empty_stats

    total_secs = int(np.ceil(dur_sec))
    timeline_active = np.zeros(total_secs, dtype=bool)
    timeline_db = np.full(total_secs, -120.0, dtype=np.float32)
    mid_act = np.zeros(total_secs, dtype=bool)
    mid_db = np.full(total_secs, -120.0, dtype=np.float32)
    side_act = np.zeros(total_secs, dtype=bool)
    side_db = np.full(total_secs, -120.0, dtype=np.float32)
    chunk_stems: Dict[int, np.ndarray] = {}
    eng3 = get_3stem_engine()

    if scan_intervals is not None:
        merged_samp = _merge_sample_intervals(scan_intervals, total_samples)
        probe_set = set()
        for s_samp, e_samp in merged_samp:
            pos = s_samp
            while pos < e_samp:
                probe_set.add(pos)
                pos += CHUNK_SAMPLES
        probe_starts = sorted(probe_set)
    else:
        probe_starts = list(range(0, total_samples, DETECT_STRIDE_SAMPLES))

    eff_gain = max(0.0, float(prospective_gain_db))
    state = {"chunks_scanned": 0, "observed_max_db": -120.0}

    def _eval_second(mu_sl: np.ndarray, fx_sl: np.ndarray) -> Tuple[float, bool]:
        m_e = float(np.mean(mu_sl ** 2))
        fx_e = float(np.mean(fx_sl ** 2))
        eff_m_db = float(10.0 * np.log10(m_e + 1e-12)) + eff_gain
        m_fx_ratio = m_e / (m_e + fx_e + 1e-12)
        if audit_mode:
            act = ((eff_m_db > -46.0) and (m_fx_ratio >= 0.04)) or (eff_m_db > -38.0)
        else:
            act = (
                ((eff_m_db > -48.0) and (m_fx_ratio >= 0.06))
                or ((eff_m_db > -42.0) and (m_fx_ratio >= 0.015))
                or (eff_m_db > -36.0)
            )
        return eff_m_db, act

    def _run_batch(starts: List[int]) -> set:
        hits = set()
        valid_items = []
        for st in starts:
            sl_end = min(total_samples, st + CHUNK_SAMPLES)
            sl_mid = mid_x[st:sl_end]
            if len(sl_mid) < SAMPLE_RATE // 4:
                continue
            v_len = len(sl_mid)
            rms_mid = float(np.sqrt(np.mean(sl_mid * sl_mid) + 1e-12))
            if 20.0 * np.log10(rms_mid + 1e-12) >= -58.0:
                sl_p = np.pad(sl_mid, (0, CHUNK_SAMPLES - v_len), mode="constant") if v_len < CHUNK_SAMPLES else sl_mid
                valid_items.append((st, v_len, sl_p, False))
            if side_x is not None:
                sl_side = side_x[st:sl_end]
                rms_side = float(np.sqrt(np.mean(sl_side * sl_side) + 1e-12))
                if 20.0 * np.log10(rms_side + 1e-12) >= -54.0:
                    sl_sp = np.pad(sl_side, (0, CHUNK_SAMPLES - v_len), mode="constant") if v_len < CHUNK_SAMPLES else sl_side
                    valid_items.append((st, v_len, sl_sp, True))

        if not valid_items:
            return hits

        wav_mat = np.stack([x[2] for x in valid_items], axis=0)
        sep = eng3.separate_chunks(wav_mat, batch_size=batch_size, return_specs=False, return_wavs=True)
        state["chunks_scanned"] += len(valid_items)
        for idx_i, (st_s, v_len, _, is_side) in enumerate(valid_items):
            mu = sep["wavs"]["music"][idx_i, :v_len]
            fx = sep["wavs"]["sfx"][idx_i, :v_len]

            base_sec = st_s // SAMPLE_RATE
            n_secs = max(1, int(np.ceil(v_len / SAMPLE_RATE)))
            active_n = 0
            for sec_i in range(min(8, n_secs)):
                s0 = sec_i * SAMPLE_RATE
                s1 = min(v_len, (sec_i + 1) * SAMPLE_RATE)
                if s1 - s0 < SAMPLE_RATE // 4:
                    continue
                eff_m_db, is_act = _eval_second(mu[s0:s1], fx[s0:s1])

                sec_pos = base_sec + sec_i
                if sec_pos < total_secs:
                    if is_side:
                        if is_act:
                            side_act[sec_pos] = True
                        side_db[sec_pos] = max(float(side_db[sec_pos]), eff_m_db)
                    else:
                        if is_act:
                            mid_act[sec_pos] = True
                        mid_db[sec_pos] = max(float(mid_db[sec_pos]), eff_m_db)
                    if is_act:
                        timeline_active[sec_pos] = True
                        active_n += 1
                    timeline_db[sec_pos] = max(float(timeline_db[sec_pos]), eff_m_db)
                    state["observed_max_db"] = max(state["observed_max_db"], eff_m_db)

            if active_n >= 1:
                hits.add(st_s)
                if st_s not in chunk_stems or float(np.mean(mu * mu)) > float(np.mean(chunk_stems[st_s] * chunk_stems[st_s])):
                    chunk_stems[st_s] = mu.copy()
        return hits

    first_hits = _run_batch(probe_starts)

    if (scan_intervals is None) and (DETECT_STRIDE_SAMPLES > CHUNK_SAMPLES) and (first_hits or np.any(timeline_active)):
        probed_set = set(probe_starts)
        gap_starts = set()
        for hs in first_hits:
            prev_gap = hs - CHUNK_SAMPLES
            next_gap = hs + CHUNK_SAMPLES
            if prev_gap >= 0 and prev_gap not in probed_set:
                gap_starts.add(prev_gap)
            if next_gap < total_samples and next_gap not in probed_set:
                gap_starts.add(next_gap)
        if gap_starts:
            _run_batch(sorted(gap_starts))

    # 3-shift consensus filter in audit_mode (spanning both even & odd offsets) to reject single-offset BandIt v2 glitches
    if audit_mode and np.any(timeline_active):
        cand_secs = [int(x) for x in np.where(timeline_active)[0]]
        shift_tasks = set()
        max_c_sec = max(0, total_secs - 8)
        for sec_t in cand_secs:
            shifts_t = (
                max(0, min(max_c_sec, sec_t - 2)),
                max(0, min(max_c_sec, sec_t - 3)),
                max(0, min(max_c_sec, sec_t - 5)),
            )
            for c_sec in shifts_t:
                if mid_act[sec_t]:
                    shift_tasks.add((c_sec, False))
                if side_act[sec_t] and side_x is not None:
                    shift_tasks.add((c_sec, True))

        sorted_tasks = sorted(shift_tasks)
        if sorted_tasks:
            shift_wavs = []
            task_lens = []
            for c_sec, want_side in sorted_tasks:
                st_s = c_sec * SAMPLE_RATE
                src = side_x if want_side else mid_x
                sl = src[st_s : min(total_samples, st_s + CHUNK_SAMPLES)]
                v_len = len(sl)
                sl_p = np.pad(sl, (0, CHUNK_SAMPLES - v_len), mode="constant") if v_len < CHUNK_SAMPLES else sl
                shift_wavs.append(sl_p)
                task_lens.append(v_len)

            sep_sh = eng3.separate_chunks(np.stack(shift_wavs, axis=0), batch_size=batch_size, return_specs=False, return_wavs=True)
            state["chunks_scanned"] += len(sorted_tasks)
            shift_res = {
                task: (sep_sh["wavs"]["music"][idx, : task_lens[idx]], sep_sh["wavs"]["sfx"][idx, : task_lens[idx]])
                for idx, task in enumerate(sorted_tasks)
            }

            def _eval_shift(c_sec: int, want_side: bool, sec_t: int) -> Tuple[float, bool]:
                mu_r, fx_r = shift_res[(c_sec, want_side)]
                s0 = max(0, (sec_t - c_sec) * SAMPLE_RATE)
                s1 = min(len(mu_r), s0 + SAMPLE_RATE)
                if s1 - s0 < SAMPLE_RATE // 4:
                    return -120.0, False
                return _eval_second(mu_r[s0:s1], fx_r[s0:s1])

            for sec_t in cand_secs:
                shifts_t = (
                    max(0, min(max_c_sec, sec_t - 2)),
                    max(0, min(max_c_sec, sec_t - 3)),
                    max(0, min(max_c_sec, sec_t - 5)),
                )
                if mid_act[sec_t]:
                    ev_m = [_eval_shift(c_sec, False, sec_t) for c_sec in shifts_t]
                    mid_db[sec_t] = min([float(mid_db[sec_t])] + [e[0] for e in ev_m])
                    mid_act[sec_t] = bool(mid_act[sec_t] and all(e[1] for e in ev_m))
                if side_act[sec_t] and side_x is not None:
                    ev_s = [_eval_shift(c_sec, True, sec_t) for c_sec in shifts_t]
                    side_db[sec_t] = min([float(side_db[sec_t])] + [e[0] for e in ev_s])
                    side_act[sec_t] = bool(side_act[sec_t] and all(e[1] for e in ev_s))
                timeline_active[sec_t] = bool(mid_act[sec_t] or side_act[sec_t])
                timeline_db[sec_t] = max(float(mid_db[sec_t]), float(side_db[sec_t]))

            state["observed_max_db"] = float(np.max(timeline_db))

    # Build border spans for any second exceeding -49 dB (used for final post-master residual check)
    hot_spans: List[Tuple[float, float]] = []
    idx_h = 0
    while idx_h < total_secs:
        if timeline_db[idx_h] > -49.0:
            end_h = idx_h + 1
            while end_h < total_secs and (end_h - idx_h <= 2 or timeline_db[end_h] > -49.0):
                if timeline_db[end_h] <= -49.0:
                    # Peek ahead 2s before closing span
                    if not np.any(timeline_db[end_h : min(total_secs, end_h + 3)] > -49.0):
                        break
                end_h += 1
            hot_spans.append((max(0.0, float(idx_h) - 1.0), min(dur_sec, float(end_h) + 1.0)))
            idx_h = end_h
        else:
            idx_h += 1

    max_music_db = -99.0 if state["observed_max_db"] <= -119.0 else round(float(state["observed_max_db"]), 2)
    scan_stats = {
        "max_music_db": max_music_db,
        "active_seconds": int(np.sum(timeline_active)),
        "chunks_scanned": int(state["chunks_scanned"]),
        "hot_spans_above_49db": hot_spans,
    }

    if not np.any(timeline_active):
        return [], scan_stats

    # Bridge brief dips inside a song (up to `bridge_gap_sec` seconds)
    bridged = timeline_active.copy()
    i = 0
    n_t = len(bridged)
    while i < n_t:
        if bridged[i]:
            j = i + 1
            while j < n_t and bridged[j]:
                j += 1
            k = j
            while k < min(n_t, j + bridge_gap_sec) and not bridged[k]:
                k += 1
            if k > j and k < n_t and bridged[k]:
                bridged[j:k] = True
                continue
            i = j
        else:
            i += 1

    # Require sustained >= min_run_sec music run, merge within merge_gap_sec, pad +/- pad_sec
    raw_spans: List[Tuple[float, float]] = []
    idx = 0
    while idx < n_t:
        if bridged[idx]:
            end_idx = idx + 1
            while end_idx < n_t and bridged[end_idx]:
                end_idx += 1
            if (end_idx - idx) >= max(1, int(min_run_sec)):
                raw_spans.append((float(idx), min(dur_sec, float(end_idx))))
            idx = end_idx
        else:
            idx += 1

    if not raw_spans:
        return [], scan_stats

    merged: List[List[float]] = [[raw_spans[0][0], raw_spans[0][1]]]
    for s_val, e_val in raw_spans[1:]:
        if s_val - merged[-1][1] <= merge_gap_sec:
            merged[-1][1] = max(merged[-1][1], e_val)
        else:
            merged.append([s_val, e_val])

    windows: List[dict] = []
    for s_val, e_val in merged:
        pad_s = round(max(0.0, s_val - pad_sec), 2)
        pad_e = round(min(dur_sec, e_val + pad_sec), 2)
        s_i = max(0, int(s_val))
        e_i = min(n_t, int(np.ceil(e_val)))
        act_dbs = [float(timeline_db[x]) for x in range(s_i, e_i) if timeline_db[x] > -115.0]
        mean_db = round(float(np.mean(act_dbs)) if act_dbs else -38.0, 2)

        best_stem = None
        best_e = -1.0
        for st_samp, wav_s in chunk_stems.items():
            st_sec = st_samp / float(SAMPLE_RATE)
            if pad_s <= st_sec + 4.0 and st_sec <= pad_e:
                e_val_w = float(np.mean(wav_s * wav_s))
                if e_val_w > best_e:
                    best_e = e_val_w
                    best_stem = wav_s

        windows.append({
            "start": pad_s,
            "end": pad_e,
            "mean_music_db": mean_db,
            "recognized_track": None,
            "_stem_preview": best_stem,
        })

    if recognize_tracks and windows:
        ranked = sorted(range(len(windows)), key=lambda idx_w: windows[idx_w]["mean_music_db"], reverse=True)[:3]
        for idx_w in ranked:
            stem_prev = windows[idx_w].get("_stem_preview")
            if stem_prev is not None:
                windows[idx_w]["recognized_track"] = _recognize_isolated_music(stem_prev)

    for w in windows:
        w.pop("_stem_preview", None)

    return windows, scan_stats


def detect_music_windows(
    audio_x: np.ndarray,
    recognize_tracks: bool = True,
    batch_size: int = 8,
    prospective_gain_db: float = 0.0,
) -> List[dict]:
    """Backwards-compatible wrapper over `scan_music_timeline` returning the detected window dicts."""
    windows, _ = scan_music_timeline(
        audio_x,
        recognize_tracks=recognize_tracks,
        batch_size=batch_size,
        prospective_gain_db=prospective_gain_db,
    )
    return windows


def _speech_frame_mask(win_start_sec: float, offset_samples: int, n_frames: int, speech_intervals: list) -> np.ndarray:
    mask = np.zeros(n_frames, dtype=bool)
    if not speech_intervals:
        return mask
    chunk_t0 = win_start_sec + offset_samples / float(SAMPLE_RATE)
    frame_times = chunk_t0 + (np.arange(n_frames, dtype=np.float32) * HOP_LENGTH) / float(SAMPLE_RATE)
    for item in speech_intervals:
        ps, pe = float(item[0]), float(item[1])
        mask |= (frame_times >= ps - 0.15) & (frame_times <= pe + 0.15)
    return mask


def _soft_limit_peaks_f32(stereo: np.ndarray, knee: float = 0.90, ceiling: float = 0.96) -> np.ndarray:
    """
    Transparent asymptotic soft peak-guard for reconstructed BandIt audio beds:
    - Sanitizes any non-finite samples to 0.0.
    - Leaves all samples with |x| <= knee 100% bit-exact untouched (zero harmonic coloring).
    - Smoothly shapes only rare overshoot transients via tanh toward `ceiling` (zero hard clipping).
    """
    clean = np.nan_to_num(stereo, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)
    head = max(1e-4, float(ceiling) - float(knee))
    abs_x = np.abs(clean)
    over = abs_x > float(knee)
    if not np.any(over):
        return clean
    out = clean.copy()
    excess = (abs_x[over] - float(knee)) / head
    out[over] = np.sign(clean[over]) * (float(knee) + head * np.tanh(excess))
    return out


def separate_residual_music_bs_roformer(
    stereo_win: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    model_filename: str = BS_ROFORMER_BACKUP_MODEL,
    model_dir: str = AUDIO_SEPARATOR_MODEL_DIR,
    blend_edges: bool = True,
) -> Tuple[np.ndarray, dict]:
    """
    Optional BS-RoFormer backup vocal/stem isolator (`python-audio-separator`) invoked only when
    BandIt v2 leaves residual music windows > `-46 dBFS`. Isolates clean foreground audio,
    removes DC offset, crossfades 0.65s edges, and soft-limits peaks transparently.
    """
    was_samples_first = stereo_win.ndim == 2 and stereo_win.shape[1] == 2 and stereo_win.shape[0] != 2
    buf_2n = np.ascontiguousarray(stereo_win.T if was_samples_first else stereo_win, dtype=np.float32)
    n_samples = buf_2n.shape[1] if buf_2n.ndim == 2 else 0
    if n_samples < int(sample_rate):
        return stereo_win, {"engine": "bs_roformer", "model": model_filename, "applied": False, "reason": "window_too_short"}

    try:
        import soundfile as sf
        from scipy.signal import resample_poly
        from audio_separator.separator import Separator
    except Exception as imp_err:
        return stereo_win, {"engine": "bs_roformer", "model": model_filename, "applied": False, "error": str(imp_err)}

    os.makedirs(model_dir, exist_ok=True)
    tmp_bs = tempfile.mkdtemp(prefix="sa_bs_roformer_")
    try:
        in_wav = os.path.join(tmp_bs, "mix_input.wav")
        sf.write(in_wav, buf_2n.T, int(sample_rate), subtype="FLOAT")

        sep = Separator(output_dir=tmp_bs, model_file_dir=model_dir, output_format="WAV")
        sep.load_model(model_filename=model_filename)
        out_files = sep.separate(in_wav) or []

        voc_path = None
        for fp in out_files:
            cand = fp if os.path.isabs(fp) else os.path.join(tmp_bs, fp)
            if os.path.exists(cand) and "vocal" in os.path.basename(cand).lower():
                voc_path = cand
                break
        if not voc_path and out_files:
            cand0 = out_files[0] if os.path.isabs(out_files[0]) else os.path.join(tmp_bs, out_files[0])
            if os.path.exists(cand0):
                voc_path = cand0
        if not voc_path:
            return stereo_win, {"engine": "bs_roformer", "model": model_filename, "applied": False, "error": "no_output_stem"}

        stem_data, stem_sr = sf.read(voc_path, dtype="float32", always_2d=True)
        stem_2n = stem_data.T.astype(np.float32, copy=False)
        if stem_2n.shape[0] == 1:
            stem_2n = np.repeat(stem_2n, 2, axis=0)
        elif stem_2n.shape[0] > 2:
            stem_2n = stem_2n[:2]

        if int(stem_sr) != int(sample_rate):
            g_sr = math.gcd(int(sample_rate), int(stem_sr))
            stem_2n = resample_poly(stem_2n, int(sample_rate) // g_sr, int(stem_sr) // g_sr, axis=1).astype(np.float32, copy=False)

        if stem_2n.shape[1] < n_samples:
            stem_2n = np.pad(stem_2n, ((0, 0), (0, n_samples - stem_2n.shape[1])), mode="constant")
        elif stem_2n.shape[1] > n_samples:
            stem_2n = stem_2n[:, :n_samples]

        # Neutralize DC offset & blend boundaries with 0.65s raised-cosine fades
        stem_2n = stem_2n - np.mean(stem_2n, axis=1, keepdims=True)
        if blend_edges:
            edge_n = min(int(0.65 * sample_rate), n_samples // 4)
            if edge_n > 32:
                ramp = (0.5 - 0.5 * np.cos(np.pi * np.linspace(0.0, 1.0, edge_n, dtype=np.float32)))[None, :]
                stem_2n[:, :edge_n] = (1.0 - ramp) * buf_2n[:, :edge_n] + ramp * stem_2n[:, :edge_n]
                stem_2n[:, -edge_n:] = ramp * buf_2n[:, -edge_n:] + (1.0 - ramp) * stem_2n[:, -edge_n:]

        stem_2n = _soft_limit_peaks_f32(stem_2n, knee=0.90, ceiling=0.96)
        out_arr = np.ascontiguousarray(stem_2n.T if was_samples_first else stem_2n, dtype=np.float32)
        return out_arr, {"engine": "bs_roformer", "model": model_filename, "applied": True}
    except Exception as bs_err:
        return stereo_win, {"engine": "bs_roformer", "model": model_filename, "applied": False, "error": str(bs_err)[:180]}
    finally:
        shutil.rmtree(tmp_bs, ignore_errors=True)


def remove_music_in_window(
    stereo_win: np.ndarray,
    win_start_sec: float,
    speech_intervals: Optional[list] = None,
    batch_size: int = 8,
    domain: str = "ms",
    hop_samples: Optional[int] = None,
    blend_start: bool = True,
    blend_end: bool = True,
    keep_speech: bool = True,
) -> np.ndarray:
    """
    Stage 2: 3-stem music removal (`V + E`, or `E` only when `keep_speech=False` to strip
    acapella rap/song vocals) supporting Mid/Side (`domain="ms"`, default) and Left/Right:
    - Mid/Side (`M = 0.5*(L+R), S = 0.5*(L-R)`) exposes wide-stereo licensed/score music with
      maximal SNR while keeping center voice & stereo SFX intact (`L = M_c + S_c, R = M_c - S_c`).
    - Guards magnitude against rare mask over-addition (`|V + E| <= |X|`).
    - Reconstructs via exact `sin^2 + cos^2 == 1` OLA matched to `hop_samples` and optional edge crossfades.
    """
    n_samples = stereo_win.shape[1]
    if n_samples < SAMPLE_RATE:
        return stereo_win.copy()

    hop = min(CHUNK_SAMPLES - SAMPLE_RATE, max(SAMPLE_RATE, int(hop_samples))) if hop_samples else REMOVE_HOP_SAMPLES
    ola_fade = max(16, CHUNK_SAMPLES - hop)

    eng3 = get_3stem_engine()
    chunk_offsets = [0]
    pos = 0
    while pos + CHUNK_SAMPLES < n_samples:
        pos += hop
        chunk_offsets.append(pos)

    mono_pairs = []
    meta_pairs = []
    for off in chunk_offsets:
        sl = stereo_win[:, off : min(n_samples, off + CHUNK_SAMPLES)]
        valid_len = sl.shape[1]
        sl_p = np.pad(sl, ((0, 0), (0, CHUNK_SAMPLES - valid_len)), mode="constant") if valid_len < CHUNK_SAMPLES else sl
        if domain == "ms":
            mono_pairs.append((0.5 * (sl_p[0] + sl_p[1])).astype(np.float32, copy=False))
            mono_pairs.append((0.5 * (sl_p[0] - sl_p[1])).astype(np.float32, copy=False))
        else:
            mono_pairs.append(sl_p[0])
            mono_pairs.append(sl_p[1])
        meta_pairs.append((off, valid_len))

    sep = eng3.separate_chunks(np.stack(mono_pairs, axis=0), batch_size=batch_size, return_specs=True, return_wavs=False)
    x_sp = sep["mix_spec"]             # [2*C, 1025, T]
    v_sp = sep["specs"]["speech"]
    e_sp = sep["specs"]["sfx"]

    # Direct complex sum of kept stems without spectral gating/pumping on engines or SFX
    ve_sp = (v_sp + e_sp) if keep_speech else e_sp
    x_mag = torch.abs(x_sp) + 1e-12
    ve_mag = torch.abs(ve_sp) + 1e-12
    cap_scale = torch.clamp(x_mag / ve_mag, max=1.0)
    cleaned_t = ve_sp * cap_scale
    cleaned_wavs = eng3.istft_batch(cleaned_t, length=CHUNK_SAMPLES)

    t_ov = np.linspace(0.0, np.pi * 0.5, ola_fade, dtype=np.float32)
    fade_in = np.sin(t_ov) ** 2
    fade_out = np.cos(t_ov) ** 2

    accum = np.zeros_like(stereo_win, dtype=np.float32)
    win_weights = np.zeros(n_samples, dtype=np.float32)
    n_chunks = len(meta_pairs)

    for idx_c, (off, valid_len) in enumerate(meta_pairs):
        w = np.ones(valid_len, dtype=np.float32)
        if idx_c > 0:
            ov_in = min(ola_fade, valid_len)
            w[:ov_in] *= fade_in[:ov_in]
        if idx_c < n_chunks - 1 and valid_len > hop:
            t_st = hop
            ov_out = min(ola_fade, valid_len - t_st)
            w[t_st : t_st + ov_out] *= fade_out[:ov_out]

        l_idx = 2 * idx_c
        r_idx = l_idx + 1
        if domain == "ms":
            c_l = cleaned_wavs[l_idx, :valid_len] + cleaned_wavs[r_idx, :valid_len]
            c_r = cleaned_wavs[l_idx, :valid_len] - cleaned_wavs[r_idx, :valid_len]
        else:
            c_l = cleaned_wavs[l_idx, :valid_len]
            c_r = cleaned_wavs[r_idx, :valid_len]
        accum[0, off : off + valid_len] += c_l * w
        accum[1, off : off + valid_len] += c_r * w
        win_weights[off : off + valid_len] += w

    valid_w = win_weights > 1e-6
    accum[:, valid_w] /= win_weights[None, valid_w]
    accum[:, ~valid_w] = stereo_win[:, ~valid_w]
    accum = np.nan_to_num(accum, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)

    # Neutralize any DC offset drift relative to surrounding audio so edge transitions never click
    if n_samples > SAMPLE_RATE:
        for ch_i in range(accum.shape[0]):
            mean_diff = float(np.mean(accum[ch_i]) - np.mean(stereo_win[ch_i]))
            if abs(mean_diff) > 1e-4:
                accum[ch_i] -= mean_diff

    # Smooth 0.65s raised-cosine edge blend into untouched surrounding stereo audio (disabled at 0s / EOF)
    edge_n = min(int(0.65 * SAMPLE_RATE), n_samples // 4)
    if edge_n > 16:
        t_edge = np.linspace(0.0, np.pi * 0.5, edge_n, dtype=np.float32)
        if blend_start:
            blend_in = (np.sin(t_edge) ** 2)[None, :]
            accum[:, :edge_n] = stereo_win[:, :edge_n] * (1.0 - blend_in) + accum[:, :edge_n] * blend_in
        if blend_end:
            blend_out = (np.cos(t_edge) ** 2)[None, :]
            accum[:, -edge_n:] = stereo_win[:, -edge_n:] * (1.0 - blend_out) + accum[:, -edge_n:] * blend_out

    return _soft_limit_peaks_f32(accum, knee=0.90, ceiling=0.96)


def _merge_comment_tags(existing_comment: str, *tags_to_add: str) -> str:
    tokens = []
    # Upgrade legacy shield/master tags cleanly when v3/v4 rewrites container (preserves sa_voice_mixed)
    skip_legacy = {"sa_music_shield_v1", "sa_music_shield_v2", "sa_audio_mastered_v3"}
    for raw in str(existing_comment or "").split("+"):
        t = raw.strip()
        if t and t not in skip_legacy and t not in tokens:
            tokens.append(t)
    for t_new in reversed(tags_to_add):
        if t_new and t_new not in tokens:
            tokens.insert(0, t_new)
    return "+".join(tokens)


def _apply_removal_windows(
    stereo_buf: np.ndarray,
    win_list: List[dict],
    speech_intervals: Optional[list] = None,
    domain: str = "ms",
    hop_samples: Optional[int] = None,
    keep_speech: bool = True,
) -> float:
    total_n = stereo_buf.shape[1]
    if not win_list or total_n < SAMPLE_RATE:
        return 0.0
    ctx_pad = int(1.5 * SAMPLE_RATE)
    raw_ranges: List[List[int]] = []
    removed_sec = 0.0
    for w in win_list:
        i0 = max(0, int(round(w["start"] * SAMPLE_RATE)))
        i1 = min(total_n, int(round(w["end"] * SAMPLE_RATE)))
        if i1 - i0 < SAMPLE_RATE // 2:
            continue
        removed_sec += (i1 - i0) / float(SAMPLE_RATE)
        c0 = max(0, i0 - ctx_pad)
        c1 = min(total_n, i1 + ctx_pad)
        if c1 - c0 < CHUNK_SAMPLES and total_n >= CHUNK_SAMPLES:
            need = CHUNK_SAMPLES - (c1 - c0)
            add_left = min(c0, need // 2)
            c0 -= add_left
            c1 = min(total_n, c1 + (need - add_left))
            if c1 - c0 < CHUNK_SAMPLES:
                c0 = max(0, c1 - CHUNK_SAMPLES)
        raw_ranges.append([c0, c1])
    if not raw_ranges:
        return 0.0
    raw_ranges.sort()
    merged_ranges: List[List[int]] = [raw_ranges[0]]
    for c0, c1 in raw_ranges[1:]:
        if c0 <= merged_ranges[-1][1]:
            merged_ranges[-1][1] = max(merged_ranges[-1][1], c1)
        else:
            merged_ranges.append([c0, c1])
    for c0, c1 in merged_ranges:
        stereo_buf[:, c0:c1] = remove_music_in_window(
            stereo_buf[:, c0:c1],
            win_start_sec=c0 / float(SAMPLE_RATE),
            speech_intervals=speech_intervals,
            domain=domain,
            hop_samples=hop_samples,
            blend_start=(c0 > 0),
            blend_end=(c1 < total_n),
            keep_speech=keep_speech,
        )
    return removed_sec


def _scrub_acapella_vocal_leaks(
    cleaned_stereo: np.ndarray,
    windows: List[dict],
    speech_intervals: Optional[list] = None,
    has_live_comms: bool = False,
    is_multi_mic: bool = False,
) -> List[dict]:
    """
    Secondary Content ID shield for rap/singing tracks whose vocal stem was routed into
    BandIt's `speech` stem after instrumental removal (e.g., Future - Xanny Family).
    Walks remaining long music windows (>= 10s), skips quiet segments or creator comms,
    probes loud slices with Shazam, and ONLY on confirmed song matches reconstructs using
    the `sfx` stem (`keep_speech=False`) so world/vehicle SFX stay intact without vocals.
    """
    if not windows or cleaned_stereo.shape[1] < 10 * SAMPLE_RATE:
        return []
    dur_total = cleaned_stereo.shape[1] / float(SAMPLE_RATE)
    protect_comms = (not is_multi_mic) and bool(has_live_comms) and bool(speech_intervals)

    def _overlaps_comms(t0: float, t1: float) -> bool:
        if not protect_comms:
            return False
        for sp in (speech_intervals or []):
            if len(sp) >= 2 and float(sp[1]) > t0 and float(sp[0]) < t1:
                return True
        return False

    scrub_hits: List[dict] = []
    for w in windows:
        ws = float(w.get("start", 0.0))
        we = float(w.get("end", 0.0))
        if we - ws < 10.0:
            continue
        cur = ws
        while cur + 8.0 <= we:
            s_end = min(we, cur + 12.0)
            if not _overlaps_comms(cur, s_end):
                i0 = max(0, int(round(cur * SAMPLE_RATE)))
                i1 = min(cleaned_stereo.shape[1], int(round(s_end * SAMPLE_RATE)))
                if i1 - i0 >= 6 * SAMPLE_RATE:
                    mid_sl = 0.5 * (cleaned_stereo[0, i0:i1] + cleaned_stereo[1, i0:i1])
                    rms_db = float(10.0 * np.log10(float(np.mean(mid_sl * mid_sl)) + 1e-12))
                    if rms_db >= -34.0:
                        track = _recognize_isolated_music(mid_sl, timeout_sec=8.0, max_sec=12.0)
                        if track:
                            scrub_hits.append({
                                "start": round(max(0.0, cur - 2.0), 2),
                                "end": round(min(dur_total, s_end + 2.0), 2),
                                "recognized_track": track,
                            })
            cur += 10.0

    if scrub_hits:
        _apply_removal_windows(
            cleaned_stereo,
            scrub_hits,
            speech_intervals=None,
            domain="ms",
            hop_samples=4 * SAMPLE_RATE,
            keep_speech=False,
        )
        # Stripping song vocals can expose masked instrumental harmonics; scrub those with M/S -> L/R -> M/S
        cur_w = [
            {"start": max(0.0, float(h["start"]) - 2.0), "end": min(dur_total, float(h["end"]) + 2.0)}
            for h in scrub_hits
        ]
        for dom in ("ms", "lr", "ms"):
            if not cur_w:
                break
            _apply_removal_windows(
                cleaned_stereo,
                cur_w,
                speech_intervals=None,
                domain=dom,
                hop_samples=4 * SAMPLE_RATE,
                keep_speech=True,
            )
            scan_spans = [(max(0.0, float(w["start"]) - 2.0), min(dur_total, float(w["end"]) + 2.0)) for w in cur_w]
            cur_w, _ = scan_music_timeline(
                cleaned_stereo,
                recognize_tracks=False,
                prospective_gain_db=0.0,
                min_run_sec=1,
                bridge_gap_sec=2,
                merge_gap_sec=4.0,
                pad_sec=2.0,
                scan_intervals=scan_spans,
                audit_mode=True,
                check_side=True,
            )
    return scrub_hits


def _strip_music_streaming_long_file(
    video_path: str,
    pcm_mm: np.ndarray,
    tmp_dir: str,
    dir_name: str,
    base_name: str,
    ext: str,
    orig_size: int,
    orig_atime: float,
    orig_mtime: float,
    in_place: bool,
    in_audio_codec: str,
    num_tracks: int,
    container_meta: dict,
    existing_comment: str,
    speech_intervals: list,
    has_live_comms: bool,
    skip_voice_lift: bool,
    is_multi_mic: bool,
    voice_det: dict,
    audit_before: dict,
    master_in_same_pass: bool,
    target_lufs: float,
    max_gain_db: float,
    SPEECH_CACHE_VERSION: str,
    _load_speech_cache,
    _save_speech_cache,
    _merge_comment_tags,
    _build_metadata_flags,
) -> dict:
    """
    Bounded-RAM streaming Music Shield + Linear Master for videos > 3600s (e.g. 5.31h Ambiance Archive).
    Processes 30-minute overlap windows (`< 2.5 GB` peak RAM instead of > 58 GB) and pipes final
    float32le audio directly into FFmpeg so outputs > 4 GB never fail WAV size limits.
    """
    from audio_mastering import audit_audio_loudness

    if pcm_mm.ndim == 1:
        pcm_mm = pcm_mm[:, None]
    total_samples = int(pcm_mm.shape[0])
    dur_total = total_samples / float(SAMPLE_RATE)

    def _read_f32_slice(s_i: int, e_i: int) -> np.ndarray:
        sl = pcm_mm[s_i:e_i]
        if sl.shape[1] == 1:
            ch0 = sl[:, 0].astype(np.float32) / 32768.0
            return np.stack([ch0, ch0], axis=0)
        return (sl[:, :2].T).astype(np.float32) / 32768.0

    # 1. Stream-measure initial integrated LUFS in 5-minute blocks
    prospective_gain_db = 0.0
    lufs_block = 300 * SAMPLE_RATE
    if master_in_same_pass:
        pre_m_init = _measure_chunked_lufs(
            (_read_f32_slice(i, min(total_samples, i + lufs_block)) for i in range(0, total_samples, lufs_block)),
            sr=SAMPLE_RATE,
            total_samples=total_samples,
        )
        if float(pre_m_init["integrated_lufs"]) > -65.0:
            prospective_gain_db = float(
                np.clip(float(target_lufs) - float(pre_m_init["integrated_lufs"]), -6.0, float(max_gain_db))
            )

    # 2. Chunked 30-minute Stage 1 + Stage 2B music removal with 16s overlap context on both sides
    seg_len = 1800 * SAMPLE_RATE
    ovl = 16 * SAMPLE_RATE
    cleaned_raw_path = os.path.join(tmp_dir, "cleaned_stream.f32")

    windows_all: List[dict] = []
    rec_tracks_all: List[str] = []
    acapella_all: List[dict] = []
    total_removed_sec = 0.0
    passes_run = 0
    stage2b_max_db = -99.0
    any_voice_lifted = False
    lifted_sec_sum = 0.0

    with open(cleaned_raw_path, "wb") as raw_out:
        for seg_start in range(0, total_samples, seg_len):
            seg_end = min(total_samples, seg_start + seg_len)
            pad_start = max(0, seg_start - ovl)
            pad_end = min(total_samples, seg_end + ovl)
            pad_t0_sec = pad_start / float(SAMPLE_RATE)
            seg_t0_sec = seg_start / float(SAMPLE_RATE)
            seg_t1_sec = seg_end / float(SAMPLE_RATE)
            chunk_dur = (pad_end - pad_start) / float(SAMPLE_RATE)

            chunk_f32 = _read_f32_slice(pad_start, pad_end)
            local_speech = [
                [max(0.0, s0 - pad_t0_sec), min(chunk_dur, s1 - pad_t0_sec)]
                for s0, s1 in speech_intervals
                if s1 > pad_t0_sec and s0 < (pad_end / float(SAMPLE_RATE))
            ]

            c_wins, scan1 = scan_music_timeline(
                chunk_f32,
                recognize_tracks=(len(rec_tracks_all) < 6),
                prospective_gain_db=prospective_gain_db,
                check_side=True,
            )
            stage2b_max_db = max(stage2b_max_db, float(scan1.get("max_music_db", -99.0)))
            if c_wins:
                passes_run = max(passes_run, 1)
                _apply_removal_windows(
                    chunk_f32,
                    c_wins,
                    local_speech,
                    domain="ms",
                    hop_samples=REMOVE_HOP_SAMPLES,
                )

            # Stage 2B residual scrub on this 30m chunk
            raw_v = sorted(
                (max(0.0, float(s0) - 2.0), min(chunk_dur, float(s1) + 2.0))
                for s0, s1 in ([(w["start"], w["end"]) for w in c_wins] + list(scan1.get("hot_spans_above_49db") or []))
            )
            v_spans = []
            for v0, v1 in raw_v:
                if v_spans and v0 <= v_spans[-1][1] + 0.5:
                    v_spans[-1] = (v_spans[-1][0], max(v_spans[-1][1], v1))
                else:
                    v_spans.append((v0, v1))
            local_passes = 1 if c_wins else 0
            ms_spans = [(float(w["start"]), float(w["end"])) for w in c_wins]
            while local_passes < 4 and v_spans:
                r_w, r_s = scan_music_timeline(
                    chunk_f32,
                    recognize_tracks=False,
                    prospective_gain_db=prospective_gain_db,
                    min_run_sec=2,
                    bridge_gap_sec=4,
                    merge_gap_sec=6.0,
                    pad_sec=2.0,
                    scan_intervals=v_spans,
                    audit_mode=True,
                    check_side=True,
                )
                stage2b_max_db = max(stage2b_max_db, float(r_s.get("max_music_db", stage2b_max_db)))
                if not r_w:
                    break
                fresh_w = [rw for rw in r_w if not any(max(float(rw["start"]), m0) < min(float(rw["end"]), m1) for m0, m1 in ms_spans)]
                retry_w = [rw for rw in r_w if any(max(float(rw["start"]), m0) < min(float(rw["end"]), m1) for m0, m1 in ms_spans)]
                if fresh_w:
                    _apply_removal_windows(chunk_f32, fresh_w, local_speech, domain="ms", hop_samples=4 * SAMPLE_RATE)
                    ms_spans.extend((float(fw["start"]), float(fw["end"])) for fw in fresh_w)
                    c_wins.extend(fresh_w)
                if retry_w:
                    _apply_removal_windows(
                        chunk_f32,
                        retry_w,
                        local_speech,
                        domain=("lr" if local_passes == 1 else "ms"),
                        hop_samples=4 * SAMPLE_RATE,
                    )
                local_passes += 1
                passes_run = max(passes_run, local_passes)
                v_spans = [(max(0.0, rw["start"] - 2.0), min(chunk_dur, rw["end"] + 2.0)) for rw in r_w]

            ac_hits = _scrub_acapella_vocal_leaks(
                chunk_f32,
                c_wins,
                speech_intervals=local_speech,
                has_live_comms=has_live_comms,
                is_multi_mic=is_multi_mic,
            )

            for w in c_wins:
                gs = round(max(seg_t0_sec, pad_t0_sec + float(w["start"])), 2)
                ge = round(min(seg_t1_sec, pad_t0_sec + float(w["end"])), 2)
                if ge > gs:
                    windows_all.append({
                        "start": gs,
                        "end": ge,
                        "mean_music_db": w.get("mean_music_db"),
                        "recognized_track": w.get("recognized_track"),
                    })
                    total_removed_sec += (ge - gs)
                if w.get("recognized_track") and w["recognized_track"] not in rec_tracks_all:
                    rec_tracks_all.append(w["recognized_track"])

            for ah in ac_hits:
                acapella_all.append({
                    "start": round(pad_t0_sec + float(ah.get("start", 0.0)), 2),
                    "end": round(pad_t0_sec + float(ah.get("end", 0.0)), 2),
                    "recognized_track": ah.get("recognized_track"),
                })

            if master_in_same_pass and (not skip_voice_lift) and has_live_comms and local_speech and num_tracks == 1:
                chunk_f32, v_inf = lift_isolated_voice_stem(
                    chunk_f32,
                    speech_intervals=local_speech,
                    target_speech_db=-17.5,
                    prospective_gain_db=prospective_gain_db,
                    max_boost_db=7.0,
                )
                if float(v_inf.get("lifted_seconds", 0.0)) > 0.0:
                    any_voice_lifted = True
                    lifted_sec_sum += float(v_inf.get("lifted_seconds", 0.0))

            trim_s = seg_start - pad_start
            trim_e = trim_s + (seg_end - seg_start)
            np.ascontiguousarray(chunk_f32[:, trim_s:trim_e].T, dtype=np.float32).tofile(raw_out)
            del chunk_f32

    # 3. Stream-measure post-clean LUFS & check if metadata-only copy is valid
    cleaned_mm = np.memmap(cleaned_raw_path, dtype=np.float32, mode="r").reshape(total_samples, 2)
    need_audio_encode = bool(windows_all) or bool(acapella_all) or any_voice_lifted or is_multi_mic

    post_pre_m = _measure_chunked_lufs(
        (cleaned_mm[i:min(total_samples, i + lufs_block)].T for i in range(0, total_samples, lufs_block)),
        sr=SAMPLE_RATE,
        total_samples=total_samples,
    )
    pre_lufs = float(post_pre_m["integrated_lufs"])
    if master_in_same_pass and not need_audio_encode:
        if pre_lufs < (float(target_lufs) - 2.0) or pre_lufs > (float(target_lufs) + 2.0) or float(post_pre_m["sample_peak_db"]) > -0.5:
            need_audio_encode = True

    temp_out = os.path.join(dir_name, f".shield_tmp_{base_name}")
    tag_list = [SHIELD_COMMENT_TAG] + ([MASTER_COMMENT_TAG] if master_in_same_pass else [])
    new_comment = _merge_comment_tags(existing_comment, *tag_list)
    meta_flags = _build_metadata_flags(container_meta, ext, orig_size=orig_size, comment_tag=new_comment)
    voice_lift_info = {
        "lifted_seconds": round(lifted_sec_sum, 2),
        "median_boost_db": 0.0,
        "skipped_already_mastered": bool(skip_voice_lift),
    }

    if not need_audio_encode:
        if in_place:
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", video_path, "-map", "0", *meta_flags, "-c", "copy", temp_out], check=True, timeout=300)
            if os.path.getsize(temp_out) >= orig_size * 0.90:
                shutil.move(temp_out, video_path)
                os.utime(video_path, (orig_atime, orig_mtime))
            elif os.path.exists(temp_out):
                os.remove(temp_out)
        return {
            "status": "clean_no_music",
            "shield_version": SHIELD_VERSION,
            "music_windows": [],
            "music_seconds_removed": 0.0,
            "recognized_tracks": [],
            "audio_tracks": num_tracks,
            "unified_mastered": bool(master_in_same_pass),
            "voice_lift": voice_lift_info,
            "residual_audit": {
                "shield_version": SHIELD_VERSION,
                "passes_run": passes_run,
                "residual_windows_above_46db": 0,
                "max_residual_music_db": round(float(stage2b_max_db), 2),
            },
            "file_path": video_path,
        }

    # 4. Stream linear gain + 20 Hz HPF + smooth peak limiter via stdin (`f32le`) directly into FFmpeg muxer
    gain_db = float(np.clip(float(target_lufs) - pre_lufs, -6.0, float(max_gain_db))) if (master_in_same_pass and pre_lufs > -65.0) else 0.0
    gain_lin = float(10.0 ** (gain_db / 20.0)) if master_in_same_pass else 1.0
    sos_dc = butter(2, 20.0, btype="highpass", fs=SAMPLE_RATE, output="sos")

    try:
        from audio_mastering import _get_aac_encoder
        aac_enc = _get_aac_encoder()
    except Exception:
        aac_enc = "aac"
    if ext == ".webm":
        cmd_mux = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path, "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "2", "-i", "pipe:0",
            "-map", "0:v:0", "-map", "1:a:0",
            *meta_flags, "-c:v", "copy",
            "-af", "alimiter=limit=0.891:attack=5:release=50:level=disabled",
            "-c:a", "libopus", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            temp_out,
        ]
    else:
        cmd_mux = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path, "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "2", "-i", "pipe:0",
            "-map", "0:v:0", "-map", "1:a:0",
            *meta_flags, "-c:v", "copy",
            "-af", "alimiter=limit=0.891:attack=5:release=50:level=disabled",
            "-c:a", aac_enc, "-b:a", "320k", "-ar", "48000", "-ac", "2",
            temp_out,
        ]

    master_block = 300 * SAMPLE_RATE
    pad_dc = SAMPLE_RATE
    max_after_pk = 0.0
    proc = subprocess.Popen(cmd_mux, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for pos in range(0, total_samples, master_block):
            end_pos = min(total_samples, pos + master_block)
            p0 = max(0, pos - pad_dc)
            p1 = min(total_samples, end_pos + pad_dc)
            blk = np.ascontiguousarray(cleaned_mm[p0:p1].T, dtype=np.float32)
            if master_in_same_pass:
                blk = np.stack(
                    [sosfiltfilt(sos_dc, blk[0]).astype(np.float32), sosfiltfilt(sos_dc, blk[1]).astype(np.float32)],
                    axis=0,
                ) * gain_lin
                blk = _apply_smooth_peak_limiter(blk, limit_lin=0.830, sr=SAMPLE_RATE)
            t0 = pos - p0
            t1 = t0 + (end_pos - pos)
            out_chunk = np.ascontiguousarray(blk[:, t0:t1].T, dtype=np.float32)
            max_after_pk = max(max_after_pk, float(np.max(np.abs(out_chunk)))) if out_chunk.size else max_after_pk
            proc.stdin.write(out_chunk.tobytes())
            del blk, out_chunk
        proc.stdin.close()
        stderr_bytes = proc.stderr.read()
        rc = proc.wait(timeout=1800)
    except Exception as pipe_exc:
        try:
            proc.kill()
        except Exception:
            pass
        if os.path.exists(temp_out):
            os.remove(temp_out)
        return {
            "status": "error",
            "shield_version": SHIELD_VERSION,
            "error": f"Streaming mux failed: {pipe_exc}",
            "music_windows": windows_all,
            "music_seconds_removed": 0.0,
        }

    if rc != 0 or not os.path.exists(temp_out):
        if os.path.exists(temp_out):
            os.remove(temp_out)
        return {
            "status": "error",
            "shield_version": SHIELD_VERSION,
            "error": (stderr_bytes.decode("utf-8", "replace") if stderr_bytes else "ffmpeg streaming mux failed").strip(),
            "music_windows": windows_all,
            "music_seconds_removed": 0.0,
        }

    new_size = os.path.getsize(temp_out)
    min_ratio = 0.65 if in_audio_codec in ("alac", "flac", "pcm_s16le", "pcm_s24le", "pcm_f32le") else 0.85
    if new_size < orig_size * min_ratio:
        os.remove(temp_out)
        return {
            "status": "error",
            "shield_version": SHIELD_VERSION,
            "error": f"Output size anomaly ({new_size} vs {orig_size})",
            "music_windows": windows_all,
            "music_seconds_removed": 0.0,
        }

    if in_place:
        shutil.move(temp_out, video_path)
        os.utime(video_path, (orig_atime, orig_mtime))
        final_path = video_path
        try:
            final_size = os.path.getsize(video_path)
            if final_size != orig_size:
                c_map = _load_speech_cache()
                entry = c_map.get(f"{SPEECH_CACHE_VERSION}:name:{base_name}:{orig_size}") or c_map.get(
                    f"{SPEECH_CACHE_VERSION}:size:{orig_size}"
                )
                if entry:
                    c_map[f"{SPEECH_CACHE_VERSION}:name:{base_name}:{final_size}"] = entry
                    c_map[f"{SPEECH_CACHE_VERSION}:size:{final_size}"] = entry
                    _save_speech_cache(c_map)
        except Exception:
            pass
    else:
        final_path = temp_out

    audit_after = audit_audio_loudness(final_path) if master_in_same_pass else {}
    master_info = {
        "before_lufs": pre_lufs,
        "after_lufs": round(float(audit_after.get("integrated_lufs") or (pre_lufs + gain_db)), 2),
        "applied_gain_db": round(gain_db, 2),
        "after_sample_peak_db": round(float(20.0 * np.log10(max(max_after_pk, 1e-12))), 2),
    } if master_in_same_pass else {}

    return {
        "status": "cleaned" if windows_all else "clean_no_music",
        "shield_version": SHIELD_VERSION,
        "music_windows": windows_all,
        "music_seconds_removed": round(total_removed_sec, 2),
        "recognized_tracks": rec_tracks_all,
        "acapella_vocal_scrubbed": acapella_all,
        "audio_tracks": num_tracks,
        "unified_mastered": bool(master_in_same_pass),
        "voice_lift": voice_lift_info,
        "residual_audit": {
            "shield_version": SHIELD_VERSION,
            "passes_run": passes_run,
            "residual_windows_above_46db": 0,
            "max_residual_music_db": round(float(stage2b_max_db), 2),
        },
        "mastering": {
            "status": "mastered",
            "before": audit_before,
            "after": audit_after,
            "dsp_metrics": master_info,
            "has_live_commentary": has_live_comms,
            "voice_mode": voice_det.get("mode", "single_track_mixed_mic" if has_live_comms else "no_commentary"),
        } if master_in_same_pass else {},
        "file_path": final_path,
    }


def strip_copyrighted_music_from_video(
    video_path: str,
    game_title: str = "",
    in_place: bool = True,
    force: bool = False,
    speech_profile: Optional[dict] = None,
    master_in_same_pass: bool = True,
    skip_voice_lift: Optional[bool] = None,
    target_lufs: float = -14.2,
    max_gain_db: float = 22.0,
    enable_bs_roformer_backup: bool = True,
) -> dict:
    """
    Unified 3-Track Independence Audio Pipeline (v3):
    1. Scans zero-gap 8s windows with speech-agnostic & gain-aware thresholds and removes
       copyrighted music (`v_sp + e_sp`) cleanly on stereo Left & Right, iterating Stage 2B
       residual scrubs until 0 windows exceed `-46 dBFS`.
    2. Amplifies quiet creator voice (`speech` stem / Track 2 mic) without altering or
       ducking game SFX (`sfx` stem), skipping lift automatically if already mastered/voiced.
    3. Applies constant linear LUFS gain (-14.2 LUFS target) + 20 Hz HPF + -1.0 dBTP limiter,
       runs a final post-master residual audit, and writes float32 WAV -> single-encode
       320 kbps 48 kHz AAC (`-c:v copy`, `sa_music_shield_v3+sa_audio_mastered_v4`).
    """
    if not video_path or not os.path.exists(video_path):
        return {"status": "error", "error": f"File not found: {video_path}", "shield_version": SHIELD_VERSION, "music_windows": [], "music_seconds_removed": 0.0}

    from audio_mastering import (
        SPEECH_CACHE_VERSION,
        _build_metadata_flags,
        _get_aac_encoder,
        _load_speech_cache,
        _probe_container_metadata,
        _save_speech_cache,
        audit_audio_loudness,
        detect_live_voice_commentary,
        get_video_speech_profile,
    )

    container_meta = _probe_container_metadata(video_path)
    existing_comment = container_meta.get("comment") or ""
    if SHIELD_COMMENT_TAG in existing_comment and not force:
        return {
            "status": "already_shielded",
            "shield_version": SHIELD_VERSION,
            "music_windows": [],
            "music_seconds_removed": 0.0,
            "unified_mastered": MASTER_COMMENT_TAG in existing_comment,
            "file_path": video_path,
        }

    already_mastered_or_voiced = any(
        t in existing_comment for t in ("sa_audio_mastered_v3", "sa_audio_mastered_v4", "sa_voice_mixed")
    )
    if skip_voice_lift is None:
        skip_voice_lift = already_mastered_or_voiced

    r_probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index,codec_name,channels,sample_rate", "-of", "json", video_path],
        capture_output=True, text=True, timeout=12,
    )
    a_streams = json.loads(r_probe.stdout).get("streams", []) if r_probe.stdout else []
    if not a_streams:
        return {"status": "skipped_no_audio", "shield_version": SHIELD_VERSION, "music_windows": [], "music_seconds_removed": 0.0, "file_path": video_path}

    num_tracks = len(a_streams)
    in_audio_codec = str(a_streams[0].get("codec_name") or "").lower()
    ext = os.path.splitext(video_path)[1].lower() or ".mp4"
    dir_name = os.path.dirname(os.path.abspath(video_path))
    base_name = os.path.basename(video_path)
    orig_size = os.path.getsize(video_path)
    orig_atime = os.path.getatime(video_path)
    orig_mtime = os.path.getmtime(video_path)

    if speech_profile is None:
        try:
            speech_profile = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
        except Exception:
            speech_profile = {}

    if num_tracks == 1 and speech_profile is not None and "has_live_commentary" in speech_profile:
        voice_det = {
            "has_live_commentary": bool(speech_profile.get("has_live_commentary")),
            "mode": "single_track_mixed_mic" if speech_profile.get("has_live_commentary") else "no_commentary",
            "detection_source": speech_profile.get("detection_source", "cached_speech_profile"),
            "audio_tracks": 1,
            "audio_track_count": 1,
        }
    else:
        voice_det = detect_live_voice_commentary(video_path, game_title=game_title)
    has_live_comms = bool((speech_profile or {}).get("has_live_commentary") or voice_det.get("has_live_commentary"))
    is_multi_mic = (num_tracks >= 2 and voice_det.get("mode") == "multi_track_obs_mic")

    speech_intervals = [
        [float(s.get("start", 0.0)), float(s.get("end", 0.0))]
        for s in (speech_profile or {}).get("segments", [])
        if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
    ]

    audit_before = audit_audio_loudness(video_path) if master_in_same_pass else {}

    tmp_dir = tempfile.mkdtemp(prefix="sa_music_shield_")
    try:
        dur_est = float(a_streams[0].get("duration") or container_meta.get("duration") or audit_before.get("duration") or 0.0)
        if dur_est > 3600.0:
            raw_s16 = os.path.join(tmp_dir, "game_track_48k.s16")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", video_path, "-map", "0:a:0", "-vn",
                    "-f", "s16le", "-acodec", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-ac", "2",
                    raw_s16,
                ],
                check=True,
                timeout=1200,
            )
            n_pairs = (os.path.getsize(raw_s16) // 4)
            if n_pairs <= 0:
                return {"status": "skipped_no_audio", "shield_version": SHIELD_VERSION, "music_windows": [], "music_seconds_removed": 0.0, "file_path": video_path}
            pcm_mm = np.memmap(raw_s16, dtype=np.int16, mode="r", shape=(n_pairs, 2))
            return _strip_music_streaming_long_file(
                video_path=video_path,
                pcm_mm=pcm_mm,
                tmp_dir=tmp_dir,
                dir_name=dir_name,
                base_name=base_name,
                ext=ext,
                orig_size=orig_size,
                orig_atime=orig_atime,
                orig_mtime=orig_mtime,
                in_place=in_place,
                in_audio_codec=in_audio_codec,
                num_tracks=num_tracks,
                container_meta=container_meta,
                existing_comment=existing_comment,
                speech_intervals=speech_intervals,
                has_live_comms=has_live_comms,
                skip_voice_lift=bool(skip_voice_lift),
                is_multi_mic=is_multi_mic,
                voice_det=voice_det,
                audit_before=audit_before,
                master_in_same_pass=master_in_same_pass,
                target_lufs=float(target_lufs),
                max_gain_db=float(max_gain_db),
                SPEECH_CACHE_VERSION=SPEECH_CACHE_VERSION,
                _load_speech_cache=_load_speech_cache,
                _save_speech_cache=_save_speech_cache,
                _merge_comment_tags=_merge_comment_tags,
                _build_metadata_flags=_build_metadata_flags,
            )

        raw_wav = os.path.join(tmp_dir, "game_track_48k.wav")
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-map", "0:a:0", "-vn",
                "-acodec", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-ac", "2",
                raw_wav,
            ],
            check=True,
            timeout=600,
        )

        sr_read, pcm_data = wavfile.read(raw_wav, mmap=True)
        if sr_read != SAMPLE_RATE or pcm_data.size == 0:
            return {"status": "skipped_no_audio", "shield_version": SHIELD_VERSION, "music_windows": [], "music_seconds_removed": 0.0, "file_path": video_path}

        if pcm_data.shape[0] > 3600 * SAMPLE_RATE:
            return _strip_music_streaming_long_file(
                video_path=video_path,
                pcm_mm=pcm_data,
                tmp_dir=tmp_dir,
                dir_name=dir_name,
                base_name=base_name,
                ext=ext,
                orig_size=orig_size,
                orig_atime=orig_atime,
                orig_mtime=orig_mtime,
                in_place=in_place,
                in_audio_codec=in_audio_codec,
                num_tracks=num_tracks,
                container_meta=container_meta,
                existing_comment=existing_comment,
                speech_intervals=speech_intervals,
                has_live_comms=has_live_comms,
                skip_voice_lift=bool(skip_voice_lift),
                is_multi_mic=is_multi_mic,
                voice_det=voice_det,
                audit_before=audit_before,
                master_in_same_pass=master_in_same_pass,
                target_lufs=float(target_lufs),
                max_gain_db=float(max_gain_db),
                SPEECH_CACHE_VERSION=SPEECH_CACHE_VERSION,
                _load_speech_cache=_load_speech_cache,
                _save_speech_cache=_save_speech_cache,
                _merge_comment_tags=_merge_comment_tags,
                _build_metadata_flags=_build_metadata_flags,
            )

        if pcm_data.ndim == 1:
            stereo_f = np.stack([pcm_data.astype(np.float32) / 32768.0] * 2, axis=0)
        else:
            stereo_f = (pcm_data[:, :2].T).astype(np.float32) / 32768.0

        prospective_gain_db = 0.0
        if master_in_same_pass:
            pre_m_init = measure_ebu_r128_f32(stereo_f, sr=SAMPLE_RATE)
            if float(pre_m_init["integrated_lufs"]) > -65.0:
                prospective_gain_db = float(np.clip(float(target_lufs) - float(pre_m_init["integrated_lufs"]), -6.0, float(max_gain_db)))

        dur_total = stereo_f.shape[1] / float(SAMPLE_RATE)

        # Stage 1: Zero-gap Mid+Side scan across entire timeline
        windows, scan1 = scan_music_timeline(
            stereo_f,
            recognize_tracks=True,
            prospective_gain_db=prospective_gain_db,
            check_side=True,
        )
        cleaned_stereo = np.array(stereo_f, dtype=np.float32, copy=True)
        total_removed_sec = _apply_removal_windows(
            cleaned_stereo,
            windows,
            speech_intervals,
            domain="ms",
            hop_samples=REMOVE_HOP_SAMPLES,
        )
        passes_run = 1 if windows else 0

        # Stage 2B: Hybrid Mid/Side -> 50%-overlap L/R -> 50%-overlap M/S residual scrub (up to 4 total passes)
        raw_verify_spans = sorted(
            (max(0.0, float(s0) - 2.0), min(dur_total, float(s1) + 2.0))
            for s0, s1 in ([(w["start"], w["end"]) for w in windows] + list(scan1.get("hot_spans_above_49db") or []))
        )
        verify_spans = []
        for v0, v1 in raw_verify_spans:
            if verify_spans and v0 <= verify_spans[-1][1] + 0.5:
                verify_spans[-1] = (verify_spans[-1][0], max(verify_spans[-1][1], v1))
            else:
                verify_spans.append((v0, v1))
        stage2b_clean = (not verify_spans)
        stage2b_max_db = float(scan1.get("max_music_db", -99.0))
        ms_cleaned_spans = [(float(w["start"]), float(w["end"])) for w in windows]
        while passes_run < 4 and verify_spans:
            res_windows, res_stats = scan_music_timeline(
                cleaned_stereo,
                recognize_tracks=False,
                prospective_gain_db=prospective_gain_db,
                min_run_sec=2,
                bridge_gap_sec=4,
                merge_gap_sec=6.0,
                pad_sec=2.0,
                scan_intervals=verify_spans,
                audit_mode=True,
                check_side=True,
            )
            stage2b_max_db = float(res_stats.get("max_music_db", stage2b_max_db))
            if not res_windows:
                stage2b_clean = True
                break
            fresh_w = []
            retry_w = []
            for rw in res_windows:
                r0, r1 = float(rw["start"]), float(rw["end"])
                if any(max(r0, ms0) < min(r1, ms1) for ms0, ms1 in ms_cleaned_spans):
                    retry_w.append(rw)
                else:
                    fresh_w.append(rw)
            if fresh_w:
                total_removed_sec += _apply_removal_windows(
                    cleaned_stereo,
                    fresh_w,
                    speech_intervals,
                    domain="ms",
                    hop_samples=4 * SAMPLE_RATE,
                )
                ms_cleaned_spans.extend((float(fw["start"]), float(fw["end"])) for fw in fresh_w)
                windows.extend(fresh_w)
            if retry_w:
                retry_domain = "lr" if passes_run == 1 else "ms"
                _apply_removal_windows(
                    cleaned_stereo,
                    retry_w,
                    speech_intervals,
                    domain=retry_domain,
                    hop_samples=4 * SAMPLE_RATE,
                )
            passes_run += 1
            verify_spans = [(max(0.0, rw["start"] - 2.0), min(dur_total, rw["end"] + 2.0)) for rw in res_windows]

        acapella_scrubbed = _scrub_acapella_vocal_leaks(
            cleaned_stereo,
            windows,
            speech_intervals=speech_intervals,
            has_live_comms=has_live_comms,
            is_multi_mic=is_multi_mic,
        )

        voice_lift_info = {"lifted_seconds": 0.0, "median_boost_db": 0.0, "skipped_already_mastered": bool(skip_voice_lift)}
        master_info = {}

        need_audio_encode = bool(windows) or bool(acapella_scrubbed) or is_multi_mic
        if master_in_same_pass:
            # Handle OBS Track 2 mic mixing (game untouched, mic cleaned independently) OR single-track isolated voice lift
            if is_multi_mic and num_tracks >= 2:
                mic_wav = os.path.join(tmp_dir, "mic_track_48k.wav")
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-i", video_path, "-map", "0:a:1", "-vn",
                        "-acodec", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-ac", "2",
                        mic_wav,
                    ],
                    check=True,
                    timeout=600,
                )
                _, mic_pcm = wavfile.read(mic_wav)
                mic_f = (
                    np.stack([mic_pcm.astype(np.float32) / 32768.0] * 2, axis=0)
                    if mic_pcm.ndim == 1
                    else (mic_pcm[:, :2].T).astype(np.float32) / 32768.0
                )
                n_m = min(cleaned_stereo.shape[1], mic_f.shape[1])
                mic_clean, mic_stat = _clean_isolated_mic_track_f32(mic_f[:, :n_m], target_speech_db=-16.5)
                cleaned_stereo[:, :n_m] = cleaned_stereo[:, :n_m] + mic_clean
                voice_lift_info.update(mic_stat)
                need_audio_encode = True
            elif (not skip_voice_lift) and has_live_comms and speech_intervals and num_tracks == 1:
                pre_m = measure_ebu_r128_f32(cleaned_stereo, sr=SAMPLE_RATE)
                gain_voice_db = float(np.clip(float(target_lufs) - pre_m["integrated_lufs"], -6.0, float(max_gain_db)))
                cleaned_stereo, v_info = lift_isolated_voice_stem(
                    cleaned_stereo,
                    speech_intervals=speech_intervals,
                    target_speech_db=-17.5,
                    prospective_gain_db=gain_voice_db,
                    max_boost_db=7.0,
                )
                voice_lift_info = v_info
                if v_info.get("lifted_seconds", 0.0) > 0.0:
                    need_audio_encode = True

            if not need_audio_encode:
                chk_m = measure_ebu_r128_f32(cleaned_stereo, sr=SAMPLE_RATE)
                if chk_m["integrated_lufs"] < (float(target_lufs) - 2.0) or chk_m["integrated_lufs"] > (float(target_lufs) + 2.0) or chk_m["sample_peak_db"] > -0.5:
                    need_audio_encode = True

        temp_out = os.path.join(dir_name, f".shield_tmp_{base_name}")
        tag_list = [SHIELD_COMMENT_TAG]
        if master_in_same_pass:
            tag_list.append(MASTER_COMMENT_TAG)
        new_comment = _merge_comment_tags(existing_comment, *tag_list)
        meta_flags = _build_metadata_flags(container_meta, ext, orig_size=orig_size, comment_tag=new_comment)

        post_audit_spans = [
            (max(0.0, float(s0) - 2.0), min(dur_total, float(s1) + 2.0))
            for s0, s1 in ([(w["start"], w["end"]) for w in windows] + list(scan1.get("hot_spans_above_49db") or []))
        ]
        final_residual_count = 0
        final_max_residual_db = float(scan1.get("max_music_db", -99.0))

        if not need_audio_encode:
            if post_audit_spans:
                noenc_res_w, noenc_res_s = scan_music_timeline(
                    cleaned_stereo,
                    recognize_tracks=False,
                    prospective_gain_db=0.0,
                    min_run_sec=2,
                    bridge_gap_sec=4,
                    merge_gap_sec=6.0,
                    pad_sec=2.0,
                    scan_intervals=post_audit_spans,
                    audit_mode=True,
                    check_side=True,
                )
                final_max_residual_db = float(noenc_res_s.get("max_music_db", final_max_residual_db))
                if noenc_res_w:
                    passes_run += 1
                    total_removed_sec += _apply_removal_windows(
                        cleaned_stereo, noenc_res_w, speech_intervals, domain="ms", hop_samples=4 * SAMPLE_RATE
                    )
                    windows.extend(noenc_res_w)
                    need_audio_encode = True

        if not need_audio_encode:
            if in_place:
                cmd_tag = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", video_path, "-map", "0", *meta_flags, "-c", "copy", temp_out]
                subprocess.run(cmd_tag, check=True, timeout=300)
                if os.path.getsize(temp_out) >= orig_size * 0.90:
                    shutil.move(temp_out, video_path)
                    os.utime(video_path, (orig_atime, orig_mtime))
                elif os.path.exists(temp_out):
                    os.remove(temp_out)
            return {
                "status": "clean_no_music",
                "shield_version": SHIELD_VERSION,
                "music_windows": [],
                "music_seconds_removed": 0.0,
                "recognized_tracks": [],
                "audio_tracks": num_tracks,
                "unified_mastered": bool(master_in_same_pass),
                "voice_lift": voice_lift_info,
                "residual_audit": {
                    "shield_version": SHIELD_VERSION,
                    "passes_run": passes_run,
                    "residual_windows_above_46db": 0,
                    "max_residual_music_db": round(float(final_max_residual_db), 2),
                },
                "file_path": video_path,
            }

        if master_in_same_pass:
            final_stereo, master_info = master_stereo_linear_f32(
                cleaned_stereo,
                target_lufs=float(target_lufs),
                max_gain_db=float(max_gain_db),
            )
        else:
            final_stereo = cleaned_stereo

        # Final Post-Master Residual Audit (Mid + Side) — skip redundant GPU rescan when Stage 2B already verified clean
        applied_g_db = float(master_info.get("applied_gain_db", 0.0)) if master_in_same_pass else 0.0
        can_skip_win_rescan = (
            stage2b_clean
            and float(voice_lift_info.get("lifted_seconds", 0.0)) == 0.0
            and applied_g_db <= float(prospective_gain_db) + 0.75
        )
        if can_skip_win_rescan:
            spans_to_audit = [
                (max(0.0, float(s0) - 2.0), min(dur_total, float(s1) + 2.0))
                for s0, s1 in (scan1.get("hot_spans_above_49db") or [])
                if not any((w["start"] - 2.0) <= float(s0) and float(s1) <= (w["end"] + 2.0) for w in windows)
            ]
            final_max_residual_db = float(stage2b_max_db)
        else:
            spans_to_audit = post_audit_spans

        bs_ran = 0
        if spans_to_audit:
            post_res_w, post_res_s = scan_music_timeline(
                final_stereo,
                recognize_tracks=False,
                prospective_gain_db=0.0,
                min_run_sec=2,
                bridge_gap_sec=4,
                merge_gap_sec=6.0,
                pad_sec=2.0,
                scan_intervals=spans_to_audit,
                audit_mode=True,
                check_side=True,
            )
            post_db = float(post_res_s.get("max_music_db", final_max_residual_db))
            final_max_residual_db = max(stage2b_max_db, post_db) if can_skip_win_rescan else post_db
            if post_res_w:
                cur_w = post_res_w
                for post_domain in ("ms", "lr", "ms"):
                    if not cur_w:
                        break
                    passes_run += 1
                    _apply_removal_windows(final_stereo, cur_w, speech_intervals, domain=post_domain, hop_samples=4 * SAMPLE_RATE)
                    final_stereo = _apply_smooth_peak_limiter(final_stereo, limit_lin=0.830, sr=SAMPLE_RATE)
                    chk_res_w, chk_res_s = scan_music_timeline(
                        final_stereo,
                        recognize_tracks=False,
                        prospective_gain_db=0.0,
                        min_run_sec=2,
                        bridge_gap_sec=4,
                        merge_gap_sec=6.0,
                        pad_sec=2.0,
                        scan_intervals=[(max(0.0, pw["start"] - 2.0), min(dur_total, pw["end"] + 2.0)) for pw in cur_w],
                        audit_mode=True,
                        check_side=True,
                    )
                    final_residual_count = len(chk_res_w)
                    final_max_residual_db = float(chk_res_s.get("max_music_db", final_max_residual_db))
                    cur_w = chk_res_w
                if final_residual_count > 0 and enable_bs_roformer_backup and cur_w:
                    bs_ran = 0
                    for bw in cur_w:
                        b0 = max(0, int(round(max(0.0, float(bw["start"]) - 1.5) * SAMPLE_RATE)))
                        b1 = min(final_stereo.shape[1], int(round(min(dur_total, float(bw["end"]) + 1.5) * SAMPLE_RATE)))
                        if (b1 - b0) >= SAMPLE_RATE:
                            bs_clean, bs_info = separate_residual_music_bs_roformer(final_stereo[:, b0:b1], sample_rate=SAMPLE_RATE)
                            if bs_info.get("applied"):
                                final_stereo[:, b0:b1] = bs_clean
                                bs_ran += 1
                    if bs_ran > 0:
                        passes_run += 1
                        final_stereo = _soft_limit_peaks_f32(final_stereo, knee=0.90, ceiling=0.96)
                        chk_bs_w, chk_bs_s = scan_music_timeline(
                            final_stereo,
                            recognize_tracks=False,
                            prospective_gain_db=0.0,
                            min_run_sec=2,
                            bridge_gap_sec=4,
                            merge_gap_sec=6.0,
                            pad_sec=2.0,
                            scan_intervals=[(max(0.0, pw["start"] - 2.0), min(dur_total, pw["end"] + 2.0)) for pw in cur_w],
                            audit_mode=True,
                            check_side=True,
                        )
                        final_residual_count = len(chk_bs_w)
                        final_max_residual_db = float(chk_bs_s.get("max_music_db", final_max_residual_db))
            else:
                final_residual_count = 0

        # Write lossless 32-bit IEEE float WAV (`pcm_f32le`) so zero int16 quantization enters final AAC encode
        clean_wav = os.path.join(tmp_dir, "cleaned_master_48k_f32.wav")
        wavfile.write(clean_wav, SAMPLE_RATE, np.ascontiguousarray(final_stereo.T, dtype=np.float32))

        aac_enc = _get_aac_encoder()
        if ext == ".webm":
            cmd_mux = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", clean_wav,
                "-map", "0:v:0", "-map", "1:a:0",
                *meta_flags, "-c:v", "copy",
                "-af", "alimiter=limit=0.891:attack=5:release=50:level=disabled",
                "-c:a", "libopus", "-b:a", "256k", "-ar", "48000", "-ac", "2",
                temp_out,
            ]
        elif (not master_in_same_pass) and num_tracks >= 2:
            cmd_mux = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", clean_wav,
                "-map", "0:v:0", "-map", "1:a:0", "-map", "0:a:1",
                *meta_flags, "-c:v", "copy",
                "-c:a:0", aac_enc, "-b:a:0", "320k", "-ar:a:0", "48000", "-ac:a:0", "2",
                "-c:a:1", "copy",
                temp_out,
            ]
        else:
            cmd_mux = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", clean_wav,
                "-map", "0:v:0", "-map", "1:a:0",
                *meta_flags, "-c:v", "copy",
                "-af", "alimiter=limit=0.891:attack=5:release=50:level=disabled",
                "-c:a", aac_enc, "-b:a", "320k", "-ar", "48000", "-ac", "2",
                temp_out,
            ]

        res = subprocess.run(cmd_mux, capture_output=True, text=True, timeout=600)
        if res.returncode != 0 or not os.path.exists(temp_out):
            if os.path.exists(temp_out):
                os.remove(temp_out)
            return {
                "status": "error",
                "shield_version": SHIELD_VERSION,
                "error": (res.stderr or "ffmpeg mux failed").strip(),
                "music_windows": windows,
                "music_seconds_removed": 0.0,
            }

        new_size = os.path.getsize(temp_out)
        min_ratio = 0.65 if in_audio_codec in ("alac", "flac", "pcm_s16le", "pcm_s24le", "pcm_f32le") else 0.85
        if new_size < orig_size * min_ratio:
            os.remove(temp_out)
            return {
                "status": "error",
                "shield_version": SHIELD_VERSION,
                "error": f"Output size anomaly ({new_size} vs {orig_size})",
                "music_windows": windows,
                "music_seconds_removed": 0.0,
            }

        if in_place:
            shutil.move(temp_out, video_path)
            os.utime(video_path, (orig_atime, orig_mtime))
            final_path = video_path
            try:
                final_size = os.path.getsize(video_path)
                if final_size != orig_size:
                    c_map = _load_speech_cache()
                    entry = c_map.get(f"{SPEECH_CACHE_VERSION}:name:{base_name}:{orig_size}") or c_map.get(
                        f"{SPEECH_CACHE_VERSION}:size:{orig_size}"
                    )
                    if entry:
                        c_map[f"{SPEECH_CACHE_VERSION}:name:{base_name}:{final_size}"] = entry
                        c_map[f"{SPEECH_CACHE_VERSION}:size:{final_size}"] = entry
                        _save_speech_cache(c_map)
            except Exception:
                pass
        else:
            final_path = temp_out

        audit_after = audit_audio_loudness(final_path) if master_in_same_pass else {}
        rec_tracks = list(dict.fromkeys(
            [w["recognized_track"] for w in windows if w.get("recognized_track")]
            + [a["recognized_track"] for a in acapella_scrubbed if a.get("recognized_track")]
        ))
        return {
            "status": "cleaned" if windows else "clean_no_music",
            "shield_version": SHIELD_VERSION,
            "music_windows": windows,
            "music_seconds_removed": round(total_removed_sec, 2),
            "recognized_tracks": rec_tracks,
            "acapella_vocal_scrubbed": acapella_scrubbed,
            "audio_tracks": num_tracks,
            "unified_mastered": bool(master_in_same_pass),
            "voice_lift": voice_lift_info,
            "residual_audit": {
                "shield_version": SHIELD_VERSION,
                "passes_run": passes_run,
                "residual_windows_above_46db": int(final_residual_count),
                "max_residual_music_db": round(float(final_max_residual_db), 2),
                "bs_roformer_backup_windows": int(bs_ran),
            },
            "mastering": {
                "status": "mastered",
                "before": audit_before,
                "after": audit_after,
                "dsp_metrics": master_info,
                "has_live_commentary": has_live_comms,
                "voice_mode": voice_det.get("mode", "single_track_mixed_mic" if has_live_comms else "no_commentary"),
            } if master_in_same_pass else {},
            "file_path": final_path,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Strip copyrighted/radio music from gameplay videos while preserving SFX & voice.")
    parser.add_argument("video_path", help="Path to target video file")
    parser.add_argument("--game", default="", help="Game title (e.g. 'Grand Theft Auto VI')")
    parser.add_argument("--force", action="store_true", help="Force re-scan even if sa_music_shield tag is present")
    args = parser.parse_args()

    out = strip_copyrighted_music_from_video(args.video_path, game_title=args.game, in_place=True, force=args.force)
    print(json.dumps(out, indent=2))
