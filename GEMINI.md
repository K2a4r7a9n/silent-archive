# The Silent Game Archive — Antigravity Workspace Directives

You are operating in **The Silent Game Archive** repository: an automated 4K 60FPS / Native Mobile 120FPS gameplay archive, 5-hour Ambience soundscape, curated Peak Discovery Supercut, and dual-slot (`2/day`) vertical Shorts production system.

All code, metadata, and agent workflows MUST adhere unconditionally to [CHANNEL_PIPELINE_STANDARDS.md](CHANNEL_PIPELINE_STANDARDS.md).

---

## 1. Zero-Tolerance Content Directives

- **Lexical Sanitation (`0%` Forbidden Terms)**: Never emit `walkthrough`, `walk-through`, or `walkthru` in titles, descriptions, tags, thumbnails, VTT subtitles, social copy, or scripts. Use `Playthrough`, `Gameplay`, `No Commentary`, `Complete Game`, `Full Movie`.
- **Title Specificity, No Truncation & Content Chapters**:
  - Ban generic placeholders (`Night City Quests`, `Stage Progression`, `Daily Objectives`, `Mission Progression`, `Gameplay & Story`, `Exploration & World`, etc.) and mid-word truncation.
  - **Grounded High-CTR / Curiosity-Gap Hooks**: Punchy curiosity/milestone framing (`WE MADE IT TO VICE CITY!`, `NEW Safehouse Upgrade!`, `CRAZY ...!`, `INSANE ...!`, `A Brand New Chapter`, `End of an Era`) is encouraged on Main gaming episodes & Shorts whenever 100% grounded in real video chapters/events (`<= 100` chars, `0%` forbidden terms; Ambience keeps calm serene titles).
  - Extract ground-truth quest/boss/landmark titles via `game_vision_extractor.py` or `game_missions_db.json`.
  - Include Mail / Alliance / League / Guild updates, code redemptions, and game patch notes in episode **chapters** and **descriptions** whenever present.
- **AFK Journey Exclusivity & Recording Date**:
  - Classify `ScreenRecording_...` strictly as `AFK Journey` (`Native Mobile 120FPS No Commentary`).
  - Always preserve authentic local recording date (`Day 8`, `OCT 4`, `NOV 21`); never substitute YouTube publish date.
- **Master Collector Poster Standard (`1920x1080`, `< 2.0 MB`, Local-First + Cross-Game Isolated)**:
  - Single ~26–30px `#F4F1EA` outer border, 100% painted edge-to-edge corners (`0` black corner blobs, `0` inner double borders), uniform `#F4F1EA` upper-left 2-line Cinzel typography with concise 3–5 word Line-2 focal subtitle (`format_collector_poster_subtitle()`). Zero flat PIL boxes, zero Arial/Helvetica.
  - **Local-First (`$0.00`) Policy**: Always evaluate & render crisp local gameplay keyframes first (`evaluate_local_keyframe_quality()` + `_render_local_collector_poster()` + `audit_thumbnail_integrity(..., use_vision_llm=False)`). Escalate to Gemini (`gemini-3.1-flash-image`, 1 attempt max) ONLY when local candidates fail quality standards.
  - **Rule A (`0% Forced Women`) & Rule B (Combinatorial Diversity)**: Never inject fabricated female characters into non-female games/missions; integrate authentic female characters into real scenes across `build_baked_master_prompt()`'s `8 × 9 × 10` pools, and export companion 1:1, 16:9, and 9:16 cards (`thumbnail_studio.py`).
- **2/Day Shorts Velocity, Long-Form Cadence & 3-Channel Isolation**:
  - Shorts: Strictly `18–30s` peak-first target (`45s` hard ceiling), 1080x1920 full-bleed, EBU R128 linear mastered, **2/day Shorts cadence per channel** (`17:00` and `23:30 UTC`) with independent schedules across **The Silent Game Archive** (`main`), **The Silent Ambience Archive** (`ambience`), and **The Silent Mobile Archive** (`mobile`), channel-specific playlist URLs, tags, localizations, pinned conversion comments, zero long-form timestamps.
  - Long-form pacing & Intelligent Cutting: **max 2 long-form/day per series** within independent `7/day` caps per channel (`channel_router.py`); story-aware `intelligent_cutter.py` preserves ALL mission chapters and dialogue/story travel while trimming silent non-mission filler and extracting standalone searchable highlights.
  - Never delete footage in `processed/` or `Unprocessed videos/` prior to **7 days post-release**.
- **Outside-Perspective Viewer & Strategist Audit**: Always judge the channels as a cold YouTube viewer and strategist first, not just an engineer: audit `avg_30s_retention_pct` (`>= 45%` target vs `25.2%` baseline), `YT_SEARCH` AVD (`>= 60s` target vs `28s` baseline), `subs_per_1k_views` (`>= 4.0` target vs `0.86` baseline), active Thumbnail A/B winners, Shorts category retention, pure No-Commentary consistency, demonetization/policy title risks, and queue filler/spacing via `weekly_channel_brief.md` and `logs/outside_perspective_history.json`.

---

## 2. Runtime, Resilience & Engineering Invariants (Avoid Known Traps)

- **Python Runtime**: Always prepend `export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"` and run `/opt/homebrew/bin/python3.11` (required by Torch, Whisper, BandIt 3-stem, and `test_pipeline_invariants.py`).
- **Fail-Closed Game ID, Default-ON Shield & Atomic Staging**:
  - Unknown/unallowlisted titles quarantine to `quarantine/needs_game_id/` (`ALLOW_AUTO_ONBOARD_NEW_GAMES=1` required for explicit onboarding); repeated-error circuit breaker quarantines poison files after 2 failures.
  - `requires_copyright_music_shield()` is Default-ON for every series not in `VERIFIED_DMCA_FREE_EXEMPT_SERIES`, verified fail-closed in `audit_gatekeeper.py`.
  - `video_folder_watcher.py` stages inside `staging/` (`recover_interrupted_staging_jobs()` on startup) before atomically committing to `processed/` and `upload_queue/`.
- **Local-First Gemini Cost Policy**: Default to `$0.00` local keyframe posters, OCR, and `thinking_budget=0`; escalate to Gemini ONLY when local quality falls below standard (capped at `$0.15/episode`, `$1.00/day`, `$10.00/month`, `5 images/day`).
- **FFmpeg Filter Constraint**: Local `ffmpeg` has **no `drawtext` and no `ass/subtitles`**. Render kinetic Shorts hooks (`1.8s`) and Live-Comms-only (`has_live_comms=True`) captions as 100% transparent RGBA PNGs (`thumbnail_studio` / `shorts_renderer.py`), composited with `overlay` + `fade=alpha=1` (`eof_action=pass:shortest=0`).
- **Strict String Ban in `shorts_renderer.py`**: Never include `"drawbox"`, `"arial"`, or `"helvetica"` anywhere in `shorts_renderer.py` (even in comments or docstrings — enforced by invariant tests and `.agents/hooks.json`).
- **Live Daemon & Contract Freshness**: `com.silentarchive.folderwatcher` runs continuously via `launchd`. Whenever watcher/pipeline `.py` files change:
  1. Run `uvx ruff check --select F821,E9 --exclude scripts/archive .` and `python3.11 scripts/check_module_contracts.py` (`0` violations).
  2. Verify `python3.11 test_pipeline_invariants.py` passes **`0 FAILED`**.
  3. Reload cleanly via `launchctl kickstart -k gui/$(id -u)/com.silentarchive.folderwatcher` and verify the new PID, `logs/watcher_heartbeat.json`, and log tail. Use `python3.11 youtube_uploader.py --arm-canary 1` when you want the next upload held as a private draft (`no publishAt`).
- **Audio & Story-RPG Protection**: Use `copyright_music_shield.py` v3.1 (BandIt M/S+L/R streaming for long files); isolate Live-Comms vs. No-Commentary (`has_live_comms`); never launch Chrome unexpectedly from background workers (`launch_if_closed=False`).

---

## 3. Customizations, MCP Tools & Orchestration

- **Skills (`.agents/skills/`)**: Load `pipeline-health-audit`, `safe-pipeline-upgrade`, `collector-poster-studio`, `youtube-studio-sync`, or `customizations-audit` when working in those domains.
- **Lifecycle Hooks (`.agents/hooks.json`)**: `SessionStart` live daemon/quota/backlog briefing, `PreToolUse` 7-day deletion + YouTube live-write + lexical/font guards, `PostToolUse` fast `.py` syntax checks, and `Stop` daemon freshness reminder.
- **Custom MCP & Subagents (`mcp_server_silent_archive.py`, `.agents/subagents.md`)**: Prefer structured `silent-archive` MCP tools (`get_daemon_health`, `run_invariant_suite`, `get_quota_status`, `run_preflight_audit`, `critique_thumbnail`, `audit_workspace_customizations`, etc.) over ad-hoc shell one-liners. Use permanent project subagent roles (`pipeline-auditor`, `studio-dom-repairer`, `thumbnail-critic`) alongside built-in `research` / `browser` / `image-generator`. Reserve `/swarm` or `run_workflow` for genuinely parallel batch work — never auto-swarm edits touching shared queues (`upload_queue/`, `shorts_schedule.json`).
