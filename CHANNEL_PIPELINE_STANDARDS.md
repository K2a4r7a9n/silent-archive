# The Silent Game Archive — Official Channel Pipeline Standards

## 1. Master Thumbnail Standard: 100% Full-Bleed Collector Poster (Local-First + Escalation-Only AI)
Every thumbnail generated across the channel must follow the **Full-Bleed Collector Poster Standard** (`thumbnail_studio.py` + `thumbnail_critic.py`):
1. **Local-First (`$0.00`) Generation Policy**: Evaluate local gameplay keyframes / clean art bank first via `evaluate_local_keyframe_quality()` (`>= 720p`, landscape unless art bank, `edge_std >= 14.0`, balanced exposure/contrast, `aesthetic_score >= 68`, low OCR menu clutter) and render cleanly via `_render_local_collector_poster()` + `audit_thumbnail_integrity(..., use_vision_llm=False)` + `critique_thumbnail()`. Escalate to paid `gemini-3.1-flash-image` (`1` attempt max) **ONLY** when local candidates fail channel standards (enforced within `$0.15/episode`, `$1.00/day`, `$10.00/month`, `5 images/day` caps via `gemini_cost_guard.py`).
2. **Single Complete Image & 100% Full-Bleed Canvas (`0% Whiteouts` / `0` Black Corner Blobs)**: Single ~26–30px warm off-white (`#F4F1EA`) outer border framing edge-to-edge painted artwork across all four corners. Zero inner double borders, zero rectangular boxes, zero corner smudges (`audit_thumbnail_integrity()` promotes clean Variant B or runs bounded retry on failure).
3. **Uniform `#F4F1EA` Upper-Left Typography & Zero Pasted PIL Boxes**: Line 1 (Game Title) and Line 2 (`PART X • FOCAL QUEST`) sit cleanly in a natural upper-left atmospheric dark wash in uniform `#F4F1EA` Cinzel serif, zero flat rectangular boxes, no default system fonts (Arial, Helvetica), and concise 3–5 word Line-2 subtitles (`format_collector_poster_subtitle()`).
4. **Rule A (`0% Forced Women`) & Rule B (`3-Pool Combinatorial Diversity`)**: Never inject random women into non-female games/missions; integrate authentic female characters into real episode quests across the `8 × 9 × 10` combinatorial prompt pools in `build_baked_master_prompt()` when Gemini escalation is needed.
5. **Technical Specifications**:
   - Resolution: Exactly **1920 × 1080** (16:9 widescreen, JPEG Quality 95–96).
   - File Size Limit: Strictly **under 2,097,152 bytes (2.0 MB)** via `enforce_file_size_limit()`.
   - A/B Variant Testing: Render distinct `Variant B` (`thumb_variant_B_*.jpg`) for `ctr_watchdog.py` & YouTube Studio Test & Compare.
5. **Companion Assets**: Every generated thumbnail must automatically produce:
   - A companion **1:1 square card (1080 × 1080)** in `social_media_packages/graphics/square_1080x1080/` for YouTube Community posts.
   - Companion **16:9 widescreen** (`social_media_packages/graphics/widescreen_16x9/`) and **9:16 vertical** (`social_media_packages/graphics/vertical_9x16/`) cards for Twitter/X and Shorts.

---

## 2. Canonical Reference Blueprints & Series Parity
- **Series Parity (`Art Bank`)**: Maintain visual continuity inside `thumbnails/art_bank/` (`Crimson Desert`, `AFK Journey`, `The Witcher 3`, `Grand Theft Auto VI`, `Call of Duty: Modern Warfare 4`, `Marvel Rivals`, `It Takes Two`, `Hell Is Us`, `Complete Movie` compilations, and 5-hour `Ambience` editions) while honoring Section 1's Full-Bleed Collector Poster layout and cross-game isolation.

---

## 3. AFK Journey Content Creation Date Rule
- Video titles and thumbnail badges for AFK Journey must **strictly preserve the user's original content creation date**:
  - `Day 8`, `Day 9`, `9/10/26` (`SEP 10`), `9/11/26` (`SEP 11`), `9/14/26` (`SEP 14`), `9/15/26` (`SEP 15`).
- **NEVER** substitute the YouTube scheduled publication date in place of the content creation date.
- Title Format: `AFK Journey - Part {X}: {Subtitle} ({Creation Date}) | Native Mobile 120FPS No Commentary`
- Badge Format: `{CREATION DATE} • 120FPS` (e.g. `SEP 14 • 120FPS`, `SEP 15 • 120FPS`).

---

## 4. Channel-Wide Sanitation: 0% Forbidden Terms
- The word **"walkthrough"** is strictly forbidden across the entire channel.
- Allowed alternatives: `Playthrough`, `Gameplay`, `No Commentary`, `Complete Game`, `Full Movie`.
- Applies to all video titles, descriptions, tag lists, subtitles, social media posts, and thumbnail texts.

---

## 5. Storage Retention: One-Week Delete Rule
- Video files in `processed/` and `Unprocessed videos/` must be retained until 7 days after their scheduled release date.
- No active or upcoming scheduled video file may be deleted prior to 7 days post-premiere.

---

## 6. Title Specificity & Named Quest Mandate
- **Zero Generic Placeholders**: Titles must never contain generic filler subtitles such as:
  - `Night City Quests`, `London Campaign Objective`, `Stage Progression`, `Daily Objectives`, `Mission Progression`, `Full Gameplay Playthrough`, `Gameplay & Story`, `Exploration & World Encounter`, `Exploration & World`, `Campaign Encounter`, `Tactical Milestone`, `Combat & Tactical Engagement`.
- **Mandatory In-Game Landmark / Quest / Boss**: Every title subtitle must identify a ground-truth in-game event, quest title, or landmark extracted via OCR (`game_vision_extractor.py`) or keyframe inspection. If OCR yields null, fall back to known authentic quest names in `game_missions_db.json`, never generic placeholders:
  - *Good*: `Crimson Desert - Part 2: Shadow Over the River & Specter's Hideout | 4K 60FPS No Commentary`
  - *Good*: `The Witcher 3: Wild Hunt (Remastered) - Part 1: Kaer Morhen & White Orchard | 4K 60FPS No Commentary`
  - *Good*: `AFK Journey - Part 40: Doomscourge Elite Challenge (OCT 4) | Native Mobile 120FPS No Commentary`
  - *Bad*: `The Witcher 3: Wild Hunt - Part 1: The Witcher 3: Wild Hunt Explorati | 4K HDR 60FPS No Commentary`
- **Zero Truncation Rule**: Titles must never truncate words mid-syllable (e.g. `Explorati`). Subtitle trimming must respect word boundaries.
- **Cross-Game Thumbnail Isolation**: Thumbnails must NEVER fall back to another game's assets. If custom art is absent, thumbnails must synthesize exclusively from that specific game's own keyframes.
- **Mobile Hardware Exclusivity**: Files matching `ScreenRecording_...` are strictly classified as **AFK Journey**; never misidentify iOS footage as PC games.
- **True Creation Date Preservation**: AFK Journey creation dates reflect actual recorded dates without artificial time-of-day rollovers, branded as `Native Mobile 120FPS No Commentary`.
- **Mail, Codes & Patch Notes Chapter Coverage**: Whenever an episode opens or reads Mail / Alliance / League / Guild updates, redeems gift/promo codes, or reviews in-game patch notes, those events MUST be explicitly labeled in the timestamped **Chapters** and mentioned in the episode **Description**.

---

## 7. Multi-Shorts Velocity Engine & Quota Pacing (2/Day Priority Preemption Cadence)
- **Cadence & Pacing Caps**:
  - **2/Day Daily Shorts**: Release slots at **12:00 PM EST (`17:00 UTC` / `16:00 UTC` EDT)** and **6:30 PM EST (`23:30 UTC`)** backed by automatic **priority preemption** (`rebalance_shorts_schedule()` places Tier-1 GTA VI and Tier-2 closed-loop `winner_series` Shorts ahead of Tier-3 older backlog Shorts).
  - **3-Token Quota & Long-Form Caps**: `QuotaLedger` (`quota_ledger.py`) rotates across all discovered OAuth tokens (`token.json`, `token_secondary.json`, `token_3.json`); active long-form releases target **max 2/day** (`1` per series/day, curated gap-filler Supercuts only) within a hard `7/day` safety cap to preserve rolling 24h Shorts headroom.
- **Specification**:
  - Resolution: Exactly **1080 × 1920** (9:16 vertical full-bleed action framing; never letterbox blur).
  - Duration: **Strictly 30 to 40 seconds** (hard ceiling: 45 seconds). Videos must NEVER be cut close to 60 seconds; YouTube metadata encoding frequently rounds 60.05s up to 61s (`PT1M1S`), kicking the video off the mobile vertical Shorts feed.
  - Audio & Mastering: EBU R128 linear loudness normalization (`-14.2 LUFS`) and `copyright_music_shield.py` v3.1 protection across all render paths (`audio_mastering.py`).
  - Bitrate & Codec: Rendered with Apple Silicon VideoToolbox (`h264_videotoolbox` at 14 Mbps) or libx264 CRF 20.
  - Visual Hook & Captions: 1.8s transparent RGBA `#F4F1EA` kinetic opening hook (`shorts_renderer.py`) composited via `overlay` + `fade=alpha=1` (local `ffmpeg` lacks `drawtext`/`ass`); word-synced RGBA captions strictly on `has_live_comms=True` Shorts, zero flat PIL boxes, zero Arial/Helvetica.
  - Content: Climax combat sequences, elite boss abilities, tactical hero synergies, or dramatic clutch moments (`ai_shorts_discovery.py`).
  - **Multi-Clip Doubling Up**: If footage is long (> 20 mins) or during release lulls, slice 2 distinct Shorts from different acts (e.g. Combat Highlight + Card Game / Summon / Puzzle solve) to target different viewer segments.
- **Discovery Funnel & Long-Form Conversion**:
  - Every Short description MUST feature the authentic series playlist URL (`list=PL...`) and map to its parent long-form episode (`shorts_to_longform_mapping.json`) for Studio Related Video linking (`youtube_studio_auditor.py`).
  - `auto_comment_daemon.py` MUST post a dedicated conversion comment linking to the full playlist. Never output long-form chapter timestamps (e.g. 28-min marks) on vertical Shorts.
- **Branding**: Mobile titles (e.g. AFK Journey) must maintain `#Shorts` and the `120FPS` tag in the title/desc.

---

## 8. Genre & Format Prioritization
- **High-Demand Genres (Primary Pipeline Focus)**:
  - Atmospheric Horror & Puzzle Adventures (e.g. *Little Nightmares*, *Silent Hill*, *Stray*, *Alan Wake*).
  - Immersive Single-Player Open-World RPGs (e.g. *Crimson Desert*, *The Witcher 3*, *Cyberpunk 2077*, *Elden Ring*).
  - Premium High-FPS Mobile Titles (e.g. *AFK Journey* at native 120FPS).
- **Longplay & Sleep Ambience Expansion**:
  - Produce full-game movie compilations (e.g. *Complete Movie*) and 2–5 hour ambient/sleep soundscapes (e.g. *Viking Longhouse Fireplace Sleep Ambience*).
- **Multiplayer Shooters**:
  - Do not upload unedited 40-minute multiplayer matches (e.g. *Marvel Rivals*, *Fortnite*); repurpose competitive matches exclusively into 60-second action Shorts.

---

## 9. Studio-Grade Growth, Retention & Production Standards
- **Unified Studio Growth Sync (`youtube_studio_auditor.py` + `community_engine.py`)**:
  - Background watcher calls (`run_studio_growth_sync(..., launch_if_closed=False)`) must never launch Chrome unexpectedly; when CDP `127.0.0.1:9224` is open, apply pending End-Screen blueprints (`endscreen_blueprints.json`), link Shorts Related Videos (`shorts_to_longform_mapping.json`), pin the channel navigation/poll comment (`commented_videos.json`), dispatch due Community Polls (`community_schedule.json`), enable Studio Thumbnail Test & Compare, and mark Official Series Playlists.
- **Weekly Closed-Loop Analytics (`analytics_optimizer.py`)**:
  - Auto-refresh `analytics_performance_report.json`, `channel_growth_signals.json`, and `weekly_channel_brief.md` weekly (`run_weekly_analytics_if_due`), feeding `winner_series` back into `shorts_manager.py` and `peak_ny_hours` back into `video_folder_watcher.py` scheduling grids.
- **Editor Polish & Discoverability (`shorts_renderer.py`, `subtitle_generator.py`, `compilation_builder.py`, `thumbnail_studio.py`)**:
  - **Live-Comms Shorts Kinetic Captions & 2.5s End-CTA**: Render word-synced `#F4F1EA` transparent RGBA captions strictly when creator commentary is active (`has_live_comms=True`, zero flat PIL boxes, zero default sans fonts), plus a sleek 2.5s transparent RGBA end-CTA (`render_short_end_cta_png()`) driving episode/subscriber conversion.
  - **Dead Opening Menu/Loading Trim (`video_editor.py`)**: `detect_opening_menu_or_loading_trim_sec()` trims static title menus and dark loading screens so PC/Console episodes launch straight into gameplay after the cold-open hook.
  - **Hybrid Spoken-Dialogue + Chapter WebVTT**: `make_vtt()` delegates to `generate_hybrid_vtt()` with non-zero cue windows (`start --> end`), cached Whisper spoken dialogue, and `0%` forbidden terms.
  - **Peak-Aware Discovery Supercuts & Two-Tier Format**: Pair full uncut archives with curated, verified-action 10–15 minute Peak Discovery Supercuts (`build_boss_action_supercut()` + `auto_queue_peak_discovery_supercuts()`, open-day gap-filler scheduling >= 7d apart; no rigid/scenic slices) and emphasize `Live Comms` + voiced intros/outros as core YPP transformative value.
  - **Fail-Closed Resilience, Atomic Staging & Static Contract Gates**: Unrecognized/unallowlisted titles quarantine to `quarantine/needs_game_id/` (`is_allowlisted_game()`); `requires_copyright_music_shield()` is Default-ON unless in `VERIFIED_DMCA_FREE_EXEMPT_SERIES` (verified fail-closed in `audit_gatekeeper.py`); recordings stage atomically in `staging/` before committing to `processed/` and `upload_queue/`; 2 consecutive file failures trip the `quarantine/failed_processing/` circuit breaker; and `scripts/check_module_contracts.py` + `ruff` (`F821,E9`) + 3-format E2E fixtures guard every edit.
  - **Channel Homepage Shelves & Trailer (`analytics_optimizer.py`)**: `sync_homepage_channel_sections()` keeps flagship playthrough playlists (`GTA VI`, `CoD MW4`, `AFK Journey`) at the top of the Featured multi-playlist shelf and dedicated single-playlist shelves (capped at 10 sections), paired with `rotate_featured_channel_trailer()` on a 72-hour independent cadence (`video_folder_watcher.py`).
  - **Pre-Premiere Studio Copyright Audit & Premiere-Aware Pinning (`youtube_studio_auditor.py`)**: `audit_recent_scheduled_packages_copyright(..., launch_if_closed=False)` scans upcoming scheduled & recent uploads across all series before public release, while `sync_unpinned_channel_comments_studio()` skips private/future-scheduled videos.
  - **Hygiene, Viewer Inbox & Health Watchdog (`video_folder_watcher.py`, `auto_comment_daemon.py`)**: `run_periodic_health_watchdog()` + `emit_deduped_health_alert()` monitor OAuth token validity, X API credit exhaustion, free disk space, and log size bounds (with optional remote `ntfy` / Discord push via `send_remote_push_alert()`); `auto_reply_to_viewer_comments()` logs viewer comments into `logs/viewer_comments_inbox.json` with alerts; heavy media (`processed/`, `social_media_packages/`) live outside iCloud in `/Users/karan/SilentArchiveData/` via symlinks.
  - **Tier 1 & 2 Audio/Video Precision & CI Guards (`.github/workflows/ci.yml`, `audio_mastering.py`, `copyright_music_shield.py`, `video_editor.py`)**:
    - `get_video_speech_profile()` runs `silero-vad` ONNX speech pre-filtering + Apple Silicon `mlx-whisper` GPU transcription (falling back cleanly to `faster-whisper`).
    - `_find_natural_split_boundary()` incorporates `PySceneDetect` cut-transition scanning, while `build_tight_action_arc_cut()` builds separate `auto-editor` Two-Tier story/boss cuts without altering uncut archival masters.
    - Seamless Zero-Distortion Audio: `remove_music_in_window()` uses exact `sin^2+cos^2==1` OLA, DC-offset matching, 0.65s raised-cosine edge blends, and `_soft_limit_peaks_f32()`; multi-segment splices apply 40ms `qsin` audio micro-fades verified by `verify_audio_seamlessness()`.
    - GitHub Actions CI enforces `ruff` (`F821,E9`), `py_compile`, channel standards, and `gitleaks` secret scanning on every push.
  - **Browse CTR, Pillar Protection & Gateway Formats**: `format_hook_first_episode_title()` front-loads quest/heist hooks for GTA VI and flagship non-AFK episodes (while preserving AFK Journey original dates); `is_core_pillar_game()` sets `notifySubscribers=False` on one-off random games; `thumbnail_studio.py` renders borderless Variant B close-up alternates for Studio Test & Compare; `build_standalone_gateway_episode()` produces 3–12 minute standalone Boss/Mission Gateway cuts.
  - **Browse-CTR Collector Poster Typography**: `format_collector_poster_subtitle()` enforces concise 3–5 word Line-2 focal subtitles (`max_chars=36`, `max_words=5`).

---

## 10. Antigravity Customizations & Regular Audit Cadence
- **Workspace Customizations (`.agents/`)**:
  - **Skills (`.agents/skills/`)**: Progressive-disclosure runbooks (`pipeline-health-audit`, `safe-pipeline-upgrade`, `collector-poster-studio`, `youtube-studio-sync`, `customizations-audit`) keep context lean until needed.
  - **Lifecycle Hooks (`.agents/hooks.json`)**: Mechanical guards enforce the 7-day media retention check, `0%` forbidden terms (`upload_queue/`, `social_media_packages/`, `shorts_schedule.json`), zero `drawbox`/`arial`/`helvetica` in `shorts_renderer.py`, fast `.py` syntax compilation, and stale-daemon reload reminders on stop.
  - **Custom MCP (`mcp_server_silent_archive.py`)**: Exposes structured diagnostics (`get_daemon_health`, `run_invariant_suite`, `get_weekly_analytics_brief`, `audit_workspace_customizations`, plus preflight, OCR, critique, cadence, CTR, quota, and social dispatch tools) registered in `~/.gemini/config/mcp_config.json`.
- **Automated Weekly Customizations & Antigravity Spec Freshness Audit**:
  - `video_folder_watcher.py` automatically runs `run_weekly_customizations_audit_if_due(min_interval_hours=168.0)` alongside `run_weekly_analytics_if_due()`, writing `logs/customizations_audit_report.json`.
  - Verified checks: all root `.md` rule files stay `< 24,000` bytes and reference real scripts on disk; `.agents/skills/*/SKILL.md` frontmatter and links validate cleanly; `.agents/hooks.json` uses valid event keys and passes dry-run stdin→stdout JSON tests; `mcp_server_silent_archive.py` passes live `initialize` + `tools/list`; and builtin Antigravity customization docs (`/Users/karan/.gemini/antigravity/builtin/skills/agy-customizations/`) are hashed (`last_antigravity_spec_hash`) to flag platform updates for timely review.



