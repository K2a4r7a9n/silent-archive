---
name: youtube-search-packaging
description: Combines internal analytics_optimizer data with Semrush keyword research and SERP analysis to craft search-grounded, high-CTR titles, chapters, and tags across Main, Ambience, and Mobile. Use when optimizing video titles, standalone Highlights, or search AVD.
---

# YouTube Search & High-CTR Packaging Playbook

Bridge internal channel retention/CTR signals with live search demand while strictly obeying **0% forbidden terms**.

## 1. Check Internal Channel Signals
- Call `get_weekly_analytics_brief` via `silent-archive` MCP (`weekly_channel_brief.md` + `channel_growth_signals.json`).
- Note current `avg_30s_retention_pct`, `yt_search_avd_sec`, winning Thumbnail A/B tests, and `subs_per_1k_views`.

## 2. Research Real Viewer Queries (Semrush Plugin)
- Load the installed Semrush `keyword-research` or `serp-analysis` skills (or MCP tools `keyword_research`, `serp_analysis`) on grounded topics from `game_vision_extractor.py` / `chapters`:
  - **Main Highlights**: mission names, bosses, rare vehicles (e.g., `"GTA 6 Karin Futo"`, `"GTA 6 Locker Heist"`, `"Port Gellhorn scrap yard"`).
  - **Ambience**: serene long-session search terms (`"Vice City rain ambience"`, `"GTA 6 ocean waves sleep"`).
  - **Mobile**: exact stage/boss identifiers (`"AFK Journey Verdshroom Grove"`, `"AFK Journey Tower of Will 135"`).

## 3. Craft Compliant High-CTR Packaging
- Combine grounded curiosity/milestone hooks (`INSANE ...`, `Everything Went Wrong at ...`, `NEW ...`) with exact searched noun phrases (`<= 100` chars).
- Keep Ambience titles serene (`no clickbait`).
- Strictly verify **`0%` occurrences** of `walkthrough`, `walk-through`, `walkthru` in titles, descriptions, tags, subtitles, and social posts.
