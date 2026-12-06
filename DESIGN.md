# Silent Archive — Visual Design & Brand Specification (`DESIGN.md`)

Authoritative visual design book across **The Silent Game Archive** (`main`), **The Silent Mobile Archive** (`mobile`), and **The Silent Ambience Archive** (`ambience`). All thumbnail, companion card, channel art, and vertical Shorts rendering workflows MUST follow these exact tokens, aspect ratios, typography rules, and safety policies.

---

## 1. Core Brand Palette & Surface Tokens

| Token Name | Hex Value | Usage |
| :--- | :--- | :--- |
| `--poster-ivory` | `#F4F1EA` | Master Collector Poster 26px outer frame + uniform upper-left Line-1 & Line-2 Cinzel typography |
| `--noir-charcoal` | `#12151C` | Deep ink/charcoal watercolor atmospheric wash (blended upper-left sky/backdrop for text contrast) |
| `--midnight-abyss` | `#0A0E17` | Ambience night/rain vignette tone & high-contrast dark UI wash |
| `--leonida-amber` | `#E8A85C` | Warm coastal sunset, fire, muzzle flash, and ember accent wash |
| `--lagoon-teal` | `#37B7C3` | Leonida coastal water, tactical optic glow, and cool shadow counterbalance |
| `--vice-magenta` | `#E04F7B` | Tropical nightlife neon wash & bold accent highlight |

---

## 2. Three-Channel Visual Systems

### A. The Silent Game Archive (`main`, `@thesilentgamearchive`)
- **Canvas**: `1920x1080` 16:9 JPEG (`< 2.0 MB`), crisp sRGB color profile.
- **Variant A — Collector Poster**:
  - Single ~26px `--poster-ivory` (`#F4F1EA`) outer border with `0` inner black hairline outlines and `100%` painted edge-to-edge interior corners (`0` whiteout corners, `0` empty black blobs).
  - Style: Illustrated Yoji Shinkawa / Drew Struzan sumi-ink charcoal wash + selective watercolor palette.
  - Upper-left typography (occupying <= 8–10% of canvas) directly over natural dark atmospheric wash (no flat rectangular boxes, zero Arial/Helvetica):
    - Line 1: Game title in bold Cinzel `#F4F1EA`.
    - Line 2: `PART X • <3-5 WORD SUBTITLE>` (or `COMPLETE GAME MOVIE • <SUBTITLE>`) in tracked `#F4F1EA` small caps.
  - Bottom-right corner remains clear of text (YouTube duration timer safe zone).
- **Variant B — High-Contrast Gaming Showdown (`A/B Test`)**:
  - Borderless full-bleed `1920x1080` crisp gameplay/cinematic frame with maximum subject legibility and bold 2–4 word upper-left punchline (`compose_gaming_showdown_variant_b()`).
  - Visually distinct from Variant A (`mad`/`corr` diversity check enforced).

### B. The Silent Mobile Archive (`mobile`, `@thesilentmobilearchive`)
- **Identity**: Native Mobile `120FPS` showcase (vertical-friendly framing, crisp UI clarity without blurry upscale).
- **Date Integrity**: Always preserve authentic local recording dates (`(NOV 2)`, `(Day 8)`) on Line 2 (`PART X (NOV 2) • <SUBTITLE>`) and in Shorts/episode metadata.
- **Content Rules**: Strictly enforce Rule A (`0%` forced women on `PlinkIdle`, `Clicky Islands`, `Shred Dead`) and setting-aware Rule B (authentic character & scene diversity on `AFK Journey`).

### C. The Silent Ambience Archive (`ambience`, `@thesilentambiencearchive`)
- **Identity**: `1440p 60FPS` / `4K 60FPS` speech-free, speech/radio-shielded continuous world soundscapes (`<= 1 hr` episodes + `24s` tranquil vertical Shorts).
- **Visual Direction**: Full-bleed 16:9 landscape scenery with calm twilight/night lighting (`#0A0E17`, `#37B7C3`, `#E8A85C`), zero combat spoilers, zero fake badges, and unobtrusive `AMBIENCE ARCHIVE • <LOCATION>` Line-2 typography.

---

## 3. Companion Assets & Vertical Shorts (`9:16`)

| Asset | Dimensions | Requirements |
| :--- | :--- | :--- |
| YouTube Thumbnail (A & B) | `1920x1080` | `< 2.0 MB` JPEG, full-bleed `16:9` (never `3440x1440` pillarboxes), bottom-right safe zone |
| Community Poll Square Card | `1080x1080` | Center-balanced crop/plate from master poster, `#F4F1EA` branding continuity |
| Vertical Cover Card | `1080x1920` | High-CTR vertical focal crop (`0` squeezed wide text) |
| Vertical Short Video (`9:16`) | `1080x1920` | Full-bleed `60FPS`, `18–30s` target (`45s` hard ceiling), EBU R128 linear audio, Copyright Music Shield v3 tagged, transparent PNG hooks (no `drawbox`, no `arial`/`helvetica`, no `drawtext`) |

---

## 4. Nano Banana Image Prompting Standard (`gemini-3.1-flash-image`)

Whenever Local-First keyframe poster synthesis falls below standard (`$0.00` policy first; max `1` Gemini escalation attempt by default, capped at `$0.15/episode`, `$1.00/day`, `$10.00/month`, `5 images/day`), `thumbnail_studio.py` MUST structure generation prompts using Google's **Nano Banana** narrative formula:
1. **`STYLE & FRAME`**: Establish the medium, painterly aesthetic, `16:9` ratio, and crisp `26px` `#F4F1EA` outer collector border up front in clear prose.
2. **`SUBJECT & SCENE`**: Concrete episode characters, authentic vehicles/weapons/locations, and Rule A / Rule B constraints described with narrative clarity instead of disconnected keyword tag-soups.
3. **`COMPOSITION & LIGHTING`**: Specific camera angle, silhouette flow, positive spatial framing, and full-bleed edge-to-edge painted corners (`no unpainted paper margins` expressed positively as continuous atmospheric wash across every corner).
4. **`TYPOGRAPHY & SAFE ZONE`**: Exact verbatim Line-1 and Line-2 strings, upper-left placement over natural dark wash, uniform `#F4F1EA` ink, and clear bottom-right timestamp zone.
5. **Edit, Don't Re-roll (`attempt > 1`)**: When retrying after a self-audit critique, pass the previous candidate image alongside a surgical edit instruction targeting only the flagged defect instead of discarding a strong base composition.

---

## 5. Immutable Lexical & Editorial Guardrails
- Strictly **`0%` forbidden terms** (`walkthrough`, `walk-through`, `walkthru`) across all artwork, prompts, titles, descriptions, tags, subtitles, and social packages. Use `Playthrough`, `Gameplay`, `No Commentary`, `Live Comms`, or `Ambience`.
- Never stamp misleading resolution claims (`4K` badge on `1440p` footage) onto posters, titles, or tags.

---

## 6. Optional Veo 3.1 Non-Gameplay Channel Trailer & Stinger Spec

> **Strict Authenticity Rule:** NEVER use Veo 3.1 to generate gameplay footage. Veo 3.1 is reserved **strictly** for 8–15s non-gameplay channel trailers, animated logo stingers, or end-card backdrops using Google's `[Cinematography] + [Subject] + [Action] + [Context] + [Style & Ambiance]` structure:

- **Main (`The Silent Game Archive`) Trailer Prompt**:
  - `[Cinematography] Slow anamorphic dolly push-in on a museum-grade obsidian gallery table. [Subject] An embossed warm ivory (#F4F1EA) collector archive crest catches subtle rim light beside brass reels. [Action] Fine sumi-ink smoke curls gently upward into the dark backdrop without obscuring the crest. [Context] Minimalist archival studio lit only by soft amber and lagoon-teal accents. [Style & Ambiance] Shot on 35mm cinema lens, calm atmospheric hum, zero voiceover, crisp #F4F1EA monochrome contrast.`
- **Mobile (`The Silent Mobile Archive`) Trailer Prompt**:
  - `[Cinematography] Smooth 60fps vertical 9:16 macro tracking shot gliding over frosted dark slate. [Subject] Sleek warm-ivory glass shards align into a sharp geometric mobile emblem. [Action] Crisp prismatic cyan and gold light pulses ripple outward cleanly across the edge. [Context] Deep charcoal studio environment (#12151C). [Style & Ambiance] High-contrast modern editorial motion design, subtle percussive sub-bass hit, zero dialogue.`
- **Ambience (`The Silent Ambience Archive`) Loop Card Prompt**:
  - `[Cinematography] Locked tripod wide 16:9 shot at blue hour. [Subject] Calm twilight ocean swell gently lapping an empty wooden pier in Leonida-inspired warm light. [Action] Slow natural mist drifts laterally across the water surface. [Context] Quiet coastal horizon in midnight indigo (#0A0E17) and soft amber (#E8A85C). [Style & Ambiance] Natural ambient waves and distant breeze, photorealistic, peaceful 16:9 composition.`
