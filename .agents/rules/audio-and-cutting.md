---
description: Rules for No-Commentary policy, intelligent_cutter story protection, PySceneDetect snapping, and mlx_whisper GPU transcription
---

# Audio, Cutting & Scene Boundary Rules

1. **Pure No-Commentary Default**:
   - Never apply legacy voice intros/outros or `broll_append` tails on queued or live episodes (`studio_outro_mode="disabled_by_policy"`, `voice_outro_mixed=False`).
   - Any episode in `upload_queue/` still carrying `studio_outro_mode == "broll_append"` before upload must have its `[Outro]` tail losslessly trimmed at the chapter timestamp before publishing.
2. **Story-Aware Intelligent Cutter Safety (`intelligent_cutter.py`)**:
   - Narrow `FILLER_MENU_KEYWORDS` to genuine non-gameplay screens (`menu`, `settings`, `pause`, `loading`, `inventory`, `save slot`, `game save`, `afk`, `idle`, `map screen`). Never cut `wardrobe`, `barber`, `shopping`, `phone check`, or stealth/investigation scenes.
   - For non-AFK story games (`not is_afk_game`), ONLY classify `CUT_FILLER` on explicit filler keywords — never cut segments purely for low visual motion (`< 30.0`), and enforce the `25%` hard cut cap fallback to the full timeline.
3. **Shot-Boundary & GPU Speech Alignment**:
   - Snap outro/hook cut points in `editorial_studio.py` using both `silencedetect` audio valleys and `PySceneDetect` visual shot cuts so scenes never terminate mid-beat.
   - Prefer `mlx_whisper` on Apple Silicon GPU cleanly with zero mid-sentence cuts around dialogue.
