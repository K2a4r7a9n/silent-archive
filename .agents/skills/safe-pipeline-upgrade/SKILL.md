---
name: safe-pipeline-upgrade
description: >-
  Mandatory pre-deploy and post-edit verification workflow when modifying Python modules in
  The Silent Game Archive pipeline. Enforces syntax compilation, AST undefined-symbol checks,
  invariant locking in test_pipeline_invariants.py, and clean launchd daemon reload. Use
  whenever editing watcher, audio, thumbnail, Shorts, or Studio automation code.
---

# Safe Pipeline Upgrade Runbook

Every production change must preserve existing baked-in behaviors and leave the live `launchd` daemon running the updated code cleanly.

## Steps

1. **Preserve Baked-In Standards**:
   - Never use `walkthrough`, `walk-through`, or `walkthru`.
   - Never add `"drawbox"`, `"arial"`, or `"helvetica"` anywhere in `shorts_renderer.py` (including comments/docstrings).
   - Keep `ffmpeg` filtergraphs free of `drawtext` and `ass/subtitles` (not compiled into local `ffmpeg`; render transparent RGBA PNG overlays instead).

2. **Compile, Undefined-Symbol Lint & Cross-Module Contract Check**:
   ```bash
   export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
   python3.11 -m py_compile <modified_files>
   uvx ruff check --select F821,E9 --exclude scripts/archive .
   python3.11 scripts/check_module_contracts.py
   ```
   - Ensures zero undefined symbols, zero syntax regressions, and zero broken `from <module> import ...` or missing local class method calls (such as `QuotaLedger`) across all root modules (`0 violations`).

3. **Lock Regression Checks & Run Suite**:
   - Add an assertion or unit test in `test_pipeline_invariants.py` for any new invariant or fixed bug.
   - Run the full suite and confirm `0 FAILED`:
     ```bash
     export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
     python3.11 test_pipeline_invariants.py
     ```

3.5. **Elephant-Goldfish Cold Review (Multi-File / Pipeline Changes)**:
   - After editing multi-module pipeline logic (context-rich "Elephant"), invoke a zero-context `goldfish-reviewer` subagent (`.agents/subagents.md`) on the `git diff` against `CHANNEL_PIPELINE_STANDARDS.md` and `DESIGN.md` before reloading `launchd` so blind spots are caught cleanly.

4. **Reload `launchd` Watcher Daemon & Verify Startup**:
   - Optional: arm private-draft Canary mode before live queue resumption if verifying a high-risk upload/audio change (`python3.11 youtube_uploader.py --arm-canary 1`, clear afterward with `--clear-canary`).
   - If the daemon is stuck on a fixed staged package, clear stale `_last_gatekeeper_fail_epoch` / `_last_gatekeeper_fail_sig` fields only if safe, then restart:
     ```bash
     launchctl kickstart -k "gui/$(id -u)/com.silentarchive.folderwatcher"
     sleep 5
     launchctl list | grep silentarchive
     cat logs/watcher_heartbeat.json
     tail -n 20 logs/folder_watcher.log logs/folder_watcher_stderr.log
     ```
