#!/usr/bin/env python3
"""
Source-Grounded Entity & Highlight Extractor (`grounded_entity_extractor.py`)
===============================================================================
Integrates Google `langextract` alongside a $0.00 deterministic span-grounding parser
so every extracted quest, boss, unique car, unique weapon, gang hideout, funny moment,
or mail/code/patch note carries verified character offsets and chapter timestamps with
0% hallucination and 0% forbidden terms.
"""

import os
import re
from typing import Optional

try:
    import langextract as lx
    HAS_LANGEXTRACT = True
except Exception:
    lx = None
    HAS_LANGEXTRACT = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ENTITY_CLASSES = (
    "quest_or_mission",
    "boss_encounter",
    "unique_vehicle",
    "unique_weapon",
    "gang_hideout",
    "funny_moment",
    "mail_code_patch_note",
)

_FORBIDDEN_RE = re.compile(r"(?i)walk[- ]?throughs?|walkthrus?")


def _load_gemini_key() -> str:
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if key:
        return key.strip()
    env_p = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_p):
        try:
            with open(env_p, "r", encoding="utf-8") as ef:
                for ln in ef:
                    if ln.startswith("GEMINI_API_KEY=") or ln.startswith("GOOGLE_API_KEY="):
                        val = ln.strip().split("=", 1)[1].strip(' "\'')
                        if val:
                            return val
        except Exception:
            pass
    return ""

_CLASS_PATTERNS = {
    "unique_vehicle": re.compile(
        r"\b(?:karin|futo|supercar|hypercar|muscle\s+car|sports?\s+car|unique\s+(?:car|vehicle|bike|boat|plane)|"
        r"rare\s+(?:car|vehicle|ride)|helicopter|chopper|seaplane|speedboat|airboat|boat|jetski|motorcycle|dirt\s+bike|truck|semi|van|buggy|car)\b",
        re.I,
    ),
    "unique_weapon": re.compile(
        r"\b(?:unique\s+weapon|rare\s+weapon|legendary\s+weapon|shotgun|sniper|rifle|carbine|smg|pistol|revolver|"
        r"rpg|launcher|minigun|katana|machete|gunshop|ammunation|ammo\s+shop|weapon\s+shop|firearm)\b",
        re.I,
    ),
    "gang_hideout": re.compile(
        r"\b(?:gang\s+hideout|hideout|cartel|compound|turf\s+war|stronghold|bunker|drug\s+lab|stash\s+house|"
        r"syndicate|gang\s+raid|ambush\s+compound|warehouse\s+raid)\b",
        re.I,
    ),
    "funny_moment": re.compile(
        r"\b(?:funny\s+death|wasted|ragdoll|instant\s+karma|chaos|goes\s+wrong|paramedic|flipped|"
        r"npc\s+freakout|glitch|hilarious|catastrophe|accidentally)\b",
        re.I,
    ),
    "boss_encounter": re.compile(
        r"\b(?:boss|elite\s+challenge|marshtoad|king\s+croaker|titan\s+reaver|snow\s+stomper|"
        r"glyphshade|undead\s+giant|talking\s+root|doomscourge|griffin|showdown)\b",
        re.I,
    ),
    "mail_code_patch_note": re.compile(
        r"\b(?:mail|inbox|redeem\s+code|gift\s+code|promo\s+code|patch\s+notes?|update\s+notes?|"
        r"hotfix|changelog|guild\s+reward|alliance\s+mail|league\s+mail|compensation)\b",
        re.I,
    ),
}


def _clean_text(text: str) -> str:
    s = _FORBIDDEN_RE.sub("Playthrough", str(text or ""))
    return re.sub(r"\s+", " ", s).strip()


def _parse_chapter_line(ch) -> tuple[Optional[int], str]:
    if isinstance(ch, dict):
        ts = ch.get("timestamp_sec")
        lbl = _clean_text(ch.get("title") or ch.get("label") or "")
        return (int(ts) if ts is not None else None), lbl
    raw = str(ch or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?\s*[-–]\s*(.+)$", raw)
    if not m:
        return None, _clean_text(raw)
    if m.group(3) is not None:
        sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    else:
        sec = int(m.group(1)) * 60 + int(m.group(2))
    return sec, _clean_text(m.group(4))


def _verify_span(source_text: str, phrase: str, hint_start: Optional[int] = None, hint_end: Optional[int] = None) -> tuple[bool, int, int]:
    """Verifies exact substring grounding against `source_text` (case-insensitive)."""
    if not source_text or not phrase:
        return False, -1, -1
    if (
        hint_start is not None
        and hint_end is not None
        and 0 <= hint_start < hint_end <= len(source_text)
        and source_text[hint_start:hint_end].lower() == phrase.lower()
    ):
        return True, int(hint_start), int(hint_end)
    idx = source_text.lower().find(phrase.lower())
    if idx == -1:
        return False, -1, -1
    return True, idx, idx + len(phrase)


def extract_grounded_episode_entities(
    chapters=None,
    transcript_text: str = "",
    ocr_text: str = "",
    game_title: str = "",
    use_llm: bool = False,
    model_id: str = "gemini-3.5-flash-lite",
) -> dict:
    """
    Extracts strictly source-grounded episode entities across:
    `quest_or_mission`, `boss_encounter`, `unique_vehicle`, `unique_weapon`,
    `gang_hideout`, `funny_moment`, and `mail_code_patch_note`.

    Every emitted record satisfies `grounded=True` with verified `[start_offset:end_offset]`
    offsets inside the assembled source text and 0% forbidden terms.
    """
    source_parts = []
    chapter_spans = []
    cursor = 0
    for ch in (chapters or []):
        sec, lbl = _parse_chapter_line(ch)
        if not lbl:
            continue
        line = f"{sec}s: {lbl}" if sec is not None else lbl
        source_parts.append(line)
        start_c = cursor
        end_c = cursor + len(line)
        chapter_spans.append((start_c, end_c, sec, lbl))
        cursor = end_c + 1

    for extra_lbl, extra_txt in (("TRANSCRIPT", transcript_text), ("OCR", ocr_text)):
        clean_ex = _clean_text(extra_txt)
        if clean_ex:
            block = f"[{extra_lbl}] {clean_ex[:4000]}"
            source_parts.append(block)
            cursor += len(block) + 1

    source_text = "\n".join(source_parts)
    by_class = {k: [] for k in ENTITY_CLASSES}
    seen_keys = set()

    def _add_entity(cls_name: str, text_val: str, ts_sec: Optional[int], s_off: Optional[int] = None, e_off: Optional[int] = None):
        if cls_name not in by_class:
            return
        cleaned = _clean_text(text_val)
        if not cleaned or len(cleaned) < 3 or _FORBIDDEN_RE.search(cleaned):
            return
        ok_span, rs, re_off = _verify_span(source_text, cleaned, s_off, e_off)
        if not ok_span:
            return
        dedupe_k = (cls_name, cleaned.lower(), ts_sec)
        if dedupe_k in seen_keys:
            return
        seen_keys.add(dedupe_k)
        by_class[cls_name].append({
            "class": cls_name,
            "text": source_text[rs:re_off],
            "timestamp_sec": ts_sec,
            "start_offset": rs,
            "end_offset": re_off,
            "grounded": True,
        })

    # 1. Deterministic $0.00 exact-span grounding over chapters
    for s_off, e_off, sec, lbl in chapter_spans:
        matched_any = False
        for cls_name, pat in _CLASS_PATTERNS.items():
            if pat.search(lbl):
                _add_entity(cls_name, lbl, sec, s_off + (len(f"{sec}s: ") if sec is not None else 0), e_off)
                matched_any = True
        if not matched_any and any(
            q_kw in lbl.lower()
            for q_kw in ("mission", "quest", "contract", "steal", "escape", "heist", "rescue", "assault", "infiltrat", "tower", "trial", "stage")
        ):
            _add_entity("quest_or_mission", lbl, sec, s_off + (len(f"{sec}s: ") if sec is not None else 0), e_off)

    # Scan transcript / OCR lines deterministically for high-value viral categories
    for raw_ln in (_clean_text(transcript_text) + "\n" + _clean_text(ocr_text)).splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        for cls_name, pat in _CLASS_PATTERNS.items():
            m = pat.search(ln)
            if m:
                span_txt = ln[max(0, m.start() - 18):min(len(ln), m.end() + 24)].strip(" .,;:-")
                _add_entity(cls_name, span_txt, None)

    # 2. Optional guarded LangExtract LLM pass when explicitly enabled & budgeted
    llm_used = False
    if use_llm and HAS_LANGEXTRACT and source_text.strip():
        api_key = _load_gemini_key()
        if api_key:
            try:
                from gemini_cost_guard import GeminiBudgetExceeded, check_budget_available, record_usage
                ok_budget, _budget_reason = check_budget_available(task="entity_grounding", is_image=False)
                if not ok_budget:
                    raise GeminiBudgetExceeded(_budget_reason)
                examples = [
                    lx.data.ExampleData(
                        text="210s: Steal Unique Karin Futo Supercar & Clear Cartel Hideout\n840s: Funny Paramedic Crash Chaos\n1120s: Open Guild Mail & Patch Notes",
                        extractions=[
                            lx.data.Extraction(extraction_class="unique_vehicle", extraction_text="Unique Karin Futo Supercar"),
                            lx.data.Extraction(extraction_class="gang_hideout", extraction_text="Cartel Hideout"),
                            lx.data.Extraction(extraction_class="funny_moment", extraction_text="Funny Paramedic Crash Chaos"),
                            lx.data.Extraction(extraction_class="mail_code_patch_note", extraction_text="Guild Mail & Patch Notes"),
                        ],
                    )
                ]
                prompt_desc = (
                    f"Extract exact verbatim spans from this '{game_title}' episode log for classes: "
                    + ", ".join(ENTITY_CLASSES)
                    + ". Never invent words not present verbatim in the source text and never emit forbidden terms."
                )
                ann = lx.extract(
                    text_or_documents=source_text[:6000],
                    prompt_description=prompt_desc,
                    examples=examples,
                    model_id=model_id,
                    api_key=api_key,
                    use_schema_constraints=False,
                    show_progress=False,
                )
                record_usage(
                    model_id,
                    task="entity_grounding",
                    usage_metadata={
                        "prompt_token_count": max(1, len(source_text[:6000]) // 4),
                        "candidates_token_count": 150,
                        "thoughts_token_count": 0,
                    },
                )
                llm_used = True
                docs = ann if isinstance(ann, list) else [ann]
                for doc in docs:
                    for ext in getattr(doc, "extractions", None) or []:
                        ci = getattr(ext, "char_interval", None)
                        s_i = getattr(ci, "start_pos", None) if ci else None
                        e_i = getattr(ci, "end_pos", None) if ci else None
                        ts_match = None
                        if s_i is not None:
                            for cs, ce, c_sec, _ in chapter_spans:
                                if cs <= s_i <= ce:
                                    ts_match = c_sec
                                    break
                        _add_entity(
                            str(getattr(ext, "extraction_class", "")),
                            str(getattr(ext, "extraction_text", "")),
                            ts_match,
                            s_i,
                            e_i,
                        )
            except GeminiBudgetExceeded:
                pass
            except Exception:
                pass

    return {
        "game_title": game_title,
        "langextract_available": HAS_LANGEXTRACT,
        "llm_used": llm_used,
        "entities_by_class": by_class,
        "total_grounded": sum(len(v) for v in by_class.values()),
    }


def format_grounded_shorts_hints(entities: dict) -> str:
    """Formats verified grounded entities into a compact prompt block for Shorts discovery."""
    if not isinstance(entities, dict):
        return ""
    by_cls = entities.get("entities_by_class") or {}
    lines = []
    label_map = (
        ("unique_vehicle", "Vehicles / Cars"),
        ("unique_weapon", "Weapons / Gunshops"),
        ("gang_hideout", "Gang Hideouts / Raids"),
        ("funny_moment", "Funny / Chaos Moments"),
        ("boss_encounter", "Bosses / Elite Clash"),
    )
    for cls_k, disp in label_map:
        rows = by_cls.get(cls_k) or []
        if rows:
            snippets = [
                f"{r['text']} (@ {r['timestamp_sec']}s)" if r.get("timestamp_sec") is not None else r["text"]
                for r in rows[:4]
            ]
            lines.append(f"  - {disp}: " + "; ".join(snippets))
    if not lines:
        return ""
    return "VERIFIED SOURCE-GROUNDED ENTITY HINTS:\n" + "\n".join(lines) + "\n\n"
