#!/usr/bin/env python3
import os
import sys
import json
from datetime import timedelta

def format_srt_time(seconds):
    td = timedelta(seconds=seconds)
    total_seconds = int(td.total_seconds())
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    millis = int((seconds - int(seconds)) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def format_vtt_time(seconds):
    return format_srt_time(seconds).replace(",", ".")

def generate_subtitles(metadata, output_path):
    """
    Generates a YouTube-compliant SRT / WebVTT subtitle file with quest objective popups,
    chapter indicators, and gameplay guide captions synchronized to video timestamps.
    """
    game_title = metadata.get("game_title", "Playthrough")
    part_num = metadata.get("part_num", 1)
    duration = metadata.get("total_duration_sec") or metadata.get("duration", 1800)
    chapters = metadata.get("merged_chapters", [])
    
    events = []
    
    # Intro Subtitle Banner
    events.append({
        "start": 2.0,
        "end": 10.0,
        "text": f"🎮 {game_title} — Playthrough Part {part_num} | The Silent Game Archive (4K No Commentary)"
    })
    
    # Parse timestamps and labels if available
    parsed_chapters = []
    if isinstance(chapters, list) and len(chapters) > 0:
        for ch in chapters:
            if isinstance(ch, str) and " - " in ch:
                parts = ch.split(" - ", 1)
                ts_str = parts[0].strip()
                label = parts[1].strip()
                
                # Convert timestamp string (MM:SS or HH:MM:SS) to seconds
                ts_parts = [int(p) for p in ts_str.split(":")]
                if len(ts_parts) == 3:
                    sec = ts_parts[0] * 3600 + ts_parts[1] * 60 + ts_parts[2]
                elif len(ts_parts) == 2:
                    sec = ts_parts[0] * 60 + ts_parts[1]
                else:
                    sec = 0
                parsed_chapters.append((sec, label))
                
    if not parsed_chapters:
        # Default evenly spaced chapter subtitles
        step = max(300, int(duration // 5))
        for i in range(0, int(duration), step):
            label = f"Chapter {len(parsed_chapters)+1}: Gameplay Progression"
            parsed_chapters.append((i, label))
            
    for idx, (sec, label) in enumerate(parsed_chapters):
        start_t = float(sec) + 1.0
        # Determine end time before next chapter or 12s duration
        if idx + 1 < len(parsed_chapters):
            end_t = min(start_t + 12.0, float(parsed_chapters[idx+1][0]))
        else:
            end_t = min(start_t + 12.0, duration - 2.0)
            
        if end_t > start_t:
            events.append({
                "start": start_t,
                "end": end_t,
                "text": f"📍 [OBJECTIVE]: {label}"
            })
            
    # Outro Subtitle Banner
    if duration > 15:
        events.append({
            "start": max(0, duration - 15.0),
            "end": max(0, duration - 2.0),
            "text": f"🔔 Subscribe to The Silent Game Archive for daily high-quality 4K gameplay!"
        })
        
    # Sort events by start time
    events.sort(key=lambda x: x["start"])
    
    # Determine format (.srt or .vtt)
    ext = os.path.splitext(output_path)[1].lower()
    
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        if ext == ".vtt":
            f.write("WEBVTT\n\n")
            for idx, ev in enumerate(events, 1):
                s_str = format_vtt_time(ev["start"])
                e_str = format_vtt_time(ev["end"])
                f.write(f"{s_str} --> {e_str}\n{ev['text']}\n\n")
        else: # Default SRT
            for idx, ev in enumerate(events, 1):
                s_str = format_srt_time(ev["start"])
                e_str = format_srt_time(ev["end"])
                f.write(f"{idx}\n{s_str} --> {e_str}\n{ev['text']}\n\n")
                
    print(f"Generated subtitle file ({len(events)} captions): {output_path}")
    return output_path


def generate_hybrid_vtt(chapters: list, out_path: str, speech_segments: list = None, is_ambiance: bool = False) -> str:
    """
    Generates an atomic UTF-8 WebVTT file combining:
    1. Valid non-zero duration chapter markers (`start --> start + 5s`)
    2. Whisper spoken dialogue segments (for story cutscenes / Live Comms when provided)
    Strictly 0% forbidden terms ('walkthrough' -> 'Playthrough').
    """
    import re
    cues = []

    for i, c in enumerate(chapters or []):
        raw_line = c.get("title", "") if isinstance(c, dict) else str(c)
        if " - " in raw_line:
            ts_str, label = raw_line.split(" - ", 1)
        elif ": " in raw_line:
            m_c = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[:\-]\s*(.+)$", raw_line.strip())
            if m_c:
                ts_str, label = m_c.group(1), m_c.group(2)
            else:
                continue
        else:
            continue
        ts_str = ts_str.strip()
        label = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", label.strip())
        ts_parts = [int(p) for p in ts_str.split(":") if p.isdigit()]
        if len(ts_parts) == 2:
            sec = ts_parts[0] * 60 + ts_parts[1]
        elif len(ts_parts) == 3:
            sec = ts_parts[0] * 3600 + ts_parts[1] * 60 + ts_parts[2]
        else:
            continue
        cues.append((float(sec), float(sec + 5.0), f"[CHAPTER] {label}"))

    if speech_segments and not is_ambiance:
        for seg in speech_segments:
            if not isinstance(seg, dict):
                continue
            if float(seg.get("no_speech_prob", 0.0) or 0.0) > 0.75:
                continue
            txt = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(seg.get("text") or "")).strip()
            txt = re.sub(r"\s+", " ", txt)
            if not txt:
                continue
            st = max(0.0, float(seg.get("start", 0.0) or 0.0))
            en = max(st + 0.8, float(seg.get("end", st + 1.5) or (st + 1.5)))
            cues.append((st, en, txt))

    cues.sort(key=lambda x: (x[0], x[1]))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp_p = f"{out_path}.tmp.{os.getpid()}"
    with open(tmp_p, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for idx, (st, en, text) in enumerate(cues, 1):
            f.write(f"{idx}\n{format_vtt_time(st)} --> {format_vtt_time(en)}\n{text}\n\n")
    os.replace(tmp_p, out_path)
    return out_path


def build_multilang_localizations(title, description, game_title, part_num=1, subtitle="", is_mobile=False, has_live_commentary=False, channel_key=None):
    """
    Builds a YouTube Data API v3 `localizations` dictionary for top global gaming markets
    (Spanish, Portuguese-BR, German, French, Japanese, Korean).
    - Strictly 0% occurrences of 'walkthrough'.
    - Strictly 0 '<'/'>' angle brackets and <= 4,700 UTF-8 bytes per localized description!
    - Accurately distinguishes Live Commentary vs No Commentary and actual resolution (1440p/1080p/4K).
    """
    import re
    from youtube_uploader import sanitize_youtube_title, sanitize_youtube_description

    clean_title = sanitize_youtube_title(title)
    clean_desc = sanitize_youtube_description(description, max_bytes=4750)
    clean_sub = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", str(subtitle or "")).strip()
    clean_sub = clean_sub.replace("<", "(").replace(">", ")")
    if not clean_sub and ": " in clean_title:
        clean_sub = clean_title.split(": ", 1)[1].split(" |")[0].strip()

    t_low = clean_title.lower()
    is_live = bool(has_live_commentary or "live comms" in t_low or "live commentary" in t_low)
    is_amb_loc = ("ambien" in t_low or "ambian" in t_low or str(part_num) == "0")
    if is_mobile:
        fmt_en = "Native Mobile 120FPS"
    elif "1440p" in t_low:
        fmt_en = "1440p 60FPS"
    elif "1080p" in t_low:
        fmt_en = "1080p 60FPS"
    else:
        fmt_en = "4K 60FPS"
    sub_suffix = f": {clean_sub}" if clean_sub else ""
    amb_lead = f" - {clean_sub}" if clean_sub else ""

    # Extract chapters block from English description so global viewers retain clickable timestamps
    ch_lines = []
    for line in clean_desc.splitlines():
        if re.match(r"^\d{1,2}:\d{2}(?::\d{2})?\s*[-–]", line.strip()):
            ch_lines.append(line.strip())
    chapters_block = ("\n\n📍 Timestamps / Chapters:\n" + "\n".join(ch_lines)) if ch_lines else ""

    mode_es = "Ambiente y Visuales" if is_amb_loc else ("Gameplay en Vivo" if is_live else "Gameplay Sin Comentarios")
    mode_pt = "Ambiente e Visuais" if is_amb_loc else ("Gameplay ao Vivo" if is_live else "Gameplay Sem Comentários")
    mode_de = "Ambiente & Aussicht" if is_amb_loc else ("Live-Kommentar Gameplay" if is_live else "Gameplay Ohne Kommentar")
    mode_fr = "Ambiance & Paysages" if is_amb_loc else ("Gameplay Commenté" if is_live else "Gameplay Sans Commentaire")
    mode_ja = "環境音・風景アーカイブ" if is_amb_loc else ("実況プレイ動画" if is_live else "実況なし プレイ動画")
    mode_ko = "앰비언스·풍경 아카이브" if is_amb_loc else ("라이브 게임플레이" if is_live else "노코멘터리 게임플레이")

    try:
        from channel_router import resolve_target_channel, get_channel_branding_info
        _loc_ch = channel_key or resolve_target_channel(game_title=game_title, is_ambiance=is_amb_loc).get("channel_key", "main")
        _loc_brand = get_channel_branding_info(_loc_ch)
        loc_ch_name = _loc_brand.get("name") or "The Silent Game Archive"
        loc_sub_url = _loc_brand.get("subscribe_url") or "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
    except Exception:
        loc_ch_name = "The Silent Game Archive"
        loc_sub_url = "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"

    raw_langs = {
        "es": {
            "title": (f"{game_title}{amb_lead} | {mode_es} ({fmt_en})" if is_amb_loc else f"{game_title} - Parte {part_num}{sub_suffix} | {mode_es} ({fmt_en})"),
            "description": (
                f"{'Archivo de ambiente completo' if is_amb_loc else 'Gameplay completo'} de {game_title} ({clean_sub if is_amb_loc else f'Parte {part_num}{sub_suffix}'}) en {fmt_en} ({mode_es.lower()}).\n"
                f"Archivo preservado por {loc_ch_name}.{chapters_block}\n\n"
                f"🔔 Suscríbete: {loc_sub_url}"
            )
        },
        "pt-BR": {
            "title": (f"{game_title}{amb_lead} | {mode_pt} ({fmt_en})" if is_amb_loc else f"{game_title} - Parte {part_num}{sub_suffix} | {mode_pt} ({fmt_en})"),
            "description": (
                f"{'Arquivo de ambiente completo' if is_amb_loc else 'Gameplay completo'} de {game_title} ({clean_sub if is_amb_loc else f'Parte {part_num}{sub_suffix}'}) em {fmt_en} ({mode_pt.lower()}).\n"
                f"Arquivo preservado por {loc_ch_name}.{chapters_block}\n\n"
                f"🔔 Inscreva-se: {loc_sub_url}"
            )
        },
        "de": {
            "title": (f"{game_title}{amb_lead} | {mode_de} ({fmt_en})" if is_amb_loc else f"{game_title} - Teil {part_num}{sub_suffix} | {mode_de} ({fmt_en})"),
            "description": (
                f"Komplettes {game_title} {'Ambiente-Archiv' if is_amb_loc else 'Gameplay'} ({clean_sub if is_amb_loc else f'Teil {part_num}{sub_suffix}'}) in {fmt_en} ({mode_de}).\n"
                f"Archiviert von {loc_ch_name}.{chapters_block}\n\n"
                f"🔔 Abonnieren: {loc_sub_url}"
            )
        },
        "fr": {
            "title": (f"{game_title}{amb_lead} | {mode_fr} ({fmt_en})" if is_amb_loc else f"{game_title} - Partie {part_num}{sub_suffix} | {mode_fr} ({fmt_en})"),
            "description": (
                f"{'Archive d ambiance complète' if is_amb_loc else 'Gameplay complet'} de {game_title} ({clean_sub if is_amb_loc else f'Partie {part_num}{sub_suffix}'}) en {fmt_en} ({mode_fr.lower()}).\n"
                f"Archive préservée par {loc_ch_name}.{chapters_block}\n\n"
                f"🔔 Abonnez-vous : {loc_sub_url}"
            )
        },
        "ja": {
            "title": (f"{game_title}{amb_lead} | {mode_ja} ({fmt_en})" if is_amb_loc else f"{game_title} - Part {part_num}{sub_suffix} | {mode_ja} ({fmt_en})"),
            "description": (
                f"{game_title} ({clean_sub if is_amb_loc else f'Part {part_num}{sub_suffix}'}) の{fmt_en}・{mode_ja}です。{chapters_block}\n\n"
                f"🔔 チャンネル登録: {loc_sub_url}"
            )
        },
        "ko": {
            "title": (f"{game_title}{amb_lead} | {mode_ko} ({fmt_en})" if is_amb_loc else f"{game_title} - Part {part_num}{sub_suffix} | {mode_ko} ({fmt_en})"),
            "description": (
                f"{game_title} ({clean_sub if is_amb_loc else f'Part {part_num}{sub_suffix}'}) {fmt_en} {mode_ko}입니다.{chapters_block}\n\n"
                f"🔔 구독하기: {loc_sub_url}"
            )
        }
    }

    langs = {}
    for lc, entry in raw_langs.items():
        langs[lc] = {
            "title": sanitize_youtube_title(entry["title"], max_chars=100),
            "description": sanitize_youtube_description(entry["description"], max_bytes=4650),
        }
    return langs


if __name__ == "__main__":
    test_meta = {
        "game_title": "AFK Journey",
        "part_num": 4,
        "duration": 1540,
        "merged_chapters": [
            "00:00 - Main Quest: Esperia Chapter 4 - Ashen Crater Expedition",
            "04:20 - Side Quest: Rune Artifact Unlocking & Volcanic Cavern",
            "10:15 - Boss Fight: Guild Boss Arena Skirmishes",
            "18:40 - Supreme Hero Ascension & Artifact Engraving"
        ]
    }
    base = os.path.dirname(os.path.abspath(__file__))
    generate_subtitles(test_meta, os.path.join(base, "upload_queue", "subtitles_AFK_Part_4.vtt"))

