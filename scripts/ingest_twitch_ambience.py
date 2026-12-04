#!/opt/homebrew/bin/python3.11
"""
Twitch VOD / Stream Recording Ingest for @thesilentambiencearchive
===================================================================
Accepts either a local Twitch recording file OR a Twitch VOD URL (`yt-dlp`),
trims opening/closing stream slates, applies Copyright Music Shield v3 +
-15.0 LUFS mastering, and deposits `Ambience_<Game>_<Scene>.mp4` into
`Unprocessed videos/` so `video_folder_watcher.py` automatically classifies
`is_ambiance=True` and uploads to @thesilentambiencearchive.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

FFMPEG_BIN = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE_BIN = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
WATCH_DIR = os.path.join(BASE_DIR, "Unprocessed videos")


def _probe_duration(video_path: str) -> float:
    try:
        res = subprocess.run(
            [FFPROBE_BIN, "-v", "quiet", "-print_format", "json", "-show_format", video_path],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return float((json.loads(res.stdout or "{}").get("format") or {}).get("duration") or 0.0)
    except Exception:
        return 0.0


def _detect_opening_black_slate_end(video_path: str, max_scan_sec: float = 180.0) -> float:
    """Finds end of opening black/static stream slate via ffmpeg blackdetect."""
    try:
        res = subprocess.run(
            [
                FFMPEG_BIN, "-hide_banner", "-t", str(max_scan_sec),
                "-i", video_path, "-vf", "blackdetect=d=2.0:pix_th=0.10", "-an", "-f", "null", "-",
            ],
            capture_output=True,
            text=True,
            timeout=45,
        )
        matches = re.findall(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)", res.stderr or "")
        for bs, be in matches:
            if float(bs) <= 5.0:
                return min(max_scan_sec, float(be) + 0.5)
    except Exception:
        pass
    return 0.0


def ingest_twitch_ambience(
    input_src: str,
    game_title: str = "Grand Theft Auto VI",
    scene_label: str = "World Soundscape",
    trim_start_sec: float = 0.0,
    trim_end_sec: float = 0.0,
    auto_trim_slate: bool = True,
) -> dict:
    from audio_mastering import master_video_audio
    from copyright_music_shield import strip_copyrighted_music_from_video

    os.makedirs(WATCH_DIR, exist_ok=True)
    tmp_dir = tempfile.mkdtemp(prefix="sa_twitch_amb_")
    try:
        is_url = str(input_src or "").startswith(("http://", "https://"))
        if is_url:
            raw_dl = os.path.join(tmp_dir, "twitch_vod.mp4")
            subprocess.run(
                [
                    sys.executable, "-m", "yt_dlp",
                    "-f", "bestvideo+bestaudio/best",
                    "--merge-output-format", "mp4",
                    "-o", raw_dl,
                    input_src,
                ],
                check=True,
                timeout=3600,
            )
            src_path = raw_dl
        else:
            src_path = os.path.abspath(input_src)
            if not os.path.exists(src_path):
                return {"status": "error", "error": f"missing_input: {src_path}"}

        dur = _probe_duration(src_path)
        if dur < 30.0:
            return {"status": "error", "error": f"too_short: {dur:.1f}s"}

        start_s = float(trim_start_sec or 0.0)
        if auto_trim_slate and start_s <= 0.0:
            start_s = _detect_opening_black_slate_end(src_path)
        end_s = max(start_s + 20.0, dur - float(trim_end_sec or 0.0))

        g_slug = re.sub(r"[^a-zA-Z0-9]+", "_", str(game_title)).strip("_")
        s_slug = re.sub(r"[^a-zA-Z0-9]+", "_", str(scene_label)).strip("_")
        staged_mp4 = os.path.join(tmp_dir, f"Ambience_{g_slug}_{s_slug}.mp4")
        final_mp4 = os.path.join(WATCH_DIR, f"Ambience_{g_slug}_{s_slug}.mp4")

        cmd = [FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error"]
        if start_s > 0.5:
            cmd += ["-ss", f"{start_s:.2f}"]
        cmd += ["-i", src_path]
        if end_s < dur - 0.5:
            cmd += ["-t", f"{end_s - start_s:.2f}"]
        cmd += ["-c", "copy", "-movflags", "+faststart", staged_mp4]
        subprocess.run(cmd, check=True, timeout=900)

        shield_res = strip_copyrighted_music_from_video(
            staged_mp4, game_title=f"{game_title} Ambience", in_place=True, force=False
        )
        audio_res = master_video_audio(
            staged_mp4, in_place=True, target_lufs=-15.0, has_live_commentary=False, game_title=game_title
        )
        shutil.move(staged_mp4, final_mp4)
        return {
            "status": "ready_in_watch_dir",
            "output_path": final_mp4,
            "trimmed_start_sec": round(start_s, 2),
            "copyright_music_shield": shield_res.get("status"),
            "audio_mastering": audio_res.get("status") if isinstance(audio_res, dict) else "ok",
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Ingest Twitch VOD/recording into Ambience Archive queue.")
    parser.add_argument("--input", required=True, help="Local video file path OR Twitch VOD URL.")
    parser.add_argument("--game", default="Grand Theft Auto VI", help="Game title (default: Grand Theft Auto VI).")
    parser.add_argument("--scene", default="World Soundscape", help="Scenic subtitle label.")
    parser.add_argument("--trim-start-sec", type=float, default=0.0)
    parser.add_argument("--trim-end-sec", type=float, default=0.0)
    parser.add_argument("--no-auto-slate-trim", action="store_true")
    args = parser.parse_args()
    res = ingest_twitch_ambience(
        args.input,
        game_title=args.game,
        scene_label=args.scene,
        trim_start_sec=args.trim_start_sec,
        trim_end_sec=args.trim_end_sec,
        auto_trim_slate=not args.no_auto_slate_trim,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
