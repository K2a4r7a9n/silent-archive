---
name: pipeline-health-audit
description: >-
  Runs a non-destructive end-to-end health diagnostic for The Silent Game Archive daemon,
  3-token YouTube quota pool, upload queue, Shorts dual-slot schedule, missing thumbnails,
  and invariant tests. Use when asked to check if the pipeline, watcher, Shorts, or uploads
  are working properly or if anything broke.
---

# Pipeline Health Audit Runbook

Follow this order so stale daemon code or hidden failures are surfaced in one pass without modifying production files prematurely.

## Steps

1. **Daemon Freshness & `launchd` Check**:
   - Check running PID and start time vs. latest mtimes of `video_folder_watcher.py`, `copyright_music_shield.py`, `thumbnail_studio.py`, `shorts_renderer.py`, and `youtube_studio_auditor.py`.
   - Inspect `logs/watcher_heartbeat.json`, `logs/folder_watcher.log` (last 50 lines), and `logs/folder_watcher_stderr.log`.
   ```bash
   export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
   launchctl list | grep silentarchive
   cat logs/watcher_heartbeat.json
   ```

2. **MCP Diagnostic Tools (Preferred When Available)**:
   - Call `get_daemon_health`, `get_quota_status`, `check_shorts_cadence`, and `run_invariant_suite` via `silent-archive` MCP if active.

3. **Queue, Quota & Missing Thumbnail Check**:
   - Inspect all 3 GCP OAuth projects & token spillover pools via `python3.11 scripts/auth_channel.py --status` and `quota_ledger.json` (`token.json` P1, `token_secondary.json`/`token_ambience_secondary.json` P2, `token_3.json`/`token_mobile_3.json` P3).
   - Check `pending_thumbnail_sync.json` (should be empty `0`), `.yt_upload_cooldown.json`, `.yt_longupload_cooldown_*.json`, and staged packages in `upload_queue/` (`status`, `_last_gatekeeper_fail_epoch`).
   - Verify today's Shorts uploads in `shorts_schedule.json` (`17:00 UTC` & `23:30 UTC` per channel) and `.shorts_upload_daily_cap.json`.

4. **Outside-Perspective Viewer & Strategist Check**:
   - Inspect `channel_growth_signals.json` (`outside_perspective_watchlist`) and `weekly_channel_brief.md` Section 6 (`avg_30s_retention_pct`, `yt_search_avd_sec`, `subs_per_1k_views`, `shorts_by_category`, `thumbnail_ab_tests_active`, `manual_unlocks`, and `packaging_flags`).
   - Flag any upcoming filler/broken/demonetization-risk titles or unreleased gap days before upload.

5. **Invariant Regression Suite**:
   ```bash
   export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
   python3.11 test_pipeline_invariants.py
   ```
   - Must exit `0` with `0 FAILED`. Never declare the pipeline healthy if any invariant or thumbnail integrity check fails.
