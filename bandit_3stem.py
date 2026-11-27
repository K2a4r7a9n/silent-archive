#!/usr/bin/env python3
"""
The Silent Game Archive — Pure-PyTorch 3-Stem Cinematic Source Separator (BandIt v2)
====================================================================================
Separates 48 kHz gameplay/commentary audio into independent:
  - `speech` : creator voice & spoken NPC dialogue
  - `music`  : background/licensed radio soundtrack (Vocals + Instrumentals)
  - `sfx`    : car engines, gunfire, footsteps, ocean/wind ambience, explosions

Runs natively on Apple M1 Max GPU (`mps`) in pure float32 real/imag tensors (zero
complex-tensor MPS ops, zero torchaudio/librosa dependency) and guarantees strict
weight-hash parity against the official Apache-2.0 BandIt v2 (`bandit-mus64`) model.
"""

from __future__ import annotations

import hashlib
import os
import threading
import urllib.request
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
from torch import nn

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR_3STEM = os.path.join(BASE_DIR, "models", "bandit_v2_3stem")
SLIM_CKPT_PATH = os.path.join(MODEL_DIR_3STEM, "checkpoint-multi.slim.pt")
SLIM_CKPT_SHA256 = "ba9ba16504cd5d987a8c01a00307afba1340f251c18c70406c787bf76e2c4102"
SLIM_CKPT_URLS = (
    "https://huggingface.co/zerochocobo/bandit-v2/resolve/main/checkpoint-multi.slim.pt",
)
FULL_CKPT_URL = "https://huggingface.co/jsoncx/bandit-v2/resolve/main/checkpoint-multi.ckpt"
FULL_CKPT_SHA256 = "abcfccf65446752a057f4a302c941479a54b7560ebf8d7bca039d2ea98e64cfc"

SAMPLE_RATE = 48000
N_FFT = 2048
HOP_LENGTH = 512
CHUNK_SAMPLES = 8 * SAMPLE_RATE  # 384,000 samples (8.0s -> 751 STFT frames)
FRAMES_PER_CHUNK = CHUNK_SAMPLES // HOP_LENGTH + 1
STEMS = ("speech", "music", "sfx")

_ENGINE_3STEM_LOCK = threading.Lock()
_ENGINE_3STEM_SINGLETON: Optional["Bandit3StemEngine"] = None


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def ensure_bandit_3stem_weights() -> str:
    """Ensures `models/bandit_v2_3stem/checkpoint-multi.slim.pt` exists and passes SHA-256."""
    os.makedirs(MODEL_DIR_3STEM, exist_ok=True)
    if os.path.exists(SLIM_CKPT_PATH) and os.path.getsize(SLIM_CKPT_PATH) > 100_000_000:
        if _sha256_file(SLIM_CKPT_PATH) == SLIM_CKPT_SHA256:
            return SLIM_CKPT_PATH

    for url in SLIM_CKPT_URLS:
        tmp_p = SLIM_CKPT_PATH + ".download.tmp"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=240) as resp, open(tmp_p, "wb") as out:
                while True:
                    buf = resp.read(1024 * 1024)
                    if not buf:
                        break
                    out.write(buf)
            if _sha256_file(tmp_p) == SLIM_CKPT_SHA256:
                os.replace(tmp_p, SLIM_CKPT_PATH)
                return SLIM_CKPT_PATH
            os.remove(tmp_p)
        except Exception:
            if os.path.exists(tmp_p):
                os.remove(tmp_p)

    # Fallback: download full Lightning checkpoint and extract slim float32 state_dict
    full_tmp = os.path.join(MODEL_DIR_3STEM, "checkpoint-multi.ckpt.tmp")
    try:
        req = urllib.request.Request(FULL_CKPT_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=300) as resp, open(full_tmp, "wb") as out:
            while True:
                buf = resp.read(1024 * 1024)
                if not buf:
                    break
                out.write(buf)
        if _sha256_file(full_tmp) != FULL_CKPT_SHA256:
            raise RuntimeError("SHA-256 verification failed for fallback full BandIt v2 checkpoint")
        ckpt = torch.load(full_tmp, map_location="cpu", weights_only=False)
        raw_sd = ckpt.get("state_dict", ckpt) if isinstance(ckpt, dict) else ckpt
        slim_sd = {}
        for k, v in raw_sd.items():
            clean_k = k[6:] if k.startswith("model.") else k
            if clean_k.startswith(("band_split.", "tf_model.", "mask_estim.")):
                slim_sd[clean_k] = v.to(torch.float32) if torch.is_floating_point(v) else v
        torch.save(slim_sd, SLIM_CKPT_PATH)
        return SLIM_CKPT_PATH
    finally:
        if os.path.exists(full_tmp):
            try:
                os.remove(full_tmp)
            except OSError:
                pass


def _hz_to_midi(freq_hz: float) -> float:
    return float(12.0 * np.log2(float(freq_hz) / 440.0) + 69.0)


def _midi_to_hz(midi_vals: np.ndarray) -> np.ndarray:
    return 440.0 * np.power(2.0, (np.asarray(midi_vals, dtype=np.float64) - 69.0) / 12.0)


class MusicalBandsplitSpecification:
    """Exact 64-band logarithmic-MIDI overlapping bandsplit for 48 kHz / 2048-pt FFT."""

    def __init__(self, nfft: int = N_FFT, fs: int = SAMPLE_RATE, n_bands: int = 64) -> None:
        n_freqs = nfft // 2 + 1
        df = fs / float(nfft)
        f_max = fs / 2.0
        f_min = fs / float(nfft)

        n_octaves = np.log2(f_max / f_min)
        bandwidth_mult = np.power(2.0, n_octaves / float(n_bands))
        low_midi = max(0.0, _hz_to_midi(f_min))
        high_midi = _hz_to_midi(f_max)
        hz_pts = _midi_to_hz(np.linspace(low_midi, high_midi, n_bands))

        low_bins = np.floor((hz_pts / bandwidth_mult) / df).astype(int)
        high_bins = np.ceil((hz_pts * bandwidth_mult) / df).astype(int)

        fb = np.zeros((n_bands, n_freqs), dtype=np.float64)
        for i in range(n_bands):
            lo = max(0, int(low_bins[i]))
            hi = min(n_freqs - 1, int(high_bins[i]))
            fb[i, lo : hi + 1] = 1.0
        fb[0, : max(0, int(low_bins[0]))] = 1.0
        fb[-1, min(n_freqs, int(high_bins[-1]) + 1) :] = 1.0

        weight_per_bin = np.sum(fb, axis=0, keepdims=True)
        normalized_fb = fb / np.maximum(weight_per_bin, 1e-12)

        self.band_specs: List[Tuple[int, int]] = []
        self.freq_weights: List[torch.Tensor] = []
        for i in range(n_bands):
            active = np.flatnonzero(fb[i])
            if len(active) == 0:
                continue
            s_idx = int(active[0])
            e_idx = int(active[-1]) + 1
            self.band_specs.append((s_idx, e_idx))
            self.freq_weights.append(torch.from_numpy(normalized_fb[i, s_idx:e_idx].astype(np.float32)))

    def get_band_specs(self) -> List[Tuple[int, int]]:
        return self.band_specs

    def get_freq_weights(self) -> List[torch.Tensor]:
        return self.freq_weights


class NormFC(nn.Module):
    def __init__(self, emb_dim: int, bandwidth: int, in_channels: int = 1) -> None:
        super().__init__()
        fc_in = in_channels * bandwidth * 2
        self.combined = nn.Sequential(
            nn.LayerNorm(fc_in),
            nn.Linear(fc_in, emb_dim),
        )

    def forward(self, xb: torch.Tensor) -> torch.Tensor:
        return self.combined(xb)


class BandSplitModule(nn.Module):
    def __init__(self, band_specs: List[Tuple[int, int]], emb_dim: int = 128, in_channels: int = 1) -> None:
        super().__init__()
        self.band_specs = band_specs
        self.band_widths = [e - s for s, e in band_specs]
        self.n_bands = len(band_specs)
        self.emb_dim = emb_dim
        self.norm_fc_modules = nn.ModuleList(
            [NormFC(emb_dim=emb_dim, bandwidth=bw, in_channels=in_channels) for bw in self.band_widths]
        )

    def forward(self, x_reim: torch.Tensor) -> torch.Tensor:
        # x_reim: [B, in_chan, n_freq, n_time, 2] (float32)
        batch, _, _, n_time, _ = x_reim.shape
        x_perm = x_reim.permute(0, 3, 1, 2, 4).contiguous()  # [B, n_time, in_chan, n_freq, 2]
        band_outs = []
        for i, nfm in enumerate(self.norm_fc_modules):
            fstart, fend = self.band_specs[i]
            xb = x_perm[:, :, :, fstart:fend, :].reshape(batch, n_time, -1)
            band_outs.append(nfm(xb))
        return torch.stack(band_outs, dim=1)  # [B, n_bands, n_time, emb_dim]


class ResidualRNN(nn.Module):
    def __init__(self, emb_dim: int = 128, rnn_dim: int = 256, bidirectional: bool = True) -> None:
        super().__init__()
        self.norm = nn.LayerNorm(emb_dim)
        self.rnn = nn.GRU(
            input_size=emb_dim,
            hidden_size=rnn_dim,
            num_layers=1,
            batch_first=True,
            bidirectional=bidirectional,
        )
        self.fc = nn.Linear(rnn_dim * (2 if bidirectional else 1), emb_dim)

    def forward(self, z: torch.Tensor) -> torch.Tensor:
        z0 = z
        z_n = self.norm(z)
        b, n_u, n_a, e_dim = z_n.shape
        z_seq = self.rnn(z_n.reshape(b * n_u, n_a, e_dim))[0].reshape(b, n_u, n_a, -1)
        return z0 + self.fc(z_seq)


class Transpose(nn.Module):
    def __init__(self, dim0: int = 1, dim1: int = 2) -> None:
        super().__init__()
        self.dim0 = dim0
        self.dim1 = dim1

    def forward(self, z: torch.Tensor) -> torch.Tensor:
        return z.transpose(self.dim0, self.dim1)


class SeqBandModellingModule(nn.Module):
    def __init__(self, n_modules: int = 8, emb_dim: int = 128, rnn_dim: int = 256) -> None:
        super().__init__()
        layers: List[nn.Module] = []
        for _ in range(2 * n_modules):
            layers.append(ResidualRNN(emb_dim=emb_dim, rnn_dim=rnn_dim, bidirectional=True))
            layers.append(Transpose(1, 2))
        self.seqband = nn.Sequential(*layers)

    def forward(self, z: torch.Tensor) -> torch.Tensor:
        return self.seqband(z)


class NormMLP(nn.Module):
    def __init__(self, emb_dim: int, mlp_dim: int, bandwidth: int, in_channels: int = 1) -> None:
        super().__init__()
        self.bandwidth = bandwidth
        self.in_channels = in_channels
        self.norm = nn.LayerNorm(emb_dim)
        self.hidden = nn.Sequential(nn.Linear(emb_dim, mlp_dim), nn.Tanh())
        self.output = nn.Sequential(
            nn.Linear(mlp_dim, bandwidth * in_channels * 4),
            nn.GLU(dim=-1),
        )
        self.combined = nn.Sequential(self.norm, self.hidden, self.output)

    def forward(self, qb: torch.Tensor) -> torch.Tensor:
        # qb: [B, n_time, emb_dim] -> [B, in_channels, bandwidth, n_time, 2]
        batch, n_time, _ = qb.shape
        mb = self.combined(qb)
        mb = mb.reshape(batch, n_time, self.in_channels, self.bandwidth, 2)
        return mb.permute(0, 2, 3, 1, 4).contiguous()


class OverlappingMaskEstimationModule(nn.Module):
    def __init__(
        self,
        band_specs: List[Tuple[int, int]],
        freq_weights: List[torch.Tensor],
        n_freq: int = 1025,
        emb_dim: int = 128,
        mlp_dim: int = 512,
        in_channels: int = 1,
    ) -> None:
        super().__init__()
        self.band_specs = band_specs
        self.n_freq = n_freq
        self.in_channels = in_channels
        self.norm_mlp = nn.ModuleList(
            [NormMLP(emb_dim=emb_dim, mlp_dim=mlp_dim, bandwidth=(e - s), in_channels=in_channels) for s, e in band_specs]
        )
        for i, fw in enumerate(freq_weights):
            self.register_buffer(f"freq_weights/{i}", fw)

    def forward(self, q: torch.Tensor) -> torch.Tensor:
        batch, n_bands, n_time, _ = q.shape
        masks_reim = torch.zeros(
            (batch, self.in_channels, self.n_freq, n_time, 2),
            device=q.device,
            dtype=torch.float32,
        )
        for im in range(n_bands):
            fstart, fend = self.band_specs[im]
            mask_b = self.norm_mlp[im](q[:, im, :, :])
            fw = self.get_buffer(f"freq_weights/{im}")[None, None, :, None, None]
            masks_reim[:, :, fstart:fend, :, :] += mask_b * fw
        return masks_reim


class Bandit3StemModel(nn.Module):
    """Exact float32 real/imag PyTorch implementation of BandIt v2 (`bandit-mus64`, 3 stems)."""

    def __init__(self, fs: int = SAMPLE_RATE, n_fft: int = N_FFT) -> None:
        super().__init__()
        spec_def = MusicalBandsplitSpecification(nfft=n_fft, fs=fs, n_bands=64)
        band_specs = spec_def.get_band_specs()
        freq_weights = spec_def.get_freq_weights()

        self.band_split = BandSplitModule(band_specs=band_specs, emb_dim=128, in_channels=1)
        self.tf_model = SeqBandModellingModule(n_modules=8, emb_dim=128, rnn_dim=256)
        self.mask_estim = nn.ModuleDict(
            {
                stem: OverlappingMaskEstimationModule(
                    band_specs=band_specs,
                    freq_weights=freq_weights,
                    n_freq=n_fft // 2 + 1,
                    emb_dim=128,
                    mlp_dim=512,
                    in_channels=1,
                )
                for stem in STEMS
            }
        )

    def forward_masks(self, x_reim: torch.Tensor) -> Dict[str, torch.Tensor]:
        # x_reim: [B, 1, 1025, n_time, 2]
        z = self.band_split(x_reim)
        q = self.tf_model(z)
        return {stem: self.mask_estim[stem](q) for stem in STEMS}


class Bandit3StemEngine:
    """Thread-safe MPS-accelerated wrapper for 48 kHz BandIt v2 3-stem separation."""

    def __init__(self, device: Optional[str] = None, stft_normalized: bool = True) -> None:
        ckpt_path = ensure_bandit_3stem_weights()
        if device is None:
            device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.device = torch.device(device)
        self.stft_normalized = bool(stft_normalized)

        self.model = Bandit3StemModel(fs=SAMPLE_RATE, n_fft=N_FFT)
        raw_ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        raw_sd = raw_ckpt.get("state_dict", raw_ckpt) if isinstance(raw_ckpt, dict) else raw_ckpt
        clean_sd = {}
        for k, v in raw_sd.items():
            ck = k[6:] if k.startswith("model.") else k
            if ck in ("stft.window", "istft.window"):
                continue
            clean_sd[ck] = v.to(torch.float32) if torch.is_floating_point(v) else v
        self.model.load_state_dict(clean_sd, strict=True)
        self.model.eval()
        self.model.to(self.device)

        # Periodic Hann window matching torchaudio.transforms.Spectrogram default (`torch.hann_window`)
        self.hann_win = torch.hann_window(N_FFT, periodic=True, dtype=torch.float32)
        self.norm_scale = float(self.hann_win.pow(2.0).sum().sqrt().item()) if self.stft_normalized else 1.0

    def stft_batch(self, wav_batch: np.ndarray) -> torch.Tensor:
        """Computes CPU complex STFT [N, 1025, T] from [N, L] float32 waveforms."""
        arr = np.asarray(wav_batch, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[None, :]
        t = torch.from_numpy(np.ascontiguousarray(arr, dtype=np.float32))
        spec = torch.stft(
            t,
            n_fft=N_FFT,
            hop_length=HOP_LENGTH,
            win_length=N_FFT,
            window=self.hann_win,
            center=True,
            pad_mode="reflect",
            normalized=False,
            onesided=True,
            return_complex=True,
        )
        if self.stft_normalized:
            spec = spec / self.norm_scale
        return spec

    def istft_batch(self, spec_batch: torch.Tensor, length: int) -> np.ndarray:
        """Converts complex STFT [N, 1025, T] back to float32 [N, length]."""
        s = spec_batch * self.norm_scale if self.stft_normalized else spec_batch
        wav = torch.istft(
            s,
            n_fft=N_FFT,
            hop_length=HOP_LENGTH,
            win_length=N_FFT,
            window=self.hann_win,
            center=True,
            normalized=False,
            onesided=True,
            length=int(length),
        )
        return wav.numpy().astype(np.float32, copy=False)

    def infer_masks_for_specs(self, spec_cpu: torch.Tensor, batch_size: int = 8) -> Dict[str, torch.Tensor]:
        """Runs batched inference on MPS/CPU and returns complex CPU masks {stem: [N, 1025, T]}."""
        n_items = spec_cpu.shape[0]
        x_reim_all = torch.view_as_real(spec_cpu).unsqueeze(1).contiguous()  # [N, 1, 1025, T, 2]
        out_lists: Dict[str, List[torch.Tensor]] = {s: [] for s in STEMS}

        with torch.no_grad():
            for i0 in range(0, n_items, max(1, batch_size)):
                xb = x_reim_all[i0 : i0 + batch_size]
                try:
                    masks_dev = self.model.forward_masks(xb.to(self.device))
                    for s in STEMS:
                        m_cpu = torch.view_as_complex(masks_dev[s].squeeze(1).to("cpu").contiguous())
                        out_lists[s].append(m_cpu)
                except Exception:
                    if self.device.type != "cpu":
                        self.device = torch.device("cpu")
                        self.model.to(self.device)
                        masks_dev = self.model.forward_masks(xb)
                        for s in STEMS:
                            m_cpu = torch.view_as_complex(masks_dev[s].squeeze(1).contiguous())
                            out_lists[s].append(m_cpu)
                    else:
                        raise

        return {s: torch.cat(out_lists[s], dim=0) for s in STEMS}

    def separate_chunks(
        self,
        wav_batch: np.ndarray,
        batch_size: int = 8,
        return_specs: bool = False,
        return_wavs: bool = True,
    ) -> dict:
        """
        Separates a batch `[N, L]` of 48 kHz float32 audio segments into `speech`, `music`, `sfx`.
        """
        arr = np.asarray(wav_batch, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[None, :]
        orig_len = arr.shape[1]
        # Guard degenerate short arrays
        pad_len = max(CHUNK_SAMPLES if orig_len == CHUNK_SAMPLES else orig_len, HOP_LENGTH * 2)
        if orig_len < pad_len:
            arr = np.pad(arr, ((0, 0), (0, pad_len - orig_len)), mode="constant")

        spec_mix = self.stft_batch(arr)
        masks = self.infer_masks_for_specs(spec_mix, batch_size=batch_size)
        stem_specs = {s: spec_mix * masks[s] for s in STEMS}

        res: dict = {}
        if return_specs:
            res["mix_spec"] = spec_mix
            res["specs"] = stem_specs
            res["masks"] = masks
        if return_wavs:
            res["wavs"] = {
                s: self.istft_batch(stem_specs[s], length=arr.shape[1])[:, :orig_len]
                for s in STEMS
            }
        return res


def get_3stem_engine(device: Optional[str] = None, stft_normalized: bool = True) -> Bandit3StemEngine:
    global _ENGINE_3STEM_SINGLETON
    if _ENGINE_3STEM_SINGLETON is None:
        with _ENGINE_3STEM_LOCK:
            if _ENGINE_3STEM_SINGLETON is None:
                _ENGINE_3STEM_SINGLETON = Bandit3StemEngine(device=device, stft_normalized=stft_normalized)
    return _ENGINE_3STEM_SINGLETON
