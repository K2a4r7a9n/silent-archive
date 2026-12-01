# Agent Operating Contract — The Silent Game Archive

Operating guidelines for AI coding agents working on **The Silent Game Archive** (`com.silentarchive.folderwatcher` autonomous 4K60 / 120FPS YouTube production pipeline).

## Production Architecture

```mermaid
flowchart TD
    Watch["Unprocessed videos/ (video_folder_watcher.py Daemon)"] --> OCR["HUD Crop & Vision (game_vision_extractor.py / video_analyzer.py)"]
    Watch --> Shield["3-Stem Audio & Music Shield v3.1 (copyright_music_shield.py + audio_mastering.py)"]
    OCR --> Meta["Ground-Truth Chapters, Mail/Codes/Patch Notes & SEO Tags (youtube_seo_tag_engine.py)"]
    Meta --> Poster["Full-Bleed Collector Poster (thumbnail_studio.py + thumbnail_critic.py)"]
    Meta --> Shorts["Daily Dual-Slot 9:16 Shorts (ai_shorts_discovery.py + shorts_renderer.py + shorts_manager.py)"]
    Meta --> SubVTT["Hybrid Whisper + Chapter WebVTT (subtitle_generator.py)"]

    Meta --> Gate["Pre-Flight Quality Gate (audit_gatekeeper.py)"]
    Poster --> Gate
    Shield --> Gate

    Gate -->|PASS: 0 Violations| Upload["3-Token Uploader (youtube_uploader.py + quota_ledger.py)"]
    Gate -->|FAIL| Backoff["Log Discrepancy & Signature Backoff"]

    Upload --> Studio["Chrome CDP 9224 Studio Growth Sync (youtube_studio_auditor.py + endscreen_manager.py + community_engine.py + auto_comment_daemon.py)"]
    Studio --> Analytics["Weekly Closed-Loop Signals (analytics_optimizer.py + ctr_watchdog.py)"]
```

## Core Script Map
- **Daemon & Orchestration**: `video_folder_watcher.py` (`launchd`: `com.silentarchive.folderwatcher`), `pipeline_state_machine.py`, `quota_ledger.py`, `audit_gatekeeper.py`, `test_pipeline_invariants.py`.
- **Audio & Video Mastering**: `copyright_music_shield.py` (v3.1 BandIt 3-stem + streaming long-file), `audio_mastering.py` (EBU R128), `video_editor.py` (6.5–7.5s climax cold-open hooks), `editorial_studio.py` (12–16s End-Screen outro), `compilation_builder.py` (10–15m Peak Supercuts & 5-hr Ambience Mode).
- **Thumbnails & Vision**: `thumbnail_studio.py` (Collector Poster A/B + companion 1:1 / 16:9 / 9:16 cards), `thumbnail_critic.py` (`audit_thumbnail_integrity` + `< 2.0 MB`), `game_vision_extractor.py`.
- **Shorts, SEO & Studio Growth**: `ai_shorts_discovery.py`, `shorts_renderer.py`, `shorts_manager.py`, `shorts_cadence_sentinel.py`, `youtube_seo_tag_engine.py`, `subtitle_generator.py`, `youtube_studio_auditor.py`, `endscreen_manager.py`, `community_engine.py`, `ctr_watchdog.py`, `auto_comment_daemon.py`, `analytics_optimizer.py`, `social_media_generator.py`.
- **Agent Customizations & Tools**: `.agents/skills/*/SKILL.md`, `.agents/hooks.json`, `.agents/subagents.md`, `mcp_server_silent_archive.py` (`silent-archive` MCP server).

## Mandatory Verification & Standards Checklist
1. **Forbidden Terms**: Strictly `0%` occurrences of `walkthrough`, `walk-through`, `walkthru`.
2. **Title & Chapter Ground Truth**: Ban generic placeholders; require authentic quests/bosses plus explicit chapters & description mentions for Mail / Alliance / League / Guild updates, code redemptions, and game patch notes.
3. **AFK Journey Dates**: Always retain original local recording date (`(Day X)`, `OCT 4`, `NOV 21`); classify `ScreenRecording_...` strictly as AFK Journey.
4. **Collector Poster Standard**: Local-first (`$0.00`) 1920x1080 JPEG (`< 2.0 MB`) with `#F4F1EA` border, full-bleed corners (`0` black corner blobs), uniform `#F4F1EA` upper-left text, 3–5 word Line-2 cap, Variant A/B testing, and single-attempt Gemini escalation only when local quality falls below standard.
5. **2/Day Shorts & Long-Form Pacing**: Strictly `30–40s` (`45s` hard cap), vertical 1080x1920, **2/day Shorts slots** (`17:00`, `23:30 UTC`) with automatic priority preemption (`rebalance_shorts_schedule()` places Tier-1 GTA VI & Tier-2 winner series ahead of Tier-3 backlog), **max 2 long-form/day** (`1` per series/day, curated gap-filler Supercuts only) within `7/day` safety cap across 3 OAuth tokens (`QuotaLedger`), playlist URL + pinned comment, zero long-form timestamps on Shorts.
6. **7-Day Storage Retention**: Never delete processed footage `< 7` days post-release.
7. **Fail-Closed Resilience & Budget Caps**:
   - Unrecognized games quarantine to `quarantine/needs_game_id/` (`is_allowlisted_game`); never auto-onboard unknown titles blindly.
   - Copyright Music Shield v3 is **Default-ON** across all games unless explicitly in `VERIFIED_DMCA_FREE_EXEMPT_SERIES`, enforced fail-closed in `audit_gatekeeper.py`.
   - Video processing stages atomically in `staging/` before committing to `processed/` & `upload_queue/`; consecutive failures quarantine to `quarantine/failed_processing/`.
   - Gemini is Local-First with `$0.15/episode`, `$1.00/day`, `$10.00/month`, `5 images/day` caps (`gemini_cost_guard.py`). Optional `--arm-canary 1` on `youtube_uploader.py` uploads the next video strictly as a private draft (`no publishAt`).
8. **Mandatory Post-Edit Gate**: After any code edit, run:
   ```bash
   export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
   uvx ruff check --select F821,E9 --exclude scripts/archive .
   python3.11 scripts/check_module_contracts.py
   python3.11 test_pipeline_invariants.py
   ```
   and reload `launchctl kickstart -k gui/$(id -u)/com.silentarchive.folderwatcher` whenever watcher/pipeline modules change.

Authoritative specification: [CHANNEL_PIPELINE_STANDARDS.md](CHANNEL_PIPELINE_STANDARDS.md).
