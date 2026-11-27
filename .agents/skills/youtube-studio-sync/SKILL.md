---
name: youtube-studio-sync
description: >-
  Executes and troubleshoots YouTube Studio browser growth automation over Chrome DevTools
  CDP 127.0.0.1:9224 (End Screens, Shorts Related Videos, Pinned Comments, Community Polls,
  Thumbnail Test & Compare, Series Playlists). Use when syncing Studio growth backlog or
  diagnosing Studio DOM selector timeouts.
---

# YouTube Studio CDP Growth Sync Runbook

## Safety Constraint
Background watcher automation MUST always pass `launch_if_closed=False` so it never pops Chrome windows open uninvited. Only run interactive Studio syncs when `http://127.0.0.1:9224/json/version` responds.

## Steps

1. **Check Chrome CDP Readiness**:
   ```bash
   curl -s http://127.0.0.1:9224/json/version || echo "CDP_CLOSED"
   ```

2. **Run Bounded Studio Sync Batch**:
   ```bash
   export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
   python3.11 - << 'EOF'
   import json
   from youtube_studio_auditor import run_studio_growth_sync
   res = run_studio_growth_sync(
       max_endscreens=2,
       max_related=5,
       max_pins=2,
       dispatch_community=True,
       launch_if_closed=False,
   )
   print(json.dumps(res, indent=2))
   EOF
   ```

3. **Diagnosing DOM Changes (Using `browser` Subagent When Needed)**:
   - If `thumbnail_ab_tests` reports a disabled/timed-out Save button or `series_playlists` reports `series_toggle_not_found`, delegate live DOM inspection on CDP `9224` to the `browser` subagent before updating selectors in `youtube_studio_auditor.py`.
   - Always re-verify `python3.11 test_pipeline_invariants.py` after any selector update.
