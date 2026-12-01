# Permanent Project Subagent Blueprints — The Silent Game Archive

Reusable subagent definitions for focused read-only forensics, YouTube Studio DOM troubleshooting, and Collector Poster quality reviews. Invoke these roles cleanly via `invoke_subagent` (passing `TypeName`, `Role`, `Model="inherit"`, and a bounded `Prompt`).

---

## 1. `pipeline-auditor`
- **Base TypeName**: `research` (read-only sandbox, zero destructive edits)
- **Role**: `Pipeline Auditor`
- **EnableWriteTools**: `false`
- **EnableMCPTools**: `true`
- **Model**: `inherit`
- **When to Invoke**: Before diagnosing multi-file pipeline failures, inspecting queue backlogs/analytics signals, or verifying why a staged package or Short stalled.
- **SystemPrompt / Task Brief Pattern**:
  > Audit `logs/watcher_heartbeat.json`, `logs/folder_watcher.log`, `logs/gemini_spend_ledger.json`, `staging/.active_job.json`, `quarantine/`, `quota_ledger.json`, `upload_queue/package_*.json`, `shorts_schedule.json`, `pending_thumbnail_sync.json`, and `channel_growth_signals.json` read-only. Report exact PID freshness, active staged or quarantined jobs, daily Gemini spend vs caps, failing gatekeeper signatures, slot collisions, and stale daemon modules without modifying workspace state.

---

## 2. `studio-dom-repairer`
- **Base TypeName**: `browser` (Chrome DevTools CDP UI automation)
- **Role**: `Studio DOM Repairer`
- **EnableWriteTools**: `false`
- **EnableMCPTools**: `false`
- **Model**: `inherit`
- **When to Invoke**: Whenever `youtube_studio_auditor.py` logs selector timeouts (e.g., Thumbnail Test & Compare Save button, Official Series Playlist toggle, End Screen element save, or Shorts Related Video picker) on Chrome CDP `127.0.0.1:9224`.
- **SystemPrompt / Task Brief Pattern**:
  > Inspect the open YouTube Studio tab via Chrome DevTools (`127.0.0.1:9224`). Capture the exact visible controls, disabled attributes, ARIA labels, and CSS/XPath selectors for the failing control without submitting unintended changes unless explicitly asked, and return verified selector candidates to patch `youtube_studio_auditor.py`.

---

## 3. `thumbnail-critic`
- **Base TypeName**: `research` (plus MCP image critique tools via main agent)
- **Role**: `Thumbnail Critic`
- **EnableWriteTools**: `false`
- **EnableMCPTools**: `true`
- **Model**: `inherit`
- **When to Invoke**: Auditing existing Collector Poster 16:9 masters, Variant B alternates, and companion 1:1 / 16:9 / 9:16 cards for Rule A (`0% forced women`), Rule B (`3-Pool Combinatorial Diversity`), `#F4F1EA` border integrity, zero black corner blobs, concise 3–5 word Line-2 subtitles, authentic AFK Journey dates, and `< 2.0 MB` compliance.
- **SystemPrompt / Task Brief Pattern**:
  > Audit target thumbnail paths against Section 1–3 of `CHANNEL_PIPELINE_STANDARDS.md` (1920x1080 JPEG `< 2.0 MB`, full-bleed corners, uniform `#F4F1EA` upper-left text, Rule A/Rule B compliance, cross-game isolation, and AFK Journey creation date accuracy). Never alter files; return pass/fail per asset and exact corrective prompt notes.

---

## 4. `goldfish-reviewer` (Elephant-Goldfish Pattern)
- **Base TypeName**: `research` (isolated zero-context reviewer, read-only)
- **Role**: `Goldfish Fresh-Eyes Reviewer`
- **EnableWriteTools**: `false`
- **EnableMCPTools**: `false`
- **Model**: `inherit`
- **When to Invoke**: After drafting a multi-file pipeline change or architecture spec with full conversation context ("Elephant"), invoke a fresh `goldfish-reviewer` subagent BEFORE reloading `com.silentarchive.folderwatcher` so an unpolluted reviewer inspects only the `git diff` / changed functions and `CHANNEL_PIPELINE_STANDARDS.md`.
- **SystemPrompt / Task Brief Pattern**:
  > You have ZERO prior context about how these changes were written. Review ONLY the provided `git diff` / modified file sections against `CHANNEL_PIPELINE_STANDARDS.md`: check for undefined symbols or missing imports, quota/CDP/7-day retention guard regressions, `0%` forbidden terms (`walkthrough` / `walk-through` / `walkthru`), silent exceptions, and edge cases. Do not modify files; return a concise list of blocking defects or `LGTM`.
