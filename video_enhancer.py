#!/usr/bin/env python3
"""
Video Enhancer & Bumper Stitcher for The Silent Game Archive.
- Normalizes audio to broadcast -14 LUFS.
- Stitches 3s Channel Intro & 10s End Screen Outro.
- Hardware-accelerated Apple Silicon VideoToolbox encoding.
- Reduces raw ProRes 20GB-80GB files to pristine, fast-uploading 4K/1080p MP4s.
"""

import os
import sys
import subprocess
import json
from datetime import timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
INTRO_PATH = os.path.join(ASSETS_DIR, "channel_intro_3s.mp4")
OUTRO_PATH = os.path.join(ASSETS_DIR, "channel_outro_10s.mp4")

def enhance_and_stitch_video(raw_video_path, output_path=None):
    if not os.path.exists(raw_video_path):
        raise FileNotFoundError(f"Video file not found: {raw_video_path}")

    if not os.path.exists(INTRO_PATH) or not os.path.exists(OUTRO_PATH):
        from media_bumper_generator import build_video_bumpers
        build_video_bumpers()

    dirname = os.path.dirname(raw_video_path)
    base_name = os.path.splitext(os.path.basename(raw_video_path))[0]
    if output_path is None:
        output_path = os.path.join(dirname, f"{base_name}_enhanced.mp4")

    print(f"\n==========================================")
    print(f"🎬 [VIDEO ENHANCER] Enhancing: {os.path.basename(raw_video_path)}")
    print(f"==========================================")
    print(f"Input: {raw_video_path} ({round(os.path.getsize(raw_video_path)/(1024**3), 2)} GB)")

    # 1. Probe input video properties
    cmd_probe = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,duration",
        "-of", "json", raw_video_path
    ]
    probe_res = subprocess.run(cmd_probe, capture_output=True, text=True)
    probe_data = json.loads(probe_res.stdout)
    stream = probe_data.get("streams", [{}])[0]
    width = int(stream.get("width", 1920))
    height = int(stream.get("height", 1080))

    bitrate = "40M" if width >= 2560 else "25M"
    print(f"Detected Resolution: {width}x{height} | Target Bitrate: {bitrate}")

    # 2. Filtergraph: Scale bumpers if needed, normalize audio to -14 LUFS, concat [intro + video + outro]
    filter_complex = (
        f"[0:v]scale={width}:{height},setsar=1,fps=60[intro_v];"
        f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[intro_a];"
        f"[1:v]scale={width}:{height},setsar=1,fps=60[main_v];"
        f"[1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
        f"loudnorm=I=-14:LRA=11:TP=-1.5[main_a];"
        f"[2:v]scale={width}:{height},setsar=1,fps=60[outro_v];"
        f"[2:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[outro_a];"
        f"[intro_v][intro_a][main_v][main_a][outro_v][outro_a]concat=n=3:v=1:a=1[outv][outa]"
    )

    cmd_stitch = [
        "ffmpeg", "-y",
        "-i", INTRO_PATH,
        "-i", raw_video_path,
        "-i", OUTRO_PATH,
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "h264_videotoolbox", "-b:v", bitrate,
        "-c:a", "aac", "-b:a", "320k",
        "-movflags", "+faststart",
        output_path
    ]

    print("Encoding broadcast-ready enhanced master with Apple Silicon VideoToolbox...")
    res = subprocess.run(cmd_stitch)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg stitching failed with code {res.returncode}")

    out_size = os.path.getsize(output_path)
    print(f"✅ Enhancement Complete: {output_path}")
    print(f"New File Size: {round(out_size / (1024**3), 2)} GB (Pristine quality with Intro & Outro)")
    return output_path

if __name__ == "__main__":
    if len(sys.argv) > 1:
        target = sys.argv[1]
        out = sys.argv[2] if len(sys.argv) > 2 else None
        enhance_and_stitch_video(target, out)
