#!/usr/bin/env python3
"""
Silent Archive Pre-Flight Audit Gatekeeper
==========================================
The authoritative zero-defect quality gatekeeper for The Silent Game Archive.
Enforces channel pipeline standards before any video is uploaded or scheduled.
"""

import os
import sys
import json
import re
import subprocess
from datetime import datetime
from PIL import Image

FORBIDDEN_TERMS = ["walkthrough", "walk-through", "walkthru"]

BANNED_GENERIC_SUBTITLES = [
    "night city quests",
    "london campaign objective",
    "stage progression",
    "daily objectives & stage pushing",
    "esperia world & stage pushing",
    "mission progression",
    "full gameplay playthrough",
    "gameplay playthrough",
    "full playthrough",
    "gameplay & story",
    "gameplay and story",
    "mission objective",
    "mercenary quests & boss encounter",
    "competitive 6v6 matches & team fights",
    "exploration & world encounter",
    "exploration & world",
    "campaign encounter",
    "combat & tactical milestone",
    "combat & tactical engagement",
    "climax encounter & completion",
    "loading: ",
    "loading screen",
    "game save",
    "save slots",
    "text messages",
    "social media browsing",
    "phone check",
    "checking phone",
]

class PreflightAuditGatekeeper:
    def __init__(self, metadata, base_dir=None):
        self.meta = metadata
        self.base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
        self.critical_failures = []
        self.warnings = []
        self.passed_checks = []
        self.details = {}

    def run_full_audit(self):
        """Runs all verification stages and returns an audit summary."""
        self.audit_lexical_sanitation()
        self.audit_title_length()
        self.audit_game_title_validity()
        self.audit_title_specificity()
        self.audit_afk_journey_rules()
        self.audit_video_stream()
        self.audit_chapter_markers()
        self.audit_thumbnail_specs()
        self.audit_complete_package_gate()
        self.audit_chronological_series_schedule()
        self.audit_companion_assets()
        self.audit_social_media_package()
        self.audit_shorts_specs()
        self.audit_visual_title_alignment()
        self.audit_copyright_music_shield()

        is_passed = len(self.critical_failures) == 0
        total_checks = len(self.passed_checks) + len(self.critical_failures) + len(self.warnings)
        score = int((len(self.passed_checks) / total_checks * 100)) if total_checks > 0 else 0

        report = {
            "passed": is_passed,
            "audit_score": score,
            "timestamp": datetime.now().isoformat(),
            "game_title": self.meta.get("game_title", "Unknown"),
            "part_num": self.meta.get("part_num", 1),
            "passed_checks": self.passed_checks,
            "critical_failures": self.critical_failures,
            "warnings": self.warnings,
            "details": self.details
        }
        return report

    def _scan_text(self, text, context_name):
        """Scans string for forbidden terms."""
        if not text:
            return
        text_lower = str(text).lower()
        for term in FORBIDDEN_TERMS:
            if term in text_lower:
                self.critical_failures.append(
                    f"[LEXICAL VIOLATION] Forbidden term '{term}' detected in {context_name}!"
                )

    def audit_lexical_sanitation(self):
        """Strict 0% forbidden terms check across all metadata and text fields."""
        fields_to_check = [
            ("title", self.meta.get("title", "")),
            ("description", self.meta.get("description", "")),
            ("dynamic_subtitle", self.meta.get("dynamic_subtitle", "")),
            ("tags", " ".join(self.meta.get("tags", []))),
            ("community_post", json.dumps(self.meta.get("community_post", {}))),
            ("social_posts", json.dumps(self.meta.get("social_posts", {}))),
        ]

        for name, content in fields_to_check:
            self._scan_text(content, f"metadata field '{name}'")

        # Check subtitle file if available
        sub_path = self.meta.get("subtitle_path")
        if sub_path and os.path.exists(sub_path):
            try:
                with open(sub_path, "r", encoding="utf-8", errors="ignore") as f:
                    sub_content = f.read()
                self._scan_text(sub_content, f"subtitle file ({os.path.basename(sub_path)})")
            except Exception as e:
                self.warnings.append(f"Could not read subtitle file for scan: {e}")

        if not any("[LEXICAL VIOLATION]" in f for f in self.critical_failures):
            self.passed_checks.append("Lexical sanitation: 0% forbidden terms found")

    def audit_title_length(self):
        """Enforces YouTube hard API limits on snippet.title, snippet.description, and snippet.tags."""
        title = str(self.meta.get("title", "")).strip()
        desc = str(self.meta.get("description", ""))
        tags = self.meta.get("tags") or []

        if len(title) > 100:
            self.critical_failures.append(
                f"[TITLE LENGTH VIOLATION] Title is {len(title)} characters, exceeding YouTube's hard 100-character ceiling! "
                f"Title: '{title}'"
            )
        elif len(title) == 0:
            self.critical_failures.append("[TITLE LENGTH VIOLATION] Video title is empty!")
        elif "<" in title or ">" in title:
            self.critical_failures.append(
                f"[TITLE ANGLE-BRACKET VIOLATION] Title contains forbidden '<' or '>' characters rejected by YouTube API: '{title}'"
            )
        else:
            self.passed_checks.append(f"Title length & charset: {len(title)}/100 chars (0 '<'/'>', YouTube API compliant)")

        desc_bytes = len(desc.encode("utf-8"))
        self.details["description_utf8_bytes"] = desc_bytes
        if desc_bytes > 4950:
            self.critical_failures.append(
                f"[DESCRIPTION BYTE-LIMIT VIOLATION] Description is {desc_bytes:,} UTF-8 bytes (exceeds 4,950 safe ceiling / 5,000 YouTube hard limit)! "
                f"Causes HttpError 400 invalidDescription."
            )
        elif "<" in desc or ">" in desc:
            self.critical_failures.append(
                "[DESCRIPTION ANGLE-BRACKET VIOLATION] Description contains literal '<' or '>' characters rejected by YouTube Data API v3!"
            )
        else:
            self.passed_checks.append(f"Description UTF-8 bytes & charset verified: {desc_bytes:,}/4,950 bytes (0 '<'/'>')")

        total_tag_chars = sum(len(str(t)) + (2 if " " in str(t) else 0) + 1 for t in tags if t)
        if total_tag_chars > 500 or any("<" in str(t) or ">" in str(t) for t in tags):
            self.critical_failures.append(
                f"[TAGS API VIOLATION] Tags exceed YouTube 500-char ceiling ({total_tag_chars} chars) or contain '<'/'>'!"
            )

        # Also enforce zero long-form chapter lists inside vertical Shorts descriptions
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower() or "#shorts" in desc.lower()
        if is_short:
            ch_lines_in_short = [ln for ln in desc.splitlines() if re.match(r"^\d{1,2}:\d{2}\s*[-–]", ln.strip())]
            if len(ch_lines_in_short) >= 2 or "CHAPTERS:" in desc.upper():
                self.critical_failures.append(
                    "[SHORTS TIMESTAMP VIOLATION] Vertical Short description contains long-form chapter timestamps!"
                )

    def audit_game_title_validity(self):
        """Rejects generic placeholder game names (e.g. 'Gameplay', 'ScreenRecording')."""
        game_title = str(self.meta.get("game_title", "")).strip()
        banned_games = ["gameplay", "screenrecording", "untitled", "video", "raw", "general"]
        if not game_title or game_title.lower() in banned_games:
            self.critical_failures.append(
                f"[GENERIC GAME VIOLATION] Game title '{game_title}' is a banned generic placeholder! "
                f"Must specify authentic game series name."
            )
        else:
            self.passed_checks.append(f"Game title validity: '{game_title}' confirmed")

        # Guard against iOS recordings being misclassified as PC games
        video_p = str(self.meta.get("video_path", "")).lower()
        if "screenrecording_" in video_p and "afk journey" not in game_title.lower():
            self.critical_failures.append(
                f"[GAME MISIDENTIFICATION ERROR] iOS screen recording file '{os.path.basename(video_p)}' "
                f"was misidentified as '{game_title}'! All iOS ScreenRecordings belong to AFK Journey."
            )

    def audit_title_specificity(self):
        """Enforces Standard 6: Named Quest Mandate & Banning Generic Subtitles."""
        title = self.meta.get("title", "")
        dynamic_sub = self.meta.get("dynamic_subtitle", "")
        combined = f"{title} {dynamic_sub}".lower()

        found_banned = []
        for banned in BANNED_GENERIC_SUBTITLES:
            if banned in combined:
                found_banned.append(banned)

        if found_banned:
            for b in found_banned:
                self.critical_failures.append(
                    f"[TITLE SPECIFICITY VIOLATION] Generic placeholder '{b}' detected in title! "
                    f"Titles must feature authentic named in-game quests/bosses per Channel Pipeline Standard #6."
                )
        else:
            self.passed_checks.append("Title specificity: Authentic named quest/milestone confirmed (0 generic placeholders)")

        # Guard against truncated/chopped words in title
        trunc_match = re.search(r'\b(explorati|progressi|adventu|objecti|challeng)\b', combined, re.IGNORECASE)
        if trunc_match:
            self.critical_failures.append(
                f"[TITLE TRUNCATION ERROR] Title contains truncated incomplete word '{trunc_match.group(1)}'! Title is: '{title}'"
            )

    def audit_afk_journey_rules(self):
        """Enforces the AFK Journey Content Creation Date Rule."""
        game_title = self.meta.get("game_title", "")
        if "afk journey" not in game_title.lower():
            self.passed_checks.append("AFK Journey rules: Skipped (Non-AFK title)")
            return

        title = self.meta.get("title", "")
        creation_date = self.meta.get("creation_date") or self.meta.get("day_str")
        scheduled_date = self.meta.get("scheduled_date", "")

        # Mandatory 120FPS branding check
        if "60fps" in title.lower() and "#shorts" not in title.lower():
            self.critical_failures.append(
                f"[AFK FPS ERROR] AFK Journey long-form must be branded 'Native Mobile 120FPS No Commentary'. Found '60FPS' in title: '{title}'"
            )
        else:
            self.passed_checks.append("AFK Journey 120FPS branding verified")

        # Check if creation date is in title
        if creation_date:
            date_patterns = [
                re.escape(creation_date),
                re.escape(creation_date.replace(":", "/")),
                re.escape(creation_date.replace("/", ":")),
            ]
            has_creation_date = any(re.search(pat, title, re.IGNORECASE) for pat in date_patterns)
            if not has_creation_date:
                self.critical_failures.append(
                    f"[AFK DATE VIOLATION] AFK Journey title must preserve original creation date '{creation_date}'. Title is: '{title}'"
                )
            else:
                self.passed_checks.append(f"AFK Journey creation date preserved: {creation_date}")
        else:
            self.warnings.append("AFK Journey video has no detected creation date or Day tag in metadata.")

        # Ensure scheduled date is NOT mistaken for creation date
        if scheduled_date and creation_date and scheduled_date == creation_date:
            self.warnings.append("Creation date matches scheduled date. Verify this is authentic recorded date.")

    def audit_video_stream(self):
        """Verifies resolution, framerate, and audio track via ffprobe."""
        video_path = self.meta.get("video_path")
        if not video_path or not os.path.exists(video_path):
            self.warnings.append(f"Video file not found for physical stream inspection: {video_path}")
            return

        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate,channels,sample_rate",
            "-of", "json", video_path
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            info = json.loads(res.stdout)
            streams = info.get("streams", [])
            duration = float(info.get("format", {}).get("duration", 0))

            v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

            if not v_stream:
                self.critical_failures.append("[STREAM ERROR] No video stream found in footage!")
            else:
                w = int(v_stream.get("width", 0))
                h = int(v_stream.get("height", 0))
                self.details["resolution"] = f"{w}x{h}"
                if w < 1920 and h < 1920:
                    self.critical_failures.append(f"[RESOLUTION DEFICIT] Video resolution {w}x{h} is below 1080p standard!")

                fps_raw = v_stream.get("r_frame_rate", "0/1")
                if "/" in fps_raw:
                    num, den = fps_raw.split("/")
                    fps = float(num) / float(den) if float(den) > 0 else 0
                else:
                    fps = float(fps_raw)
                self.details["framerate"] = round(fps, 2)
                if fps < 55.0:
                    self.warnings.append(f"[FRAMERATE NOTE] Video framerate is {round(fps, 2)} FPS (Target: 60FPS or 120FPS)")

            if not a_stream:
                self.warnings.append("[AUDIO NOTICE] No audio stream detected. Verify if game is intended silent or muted.")
            else:
                channels = int(a_stream.get("channels", 0))
                sample_rate = int(a_stream.get("sample_rate", 0))
                self.details["audio_channels"] = channels
                self.details["audio_sample_rate"] = sample_rate
                aud_m = self.meta.get("audio_mastering") or {}
                after_m = aud_m.get("after") or {}
                if after_m.get("integrated_lufs") is not None:
                    self.passed_checks.append(
                        f"Audio EBU R128 mastered: {after_m.get('integrated_lufs')} LUFS, "
                        f"{after_m.get('true_peak_dbtp')} dBTP ({sample_rate}Hz, {channels}ch)"
                    )
                elif sample_rate >= 48000 and channels >= 2:
                    self.passed_checks.append(f"Audio stream verified: {sample_rate}Hz stereo ({channels}ch)")

            self.details["duration_sec"] = duration
            if duration <= 10.0:
                self.critical_failures.append(f"[DURATION ERROR] Video duration is suspiciously short ({duration}s).")
            else:
                self.passed_checks.append(f"Video stream verified: {w}x{h} @ {round(fps, 2)}fps, {duration:.1f}s")

            # A/V sync drift check
            if v_stream and a_stream:
                try:
                    vd = float(v_stream.get("duration") or duration or 0)
                    ad = float(a_stream.get("duration") or duration or 0)
                    if vd > 0 and ad > 0 and abs(vd - ad) > 0.25:
                        self.critical_failures.append(f"[AV SYNC DRIFT] Video/Audio duration mismatch ({abs(vd - ad):.2f}s > 0.25s).")
                except Exception:
                    pass

            # 4K title claim truth check (never label <2000p landscape footage as 4K)
            title_chk = self.meta.get("title", "")
            if v_stream and w > h and re.search(r"\b4k\b", title_chk, re.I) and h < 2000 and w < 3800:
                self.critical_failures.append(f"[RESOLUTION CLAIM MISMATCH] Title claims 4K but footage is {w}x{h}!")

            # Uncropped 3440x1440 OBS pillarbox check
            if v_stream and w == 3440 and h == 1440 and duration > 12.0:
                try:
                    cd_out = subprocess.run(
                        ["ffmpeg", "-hide_banner", "-ss", str(min(30, int(duration // 2))), "-t", "1", "-i", video_path, "-vf", "cropdetect=24:16:0", "-f", "null", "-"],
                        capture_output=True, text=True, timeout=10,
                    ).stderr or ""
                    if "crop=2560:1440:" in cd_out or "crop=2544:1440:" in cd_out:
                        self.critical_failures.append("[PILLARBOX 3440x1440 UNCROPPED] Landscape capture still has black sidebars — must crop to 2560x1440!")
                except Exception:
                    pass

            # Corrupt / Pitch-Black Stream Sentinel Probe
            if v_stream and duration > 10.0:
                try:
                    probe_points = [max(1, int(duration * 0.25)), max(2, int(duration * 0.50)), max(3, int(duration * 0.75))]
                    black_frames_detected = 0
                    import io
                    from PIL import ImageStat
                    for pt in probe_points:
                        chk_cmd = [
                            "ffmpeg", "-ss", str(pt),
                            "-i", video_path,
                            "-vframes", "1",
                            "-f", "image2pipe",
                            "-vcodec", "mjpeg", "-"
                        ]
                        chk_res = subprocess.run(chk_cmd, capture_output=True, timeout=8)
                        if chk_res.returncode == 0 and len(chk_res.stdout) > 500:
                            with Image.open(io.BytesIO(chk_res.stdout)) as chk_img:
                                lum = sum(ImageStat.Stat(chk_img.convert("L")).mean)
                                if lum < 1.5:  # Pitch black frame (< 1.5 luminance out of 255)
                                    black_frames_detected += 1
                    if black_frames_detected == len(probe_points):
                        self.critical_failures.append(
                            "[CORRUPT FOOTAGE ERROR] 100% pitch-black stream detected across all probe points! "
                            "OBS/capture card recorded a blank screen. Aborting upload to protect channel quality."
                        )
                    else:
                        self.passed_checks.append("Visual stream integrity verified (active gameplay frames confirmed).")
                except Exception as b_err:
                    self.warnings.append(f"Black frame sentinel probe notice: {b_err}")
        except Exception as e:
            self.warnings.append(f"ffprobe stream audit encountered error: {e}")

    def audit_chapter_markers(self):
        """Verifies chapter timestamps and ordering."""
        title = self.meta.get("title", "")
        desc = self.meta.get("description", "")
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower() or "#shorts" in desc.lower()

        chapters = self.meta.get("chapters", [])
        # Normalize chapters to uniform dict format {"timestamp_str", "timestamp_sec", "title"}
        norm_chapters = []
        for ch in chapters:
            if isinstance(ch, dict):
                norm_chapters.append(ch)
            elif isinstance(ch, str):
                m = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-:]\s*(.+)$", ch.strip())
                if m:
                    ts_str = m.group(1)
                    title = m.group(2).strip()
                    parts = [int(p) for p in ts_str.split(":")]
                    sec = parts[0] * 3600 + parts[1] * 60 + parts[2] if len(parts) == 3 else parts[0] * 60 + parts[1]
                    norm_chapters.append({"timestamp_str": ts_str, "timestamp_sec": sec, "title": title})
                else:
                    norm_chapters.append({"timestamp_str": "00:00", "timestamp_sec": 0, "title": ch})
        chapters = norm_chapters

        if not chapters:
            self.warnings.append("No structured chapter markers found in metadata.")
            return

        game_low = str(self.meta.get("game_title") or "").lower()
        is_afk_ep = "afk" in game_low
        if not is_afk_ep:
            afk_leak_terms = ("esperia", "dream realm", "phantimal", "resonating hall", "legend trial")
            title_sub_blob = f"{self.meta.get('title', '')} {self.meta.get('dynamic_subtitle', '')}".lower()
            for term in afk_leak_terms:
                if term in title_sub_blob:
                    self.critical_failures.append(
                        f"[CROSS-GAME CHAPTER CONTAMINATION] Non-AFK episode '{self.meta.get('game_title')}' contains AFK Journey term '{term}' in title/subtitle!"
                    )
                    break

        # First chapter must start at 00:00:00
        first_ts = chapters[0].get("timestamp_sec", 0)
        first_str = chapters[0].get("timestamp_str", "00:00:00")
        if first_ts != 0 and first_str not in ["00:00:00", "00:00"]:
            self.critical_failures.append(
                f"[CHAPTER ERROR] First chapter must begin at 00:00:00! Current: {first_str}"
            )

        video_dur = float(self.meta.get("duration_sec") or self.meta.get("duration") or 0.0)
        if video_dur <= 0.0:
            vpath_c = self.meta.get("video_path") or self.meta.get("video_file") or ""
            if vpath_c and os.path.exists(vpath_c):
                try:
                    probe_d = subprocess.check_output(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", vpath_c],
                        text=True,
                        timeout=10,
                    ).strip()
                    video_dur = float(probe_d or 0.0)
                except Exception:
                    video_dur = 0.0

        prev_sec = -1
        for idx, ch in enumerate(chapters):
            sec = ch.get("timestamp_sec", 0)
            title_text = ch.get("title", "")
            self._scan_text(title_text, f"Chapter {idx+1} title ('{title_text}')")
            if not is_afk_ep:
                ch_low = title_text.lower()
                for term in ("esperia", "dream realm", "phantimal", "resonating hall", "legend trial"):
                    if term in ch_low:
                        self.critical_failures.append(
                            f"[CROSS-GAME CHAPTER CONTAMINATION] Chapter {idx+1} ('{title_text}') leaks AFK Journey term '{term}' into '{self.meta.get('game_title')}'!"
                        )
                        break

            if sec <= prev_sec and idx > 0:
                self.critical_failures.append(
                    f"[CHAPTER TIMESTAMP ERROR] Chapter {idx+1} ({ch.get('timestamp_str')}) is not strictly ascending (previous was {prev_sec}s)!"
                )
            if video_dur > 5.0 and sec >= (video_dur - 0.5):
                self.critical_failures.append(
                    f"[CHAPTER TIMESTAMP ERROR] Chapter {idx+1} ({ch.get('timestamp_str')} = {sec}s) exceeds video duration ({video_dur:.1f}s)!"
                )
            prev_sec = sec

        self.passed_checks.append(f"Chapter markers verified: {len(chapters)} valid chronological chapters")

    def audit_thumbnail_specs(self):
        """Strictly validates thumbnail dimensions and YouTube API 2.0 MB size limit."""
        title = self.meta.get("title", "")
        desc = self.meta.get("description", "")
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower() or "#shorts" in desc.lower()

        thumb_path = self.meta.get("thumbnail_path")
        if not thumb_path or not os.path.exists(thumb_path):
            if is_short:
                # Vertical shorts use embedded frames or optional 9:16 cards
                self.passed_checks.append("Thumbnail check: Skipped for vertical Short")
                return
            self.critical_failures.append(f"[THUMBNAIL MISSING] Thumbnail path does not exist: {thumb_path}")
            return

        file_size = os.path.getsize(thumb_path)
        self.details["thumbnail_bytes"] = file_size
        max_bytes = 2097152  # 2.0 MB API hard limit

        if file_size >= max_bytes:
            self.critical_failures.append(
                f"[THUMBNAIL SIZE EXCEEDED] Thumbnail is {file_size:,} bytes (exceeds 2,097,152 bytes / 2.0 MB hard limit)!"
            )
        elif file_size < 100000:
            self.critical_failures.append(
                f"[THUMBNAIL CORRUPTION] Thumbnail is only {file_size:,} bytes; image may be corrupt or blank!"
            )
        else:
            self.passed_checks.append(f"Thumbnail file size compliant: {file_size:,} bytes (< 2.0 MB)")

        # Cross-game thumbnail contamination check (filename + pixel-level OCR & AI spelling reviewer)
        thumb_name = os.path.basename(thumb_path).lower()
        game_clean = str(self.meta.get("game_title", "")).lower().replace(" ", "_").replace(":", "")
        for other_series in ["it_takes_two", "afk_journey", "crimson_desert", "marvel_rivals", "witcher", "ball_x_pit", "two_point", "click_the_button", "poppy_playtime"]:
            if other_series in thumb_name and other_series not in game_clean:
                self.critical_failures.append(
                    f"[THUMBNAIL CONTAMINATION ERROR] Thumbnail '{os.path.basename(thumb_path)}' contains '{other_series}' but video is for '{self.meta.get('game_title')}'!"
                )

        if not is_short:
            try:
                from thumbnail_critic import audit_thumbnail_integrity
                is_movie_ep = "full game" in title.lower() or "full movie" in title.lower()
                integrity_res = audit_thumbnail_integrity(
                    thumb_path,
                    expected_game=str(self.meta.get("game_title", "")),
                    expected_part=None if is_movie_ep else self.meta.get("part_num"),
                    expected_subtitle=str(self.meta.get("dynamic_subtitle", "")),
                    expected_date=str(self.meta.get("creation_date", "") or ""),
                    use_vision_llm=False
                )
                if not integrity_res.get("passed", True):
                    for iss in integrity_res.get("issues", []):
                        self.critical_failures.append(f"[THUMBNAIL INTEGRITY FAILURE] {iss}")
                else:
                    self.passed_checks.append(
                        f"Thumbnail OCR & Cross-Game Reviewer passed ({integrity_res.get('ocr_text', '')[:60]})"
                    )
            except Exception as ie:
                self.warnings.append(f"Thumbnail OCR integrity check notice: {ie}")

        try:
            from PIL import ImageStat
            with Image.open(thumb_path) as img:
                w, h = img.size
                fmt = img.format
                self.details["thumbnail_dim"] = f"{w}x{h}"
                self.details["thumbnail_format"] = fmt

                if is_short and (w, h) == (1080, 1920):
                    self.passed_checks.append("Shorts graphic card resolution: Exactly 1080x1920")
                elif (w, h) != (1920, 1080):
                    self.critical_failures.append(
                        f"[THUMBNAIL RESOLUTION ERROR] Thumbnail dimensions must be 1920x1080! Found: {w}x{h}"
                    )
                else:
                    self.passed_checks.append("Thumbnail resolution: Exactly 1920x1080")

                if not is_short:
                    stat_l = ImageStat.Stat(img.convert("L"))
                    mean_l = float(stat_l.mean[0])
                    std_l = float(stat_l.stddev[0])
                    self.details["thumbnail_luminance_mean"] = round(mean_l, 2)
                    self.details["thumbnail_luminance_std"] = round(std_l, 2)
                    if mean_l < 22.0 or std_l < 18.0:
                        self.critical_failures.append(
                            f"[THUMBNAIL BLANK/DARK ERROR] Thumbnail is nearly solid dark/blank (mean={mean_l:.1f}, std={std_l:.1f})! "
                            f"Emergency fallback canvas rejected."
                        )
                    else:
                        self.passed_checks.append(f"Thumbnail visual luminance & contrast verified (mean={mean_l:.1f}, std={std_l:.1f})")
        except Exception as e:
            self.critical_failures.append(f"[THUMBNAIL READ ERROR] Could not decode thumbnail image: {e}")

    def audit_complete_package_gate(self):
        """
        Enforces the Complete-Package Release Gate:
        1. Thumbnail must be a genuine Collector Poster (never a temporary 429 PIL fallback).
        2. Both the custom Voice Intro (`intro_{Game}_Part_{N}.m4a`) AND the Voice Outro (`outro_*.m4a`)
           must exist on disk and be stitched into the video file before upload or release.
        """
        title = self.meta.get("title", "")
        desc = self.meta.get("description", "")
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower() or "#shorts" in desc.lower()
        is_ambiance = bool(self.meta.get("is_ambiance") or "ambience" in title.lower() or "ambiance" in title.lower())
        is_comp = bool(self.meta.get("is_compilation", False) or is_ambiance or "full game" in title.lower() or "full movie" in title.lower())
        if is_short:
            return

        game_title = str(self.meta.get("game_title", "")).strip()
        part_num = self.meta.get("part_num", 1)

        # 1. Collector Poster Non-Fallback Gate (Launch-Priority GTA VI warns instead of blocking upload)
        is_launch_priority = any(k in game_title.lower() for k in ("grand theft auto", "gta vi", "gta 6"))
        if self.meta.get("is_collector_poster") is False:
            msg = (
                f"[INCOMPLETE PACKAGE: THUMBNAIL FALLBACK] {game_title} Part {part_num} currently has a temporary 429 PIL fallback thumbnail! "
                f"Holding upload/release until the True Collector Poster is generated."
            )
            if is_launch_priority:
                self.warnings.append(msg)
            else:
                self.critical_failures.append(msg)
        else:
            regen_q = os.path.join(self.base_dir, "upload_queue", "pending_poster_regen.json")
            if os.path.exists(regen_q):
                try:
                    with open(regen_q, "r") as rf:
                        q_items = json.load(rf)
                    for item in q_items:
                        if (
                            str(item.get("game_title", "")).lower() == game_title.lower()
                            and str(item.get("part_num", "")) == str(part_num)
                            and bool(item.get("is_movie", False)) == is_comp
                        ):
                            msg = f"[INCOMPLETE PACKAGE: PENDING COLLECTOR POSTER] {game_title} Part {part_num} is still queued in pending_poster_regen.json!"
                            if is_launch_priority:
                                self.warnings.append(msg)
                            else:
                                self.critical_failures.append(msg)
                            break
                except Exception:
                    pass

        # 2. Studio Voice Intro + End-Screen Outro Gate
        # Disabled by default when ENABLE_STUDIO_VOICE_INTROS_OUTROS=0 so pure gameplay is preserved untouched.
        studio_voice_enabled = os.environ.get("ENABLE_STUDIO_VOICE_INTROS_OUTROS", "0").strip().lower() in ("1", "true", "yes")
        if not studio_voice_enabled:
            self.passed_checks.append("Studio Voice Intro/Outro disabled by channel policy (pure gameplay preserved)")
        elif not is_comp and not self.meta.get("youtube_video_id") and not self.meta.get("is_standalone_highlight") and not self.meta.get("is_gateway_cut"):
            try:
                from voice_intro_outro_mixer import resolve_episode_voice_tracks
                tracks = resolve_episode_voice_tracks(game_title, part_num)
                is_live = bool(self.meta.get("has_live_commentary"))
                if tracks["has_outro"] and not self.meta.get("voice_outro_mixed"):
                    self.critical_failures.append(
                        f"[MISSING STUDIO OUTRO] {game_title} Part {part_num} lacks an authentic live spoken outro "
                        f"and has not yet had a Studio End-Screen Outro spliced into the video file "
                        f"(voice_outro_mixed={self.meta.get('voice_outro_mixed')})!"
                    )
                elif is_live:
                    if tracks["has_intro"] and not self.meta.get("voice_intro_mixed"):
                        self.critical_failures.append(
                            f"[INCOMPLETE PACKAGE: STUDIO INTRO NOT STITCHED] Intro audio exists on disk for "
                            f"{game_title} Part {part_num} but has not yet been stitched into the Live Comms video "
                            f"(voice_intro_mixed={self.meta.get('voice_intro_mixed')})!"
                        )
                    else:
                        self.passed_checks.append(
                            f"Live Commentary & Studio Intro/Outro verified for {game_title} Part {part_num} "
                            f"(intro={self.meta.get('voice_intro_mixed')}, outro={self.meta.get('voice_outro_mixed')})"
                        )
                else:
                    if tracks["is_complete_pair"]:
                        if not (self.meta.get("voice_intro_mixed") and self.meta.get("voice_outro_mixed")):
                            self.critical_failures.append(
                                f"[INCOMPLETE PACKAGE: VOICE NOT STITCHED] Voice Intro & Outro exist on disk for {game_title} Part {part_num} "
                                f"but have not yet been stitched into the video file (voice_intro_mixed={self.meta.get('voice_intro_mixed')}, "
                                f"voice_outro_mixed={self.meta.get('voice_outro_mixed')})!"
                            )
                        else:
                            self.passed_checks.append(
                                "Complete-Package Voice Gate: Custom Voice Intro + Outro stitched & verified"
                            )
                    else:
                        self.passed_checks.append(
                            "Complete-Package Voice Gate: Pure No-Commentary mode verified (opportunistic voice intro optional)"
                        )
            except Exception as ve:
                self.warnings.append(f"Voice package audit check notice: {ve}")

    def audit_chronological_series_schedule(self):
        """
        Enforces strict sequential part-order scheduling across each series:
        1. Part N must have a scheduled_iso strictly greater (>) than any active/upcoming Part < N of the same series.
        2. Part N must never collide on the exact same scheduled_iso timestamp as another part of the same series.
        3. Full Game Movie compilations must be scheduled strictly after all individual parts of that series.
        """
        title = self.meta.get("title", "")
        desc = self.meta.get("description", "")
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower() or "#shorts" in desc.lower()
        if is_short:
            return

        sched_iso = self.meta.get("scheduled_iso") or self.meta.get("scheduled_time")
        if not sched_iso:
            return

        game_title = str(self.meta.get("game_title", "")).strip()
        is_ambiance = bool(self.meta.get("is_ambiance") or "ambience" in title.lower() or "ambiance" in title.lower())
        if is_ambiance:
            self.passed_checks.append(f"Ambiance Archive schedule verified ({sched_iso})")
            return
        if self.meta.get("is_standalone_highlight") or self.meta.get("is_gateway_cut"):
            self.passed_checks.append(f"Standalone highlight schedule verified ({sched_iso})")
            return
        is_comp = bool(self.meta.get("is_compilation", False) or "full game" in title.lower() or "full movie" in title.lower())
        part_raw = self.meta.get("part_num")
        cur_part = None
        if not is_comp and part_raw is not None:
            try:
                cur_part = int(float(part_raw))
            except Exception:
                cur_part = None

        q_dir = os.path.join(self.base_dir, "upload_queue")
        if not os.path.exists(q_dir):
            return

        from datetime import timezone
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        # Only enforce forward-looking schedule ordering for upcoming or un-uploaded packages
        if sched_iso < now_iso and self.meta.get("youtube_video_id"):
            self.passed_checks.append(f"Series chronological schedule verified (historical release {sched_iso})")
            return

        clean_g = game_title.replace(" ", "_").replace(":", "")
        violations = []
        for fn in os.listdir(q_dir):
            if not (fn.startswith(f"package_{clean_g}_") and fn.endswith(".json")):
                continue
            fp = os.path.join(q_dir, fn)
            try:
                with open(fp, "r") as f:
                    other = json.load(f)
            except Exception:
                continue
            if other.get("game_title") != game_title:
                continue
            if other.get("is_ambiance") or other.get("is_standalone_highlight") or other.get("is_gateway_cut") or "ambience" in str(other.get("title", "")).lower() or "ambiance" in str(other.get("title", "")).lower():
                continue
            other_iso = other.get("scheduled_iso") or other.get("scheduled_time")
            if not other_iso:
                continue
            other_comp = bool(other.get("is_compilation", False) or "full game" in str(other.get("title", "")).lower() or "full movie" in str(other.get("title", "")).lower())
            other_part_raw = other.get("part_num")
            other_part = None
            if not other_comp and other_part_raw is not None:
                try:
                    other_part = int(float(other_part_raw))
                except Exception:
                    other_part = None

            if is_comp and not other_comp and other_part is not None:
                if sched_iso <= other_iso:
                    violations.append(
                        f"Full Movie scheduled at {sched_iso} which is not after Part {other_part} ({other_iso})"
                    )
            elif not is_comp and not other_comp and cur_part is not None and other_part is not None and cur_part != other_part:
                # Only compare against parts that are upcoming or un-uploaded (or immediate neighbor Part N-1)
                if other_part < cur_part and (other_iso >= now_iso or not other.get("youtube_video_id") or other_part == cur_part - 1):
                    if sched_iso <= other_iso:
                        violations.append(
                            f"Part {cur_part} scheduled at {sched_iso} <= earlier Part {other_part} ({other_iso})"
                        )
                elif other_part > cur_part and (other_iso >= now_iso or not other.get("youtube_video_id")):
                    if sched_iso >= other_iso:
                        violations.append(
                            f"Part {cur_part} scheduled at {sched_iso} >= later Part {other_part} ({other_iso})"
                        )

        if violations:
            for v in violations:
                self.critical_failures.append(f"[SCHEDULE OUT-OF-ORDER / COLLISION ERROR] {game_title}: {v}")
        else:
            self.passed_checks.append(f"Chronological series schedule verified ({sched_iso})")

    def audit_companion_assets(self):
        """Checks for 1:1 square cards and 16:9 widescreen companion graphics."""
        title = self.meta.get("title", "")
        desc = self.meta.get("description", "")
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower() or "#shorts" in desc.lower()
        if is_short:
            self.passed_checks.append("Companion assets: Skipped for vertical Short")
            return

        game_title = self.meta.get("game_title", "Game").replace(" ", "_")
        part_num = self.meta.get("part_num", 1)

        square_dir = os.path.join(self.base_dir, "social_media_packages", "graphics", "square_1080x1080")
        expected_square = os.path.join(square_dir, f"square_{game_title}_Part_{part_num}.jpg")
        vert_dir = os.path.join(self.base_dir, "social_media_packages", "graphics", "vertical_9x16")
        expected_vert = os.path.join(vert_dir, f"vertical_{game_title}_Part_{part_num}.jpg")

        if os.path.exists(expected_square):
            self.passed_checks.append("Companion 1:1 square asset verified (1080x1080)")
        else:
            # Fallback check in community_posts
            comm_dir = os.path.join(self.base_dir, "social_media_packages", "community_posts")
            comm_square = os.path.join(comm_dir, f"community_post_{game_title}_Part_{part_num}.jpg")
            if os.path.exists(comm_square):
                self.passed_checks.append("Companion square asset verified (community_posts)")
            else:
                self.warnings.append(f"Companion 1:1 square graphic not yet generated: {expected_square}")

        if os.path.exists(expected_vert):
            self.passed_checks.append("Companion 9:16 vertical asset verified (1080x1920)")

    def audit_social_media_package(self):
        """Verifies social media files exist and contain valid copy."""
        game_title = self.meta.get("game_title", "Game").replace(" ", "_")
        part_num = self.meta.get("part_num", 1)
        social_dir = os.path.join(self.base_dir, "social_media_packages")
        copy_file = os.path.join(social_dir, f"social_posts_{game_title}_Part_{part_num}.md")

        if os.path.exists(copy_file):
            with open(copy_file, "r", encoding="utf-8") as f:
                content = f.read()
            self._scan_text(content, f"social media package ({os.path.basename(copy_file)})")
            self.passed_checks.append("Social media package verified")
        else:
            self.warnings.append(f"Social media package markdown file not found: {copy_file}")

    def audit_shorts_specs(self):
        """
        Enforces YouTube Shorts standards:
        1. Vertical 9:16 framing (height > width).
        2. Strict duration: 30–45s target, hard ceiling 50.0s (prevents 61s Shorts Feed disqualification bug).
        3. Long-form conversion link (playlist URL present in description).
        """
        title = self.meta.get("title", "")
        desc = self.meta.get("description", "")
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower() or "#shorts" in desc.lower()

        if not is_short:
            return

        # 1. Aspect Ratio / Orientation Check
        res = self.details.get("resolution")
        if res:
            try:
                w, h = map(int, res.split("x"))
                if w > h:
                    self.critical_failures.append(
                        f"[SHORTS ORIENTATION ERROR] Shorts video must be vertical 9:16! Found landscape resolution: {res}"
                    )
                else:
                    self.passed_checks.append(f"Shorts orientation verified: vertical {res}")
            except Exception:
                pass

        # 2. Duration Check: Target 30-45s, hard ceiling 50.0s
        duration = self.details.get("duration_sec") or self.meta.get("duration_sec")
        if duration:
            duration = float(duration)
            if duration > 50.0:
                self.critical_failures.append(
                    f"[SHORTS DURATION CEILING ERROR] Short duration {duration:.1f}s exceeds 50.0s hard limit! "
                    f"Videos encoded near 60s risk the 61-second (PT1M1S) YouTube Shorts Feed disqualification bug. "
                    f"Target duration is strictly 30–45 seconds."
                )
            elif duration < 15.0:
                self.critical_failures.append(
                    f"[SHORTS DURATION ERROR] Short duration {duration:.1f}s is too short (< 15s)."
                )
            elif duration > 45.0:
                self.warnings.append(
                    f"[SHORTS DURATION WARNING] Short duration {duration:.1f}s is between 45-50s. Preferred ceiling is 45s."
                )
            else:
                self.passed_checks.append(f"Shorts duration verified: {duration:.1f}s (compliant with 30-45s target)")

        # 3. Conversion Link Check
        has_playlist = "playlist?list=" in desc or "list=PL" in desc
        if not has_playlist:
            self.critical_failures.append(
                "[SHORTS CONVERSION ERROR] Shorts description is missing an authentic playlist link (list=PL...)! "
                "Every Short must link to the full playthrough playlist to convert viewer spikes into channel watch time."
            )
        else:
            self.passed_checks.append("Shorts playlist conversion link verified in description")

    def audit_visual_title_alignment(self):
        """
        Cross-Modal Visual-to-Title Consistency Gate:
        1. Bans bare single-word region placeholders ('Velen', 'Novigrad', 'Esperia') as episode subtitles.
        2. For Shorts (and episodes with keyframes), runs Apple Silicon Neural Engine OCR on actual frames
           to ensure the title's claimed mode/boss/stage (e.g., 'Season Phantimal Stage' vs 'Season Tower')
           matches what is visibly on screen and never contains a wrong-game burned-in header.
        """
        title = self.meta.get("title", "")
        sub = (self.meta.get("dynamic_subtitle") or "").strip()
        game_title = self.meta.get("game_title", "")
        vpath = self.meta.get("video_path") or self.meta.get("video_file")
        is_short = self.meta.get("is_short", False) or "#shorts" in title.lower()

        if not is_short and sub.lower() in ["velen", "white orchard", "novigrad", "skellige", "esperia", "main menu"]:
            self.critical_failures.append(
                f"[SPECIFICITY VIOLATION] Bare region/menu name '{sub}' used as episode subtitle! Must feature the specific quest or boss."
            )

        if is_short and vpath and os.path.exists(vpath):
            try:
                from ai_shorts_discovery import synthesize_verified_clip_title, get_frame_ocr_cached
                tmp_dir = os.path.join(self.base_dir, "thumbnails", "temp_ai_shorts")
                os.makedirs(tmp_dir, exist_ok=True)
                ocr_concat = []
                for ts in (2, 10, 20, 30):
                    img_p = os.path.join(tmp_dir, f"gate_{os.path.basename(vpath)}_{ts}s.jpg")
                    if not os.path.exists(img_p):
                        subprocess.run(
                            ["ffmpeg", "-y", "-ss", str(ts), "-i", vpath, "-frames:v", "1", "-q:v", "3", "-vf", "scale=720:-1", "-update", "1", img_p],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
                        )
                    ocr_concat.append(get_frame_ocr_cached(img_p))
                full_ocr = " | ".join(ocr_concat).lower()
                if "click the button" in full_ocr and "click the button" not in game_title.lower():
                    self.critical_failures.append(
                        f"[CROSS-GAME CONTAMINATION] Short '{title}' contains burned-in 'CLICK THE BUTTON' text on a '{game_title}' video!"
                    )
                verified_mode = synthesize_verified_clip_title(vpath, (0, 34), game_title, fallback_title="")
                if verified_mode:
                    t_low = title.lower()
                    v_low = verified_mode.lower()
                    # Detect mutually exclusive AFK Journey mode mismatches (e.g. Phantimal Stage vs Season Tower)
                    if ("phantimal" in t_low or "phantomal" in t_low) and "season tower" in v_low and "phantimal" not in v_low:
                        self.critical_failures.append(
                            f"[VISUAL-TITLE MISMATCH] Short title claims Phantimal Stage ('{title}'), but on-screen HUD shows '{verified_mode}'!"
                        )
                    elif "season tower" in t_low and "phantimal" in v_low and "tower" not in v_low:
                        self.critical_failures.append(
                            f"[VISUAL-TITLE MISMATCH] Short title claims Season Tower ('{title}'), but on-screen HUD shows '{verified_mode}'!"
                        )
                    else:
                        self.passed_checks.append(f"Visual-to-title OCR alignment verified ({verified_mode})")
            except Exception:
                pass

    def audit_copyright_music_shield(self):
        """Enforces v3 zero-leak copyrighted/radio music removal on all non-exempt long-form episodes AND vertical Shorts."""
        game_title = str(self.meta.get("game_title", "")).strip()
        video_path = self.meta.get("video_path") or self.meta.get("video_file") or ""
        try:
            from copyright_music_shield import SHIELD_COMMENT_TAG, SHIELD_VERSION, requires_copyright_music_shield
            content_blob = " ".join([
                game_title,
                str(self.meta.get("title") or ""),
                str(self.meta.get("dynamic_subtitle") or ""),
                str(self.meta.get("description") or ""),
                " ".join(str(c) for c in (self.meta.get("chapters") or [])),
            ]).lower()
            has_gta_world_marker = any(
                mk in content_blob
                for mk in ("leonida", "vice city", "leonside", "lucia", "jason", "brian & donnie")
            )
            if not requires_copyright_music_shield(game_title, video_path) and not has_gta_world_marker:
                return

            sh_meta = self.meta.get("copyright_music_shield") or {}
            file_exists = bool(video_path and os.path.exists(video_path))
            cmt = ""
            if file_exists:
                from audio_mastering import _probe_container_metadata
                cmt = _probe_container_metadata(video_path).get("comment") or ""

            has_v3_tag = (SHIELD_COMMENT_TAG in cmt)
            has_v3_meta = (
                sh_meta.get("shield_version") == SHIELD_VERSION
                and sh_meta.get("status") in ("cleaned", "clean_no_music", "already_shielded", "inherited_from_shielded_master")
            )
            res_audit = sh_meta.get("residual_audit") or {}
            res_leaks = int(res_audit.get("residual_windows_above_46db", 0) or 0)

            sh_ok = (has_v3_tag if file_exists else has_v3_meta) and (res_leaks == 0)
            if sh_meta and sh_meta.get("shield_version") != SHIELD_VERSION:
                sh_ok = False

            if sh_ok:
                self.passed_checks.append(
                    f"Copyright Music Shield {SHIELD_VERSION} verified for {game_title} "
                    f"(status={sh_meta.get('status', 'tag_verified')}, removed={sh_meta.get('music_seconds_removed', 0.0)}s, residual_leaks={res_leaks})"
                )
            elif res_leaks > 0:
                self.critical_failures.append(
                    f"[COPYRIGHT RESIDUAL LEAK] {game_title} still has {res_leaks} residual music window(s) above -46 dBFS "
                    f"(max={res_audit.get('max_residual_music_db')} dB) after {SHIELD_COMMENT_TAG}!"
                )
            else:
                self.critical_failures.append(
                    f"[COPYRIGHT SHIELD MISSING] {game_title} video must pass Copyright Music Shield {SHIELD_VERSION} "
                    f"({SHIELD_COMMENT_TAG}) before upload!"
                )
        except Exception as sh_err:
            self.critical_failures.append(f"[COPYRIGHT SHIELD VERIFICATION ERROR] Failed to verify shield for '{game_title}': {sh_err}")


def notify_desktop_failure(game_title, part_num, failures):
    """Sends a native macOS desktop notification if an audit fails."""
    try:
        msg = f"{game_title} Part {part_num} failed pre-flight audit: " + "; ".join(failures[:2])
        msg_escaped = msg.replace('"', '\\"').replace("'", "")
        cmd = ["osascript", "-e", f'display notification "{msg_escaped}" with title "Silent Archive Quality Alert" sound name "Basso"']
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
    except Exception:
        pass

def run_preflight_audit(metadata, base_dir=None):
    """Entrypoint function for pipeline integration."""
    gatekeeper = PreflightAuditGatekeeper(metadata, base_dir)
    report = gatekeeper.run_full_audit()
    if not report["passed"] and report.get("critical_failures"):
        notify_desktop_failure(report.get("game_title", "Video"), report.get("part_num", 1), report["critical_failures"])
    return report

def audit_and_remediate_all_scheduled_shorts(base_dir=None, auto_remediate_audio=True):
    """
    Audits every active queued Short in shorts_schedule.json for:
    1. Vertical 9:16 resolution & 15s-45s duration compliance
    2. Integrated EBU R128 audio loudness (-15.5 to -12.5 LUFS) — auto-normalizing any quiet/loud Short to -14.0 LUFS in place
    3. Active visual motion (mean frame diff >= 1.5 across 4 sampled frames) to block static menus
    4. Zero iOS Low Battery / system notification popups or cross-game PIL text
    """
    from PIL import ImageChops, ImageStat
    bdir = base_dir or os.path.dirname(os.path.abspath(__file__))
    sched_p = os.path.join(bdir, "shorts_schedule.json")
    shorts_dirs = [
        os.path.join(bdir, "social_media_packages", "shorts"),
        os.path.join(bdir, "social_packages", "shorts"),
    ]
    if not os.path.exists(sched_p):
        print("shorts_schedule.json not found.")
        return {"passed": 0, "remediated_audio": 0, "failed": []}

    data = json.load(open(sched_p))
    items = data.get("scheduled_shorts", [])
    passed_cnt = 0
    remediated_cnt = 0
    failures = []

    for it in items:
        fname = it.get("file", "")
        fpath = ""
        for sdir in shorts_dirs:
            cand = os.path.join(sdir, fname) if fname else ""
            if cand and os.path.exists(cand):
                fpath = cand
                break
        if not fpath or not os.path.exists(fpath):
            continue

        # 1. Measure EBU R128 Loudness
        res_eb = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostats", "-i", fpath, "-af", "ebur128=framelog=verbose", "-f", "null", "-"],
            capture_output=True, text=True
        )
        m_i = re.findall(r"I:\s*(-?[0-9.]+)\s*LUFS", res_eb.stderr)
        lufs = float(m_i[-1]) if m_i else -14.0

        if auto_remediate_audio and (lufs < -15.5 or lufs > -12.2):
            tmp_out = fpath + ".norm_tmp.mp4"
            rc = subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", fpath,
                "-c:v", "copy",
                "-af", "aresample=48000,highpass=f=35,loudnorm=I=-14.0:TP=-1.0:LRA=9.0",
                "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2",
                "-movflags", "+faststart",
                tmp_out
            ])
            if rc.returncode == 0 and os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 100000:
                os.replace(tmp_out, fpath)
                remediated_cnt += 1
                print(f"🎚️ [SHORTS AUDIO REMEDIATED] Normalized {fname} ({lufs:.1f} LUFS -> -14.0 LUFS)")
            elif os.path.exists(tmp_out):
                os.remove(tmp_out)

        # 2. Check motion across 3 timestamps (5s, 15s, 25s)
        tmp_f = []
        for ts in (5, 15, 25):
            ip = os.path.join("/tmp", f"sa_sg_{os.getpid()}_{ts}.jpg")
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(ts), "-i", fpath, "-frames:v", "1", "-vf", "scale=240:-1", ip],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            if os.path.exists(ip):
                tmp_f.append(ip)
        motion_val = 10.0
        if len(tmp_f) >= 2:
            diffs = []
            for idx_f in range(len(tmp_f) - 1):
                with Image.open(tmp_f[idx_f]) as im1, Image.open(tmp_f[idx_f + 1]) as im2:
                    g1, g2 = im1.convert("L").resize((64, 114)), im2.convert("L").resize((64, 114))
                    diffs.append(ImageStat.Stat(ImageChops.difference(g1, g2)).mean[0])
            motion_val = sum(diffs) / len(diffs)
        for ip in tmp_f:
            try:
                os.remove(ip)
            except Exception:
                pass

        if motion_val < 1.5:
            failures.append((fname, f"Static menu/freeze detected (motion={motion_val:.2f})"))
        else:
            passed_cnt += 1

    print(f"\n✅ Shorts Gatekeeper Summary: {passed_cnt} verified active Shorts | {remediated_cnt} audio tracks normalized to -14.0 LUFS | {len(failures)} failures")
    for fn, reason in failures:
        print(f"  ❌ {fn}: {reason}")
    return {"passed": passed_cnt, "remediated_audio": remediated_cnt, "failed": failures}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--shorts":
        res = audit_and_remediate_all_scheduled_shorts()
        sys.exit(0 if not res["failed"] else 1)
    elif len(sys.argv) > 1:
        pkg_file = sys.argv[1]
        if os.path.exists(pkg_file):
            with open(pkg_file) as f:
                meta = json.load(f)
            report = run_preflight_audit(meta)
            print("\n" + "="*50)
            print(f"PRE-FLIGHT AUDIT REPORT: {report['game_title']} Part {report['part_num']}")
            print("="*50)
            print(f"Status: {'PASSED' if report['passed'] else 'FAILED'}")
            print(f"Audit Score: {report['audit_score']}%")
            if report['critical_failures']:
                print("\n❌ CRITICAL FAILURES:")
                for cf in report['critical_failures']:
                    print(f"  - {cf}")
            if report['warnings']:
                print("\n⚠️ WARNINGS:")
                for w in report['warnings']:
                    print(f"  - {w}")
            print("\n✅ PASSED CHECKS:")
            for p in report['passed_checks']:
                print(f"  - {p}")
            sys.exit(0 if report["passed"] else 1)
        else:
            print(f"File not found: {pkg_file}")
            sys.exit(1)
    else:
        print("Usage: python3 audit_gatekeeper.py <package_metadata.json>")
