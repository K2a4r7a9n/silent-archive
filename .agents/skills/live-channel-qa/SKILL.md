---
name: live-channel-qa
description: End-to-end live YouTube QA checklist across Main, Ambience, and Mobile using silent-archive MCP tools (fetch_live_channel_thumbnails, inspect_episode_tail_and_cuts, push_live_thumbnail). Use after thumbnail upgrades, upload pushes, or whenever verifying scheduled live channel state.
---

# Live 3-Channel YouTube QA Runbook

Verify **actual live YouTube state** across all 3 channels rather than trusting local queue JSONs alone.

## 1. Visual Contact-Sheet Inspection Across All 3 Channels
Call the `silent-archive` MCP tools (or equivalent helpers):
1. `fetch_live_channel_thumbnails(channel="main", max_items=24)`
2. `fetch_live_channel_thumbnails(channel="ambience", max_items=12)`
3. `fetch_live_channel_thumbnails(channel="mobile", max_items=16)`

Inspect every returned `contact_sheet_path` directly with `read_file`:
- **Main**: All collector posters must have bold foreground characters, vibrant inked watercolor washes, dark upper-left gradient, `26px` `#F4F1EA` border, and `114px` condensed `BebasNeue` / `Cinzel Black` typography (`0%` raw screenshots or stray blur-bar Shorts).
- **Ambience**: Borderless Atmospheric Window scenery, legible location + runtime badge (`1 HOUR` / `5 HOURS` / `6 HOURS`), no duplicate artwork between 5-Hour and 6-Hour slots.
- **Mobile**: Upright `16:9` art only (`0` sideways 90°-rotated portrait captures).

## 2. Check Cut Reports & Outro Tails
For newly processed episodes in `upload_queue/`:
- Run `inspect_episode_tail_and_cuts(package_file="upload_queue/package_Grand_Theft_Auto_VI_Part_XX.json")`.
- Confirm `studio_outro_mode != "broll_append"` (strictly `"disabled_by_policy"` under pure No-Commentary) and verify `cut_seconds == 0.0` (or explicit non-gameplay menu/idle cut only) plus clean tail keyframes.

## 3. Push Fixes Live & Re-Verify
- Use `push_live_thumbnail(video_id=..., thumbnail_path=..., channel=..., allow_cdp_fallback=True)`.
- Re-run `fetch_live_channel_thumbnails` afterward and confirm the live YouTube image updated cleanly. If Ambience/Mobile returns `403 forbidden`, note **Intermediate Features (phone verification)** is required in YouTube Studio rather than attempting to bypass the gate.
