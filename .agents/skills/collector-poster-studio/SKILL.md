---
name: collector-poster-studio
description: >-
  Audits and regenerates 16:9 Collector Poster thumbnails, Variant B A/B alternates, and 1:1 /
  16:9 / 9:16 companion cards while enforcing Rule A, Rule B, full-bleed corners, uniform
  upper-left #F4F1EA typography, and <2MB limits. Use when fixing failed thumbnail audits or
  upgrading artwork.
---

# Collector Poster Studio Runbook

## Rules Enforced
- **Local-First Cost Policy**: Always evaluate & render crisp local gameplay keyframes / art bank first (`evaluate_local_keyframe_quality()` + `_render_local_collector_poster()`, `$0.00`). Escalate to paid Gemini image generation (`gemini-3.1-flash-image`, 1 attempt max) ONLY when local candidates fail standards, bounded by `$0.15/episode`, `$1.00/day`, `$10.00/month`, and `5 images/day` caps (`gemini_cost_guard.py`).
- **Format**: `1920x1080` JPEG, strictly `< 2,097,152` bytes (`enforce_file_size_limit()`).
- **Layout**: Single ~26–30px `#F4F1EA` outer border, 100% painted edge-to-edge corners (0 black corner blobs, 0 inner double borders), uniform `#F4F1EA` upper-left Line-1 Game Title + Line-2 `PART X • FOCAL SUBTITLE` (`format_collector_poster_subtitle()`, 3–5 words max). Zero flat PIL boxes, zero Arial/Helvetica.
- **Cross-Game Isolation**: Never reuse another game's art assets; synthesize strictly from that game/episode's own keyframes and `thumbnails/art_bank/`.
- **Rule A & Rule B**: Zero random women in non-female games/missions; integrate authentic female characters into real episode quests using `build_baked_master_prompt()` when Gemini escalation is triggered.
- **AFK Journey Dates**: Always keep original recording date badge (`NOV 21`, `OCT 4`, `Day 8`), never upload date.

## Regenerating & Auditing a Failed Poster

1. Load episode metadata from `upload_queue/package_<slug>.json` (preserving `dynamic_subtitle`, `creation_date`, `chapters`, and usable `keyframes`).
2. Try Local-First rendering (`meta["force_regen"] = False`) via `compose_studio_thumbnail(bg_art, meta, variant="A")` first (`$0.00`); set `meta["force_regen"] = True` (max 1 paid Gemini attempt) ONLY if no local keyframe passes quality checks or an already-generated poster failed visual audit.
3. Export via `export_studio_package(img_a, master_out, game_title, part_num, metadata=meta)`, then enforce size limit and integrity audit:
   - `enforce_file_size_limit(master_out)`
   - `audit_thumbnail_integrity(master_out, expected_game=..., expected_part=..., expected_subtitle=..., expected_date=..., use_vision_llm=False)`
4. Render and verify `thumb_variant_B_<slug>.jpg` with `variant="B"` and `_skip_gemini_poster_gen=True`, then update `thumbnail_variant_b` and `square_card_path` in the queue package JSON.
5. Re-run `python3.11 test_pipeline_invariants.py` to confirm `0 FAILED`.
