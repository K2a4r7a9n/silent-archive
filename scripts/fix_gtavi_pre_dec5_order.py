#!/opt/homebrew/bin/python3.11
"""Idempotent chronological reorder utility for pre-Dec-5 GTA VI 720p splits vs Dec-5 1440p parts.

Usage:
  python3.11 scripts/fix_gtavi_pre_dec5_order.py --dry-run
  python3.11 scripts/fix_gtavi_pre_dec5_order.py --apply
"""

import argparse
import glob
import json
import os
import re
import subprocess
import tempfile
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
PROC_DIR = os.path.join(BASE_DIR, "processed", "Grand_Theft_Auto_VI")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")


def _probe_height(video_path: str) -> int:
    if not video_path or not os.path.exists(video_path):
        return 0
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height", "-of", "csv=p=0", video_path],
        capture_output=True, text=True, timeout=10,
    )
    try:
        return int(r.stdout.strip().splitlines()[0])
    except Exception:
        return 0


def _restamp_poster_part_number(thumb_path: str, old_part: int, new_part: int, subtitle_text: str) -> None:
    """Repaint only the upper-left Line-2 (`PART XX • ...`) header cleanly on the existing Collector Poster."""
    import thumbnail_studio as ts

    if not thumb_path or not os.path.exists(thumb_path):
        return
    with Image.open(thumb_path) as im:
        canvas = im.convert("RGBA")

    # Mask old Line-2 bar inside the upper-left scrim region cleanly before redrawing Line 2
    patch = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(patch)
    pdraw.rounded_rectangle([64, 160, 1280, 218], radius=14, fill=(8, 10, 16, 238))
    patch = patch.filter(ImageFilter.GaussianBlur(8))
    canvas = Image.alpha_composite(canvas, patch)

    hero = ts.format_collector_poster_subtitle(subtitle_text, "Grand Theft Auto VI")
    line2 = f"PART {new_part}  •  {hero}"
    tdraw = ImageDraw.Draw(canvas)
    sub_size = 40
    sub_font = ImageFont.truetype(ts.BEBAS_FONT, sub_size)
    while tdraw.textlength(line2, font=sub_font) > 1240 and sub_size > 26:
        sub_size -= 2
        sub_font = ImageFont.truetype(ts.BEBAS_FONT, sub_size)

    tx, ty = 70, 166
    ivory = (244, 241, 234, 255)
    shadow = (6, 8, 12, 240)
    for dx, dy in [(-2, 2), (2, 2), (0, 4), (4, 4)]:
        cx = tx + dx
        for ch in line2:
            tdraw.text((cx, ty + dy), ch, font=sub_font, fill=shadow)
            cx += tdraw.textlength(ch, font=sub_font) + 2
    cx = tx
    for ch in line2:
        tdraw.text((cx, ty), ch, font=sub_font, fill=ivory)
        cx += tdraw.textlength(ch, font=sub_font) + 2

    out_rgb = canvas.convert("RGB")
    out_rgb.save(thumb_path, "JPEG", quality=91, optimize=True)


def plan_reorder() -> dict:
    pkgs = []
    for fp in sorted(glob.glob(os.path.join(QUEUE_DIR, "package_Grand_Theft_Auto_VI_Part_*.json"))):
        m = re.search(r"Part_(\d+)\.json$", fp)
        if not m:
            continue
        pnum = int(m.group(1))
        if pnum < 60:
            continue
        d = json.load(open(fp, "r", encoding="utf-8"))
        if d.get("status") != "ready_for_upload":
            continue
        vp = d.get("video_path") or d.get("video_file") or ""
        h = _probe_height(vp)
        is_720 = (h == 720) or ("720p" in str(d.get("title", "")).lower())
        pkgs.append({"old_part": pnum, "pkg_path": fp, "data": d, "height": h, "is_720": is_720})

    pkgs.sort(key=lambda x: x["old_part"])
    pre_dec5 = [x for x in pkgs if x["is_720"]]
    dec5_plus = [x for x in pkgs if not x["is_720"]]
    ordered = pre_dec5 + dec5_plus
    slots = sorted(
        [str(x["data"].get("scheduled_time") or "") for x in pkgs if x["data"].get("scheduled_time")]
    )
    moves = []
    for idx, item in enumerate(ordered):
        new_part = 60 + idx
        new_sched = slots[idx] if idx < len(slots) else item["data"].get("scheduled_time")
        moves.append({
            "old_part": item["old_part"],
            "new_part": new_part,
            "is_720": item["is_720"],
            "new_sched": new_sched,
            "pkg_path": item["pkg_path"],
            "data": item["data"],
        })
    needs_720_ready = len(pre_dec5) >= 3
    changed = any(m["old_part"] != m["new_part"] for m in moves)
    return {"total": len(pkgs), "pre_dec5_count": len(pre_dec5), "dec5_count": len(dec5_plus), "ready_all_3_splits": needs_720_ready, "changed": changed, "moves": moves}


def apply_reorder(plan: dict) -> dict:
    if not plan["changed"]:
        return {"applied": 0, "message": "Already in chronological order."}

    # Two-phase rename through temp directory to prevent overwriting sibling part files
    tmp_dir = tempfile.mkdtemp(prefix="sa_reidx_")
    staged = []
    for m in plan["moves"]:
        d = dict(m["data"])
        old_p, new_p = m["old_part"], m["new_part"]
        rec = {"old_p": old_p, "new_p": new_p, "data": d, "new_sched": m["new_sched"], "is_720": m["is_720"], "files": {}}

        vp = d.get("video_path") or d.get("video_file") or ""
        vtt = d.get("subtitle_path") or d.get("subtitles_file") or ""
        tp = d.get("thumbnail_path") or d.get("thumbnail_file") or ""
        for kind, src, ext in (("mp4", vp, ".mp4"), ("vtt", vtt, ".vtt"), ("jpg", tp, ".jpg"), ("pkg", m["pkg_path"], ".json")):
            if src and os.path.exists(src):
                tmp_p = os.path.join(tmp_dir, f"{kind}_{old_p}_to_{new_p}{ext}")
                os.replace(src, tmp_p)
                rec["files"][kind] = tmp_p
        staged.append(rec)

    applied = 0
    for rec in staged:
        old_p, new_p, d = rec["old_p"], rec["new_p"], rec["data"]
        new_vp = os.path.join(PROC_DIR, f"Grand_Theft_Auto_VI_part {new_p}.mp4")
        new_vtt = os.path.join(QUEUE_DIR, f"subtitles_Grand_Theft_Auto_VI_Part_{new_p}.vtt")
        new_tp = os.path.join(THUMB_DIR, f"thumb_Grand_Theft_Auto_VI_Part_{new_p}.jpg")
        new_pkg = os.path.join(QUEUE_DIR, f"package_Grand_Theft_Auto_VI_Part_{new_p}.json")

        if "mp4" in rec["files"]:
            os.replace(rec["files"]["mp4"], new_vp)
            d["video_path"] = new_vp
            d["video_file"] = new_vp
        if "vtt" in rec["files"]:
            os.replace(rec["files"]["vtt"], new_vtt)
            d["subtitle_path"] = new_vtt
            d["subtitles_file"] = new_vtt
        if "jpg" in rec["files"]:
            os.replace(rec["files"]["jpg"], new_tp)
            d["thumbnail_path"] = new_tp
            d["thumbnail_file"] = new_tp
            if old_p != new_p:
                _restamp_poster_part_number(new_tp, old_p, new_p, d.get("dynamic_subtitle") or d.get("title", ""))

        d["part_num"] = new_p
        d["title"] = re.sub(rf"\(Part\s+{old_p}\)", f"(Part {new_p})", str(d.get("title", "")))
        if rec["is_720"]:
            d["title"] = d["title"].replace("1080p 60FPS", "720p 60FPS")
            d["description"] = str(d.get("description", "")).replace("1080p 60FPS", "720p 60FPS").replace("1080p", "720p")
        d["description"] = re.sub(rf"\bPart\s+{old_p}\b", f"Part {new_p}", str(d.get("description", "")))
        if rec["new_sched"]:
            d["scheduled_time"] = rec["new_sched"]
            d["scheduled_iso"] = rec["new_sched"]
            d["scheduled_date"] = rec["new_sched"][:10]
        with open(new_pkg, "w", encoding="utf-8") as jf:
            json.dump(d, jf, indent=2)
        if "pkg" in rec["files"] and os.path.exists(rec["files"]["pkg"]):
            os.remove(rec["files"]["pkg"])
        applied += 1

    try:
        os.rmdir(tmp_dir)
    except OSError:
        pass
    return {"applied": applied}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    plan = plan_reorder()
    print(f"Found {plan['total']} queued parts >= 60 (pre_dec5_720p={plan['pre_dec5_count']}, dec5_1440p={plan['dec5_count']}, all_3_pre_dec5_ready={plan['ready_all_3_splits']})")
    for m in plan["moves"]:
        arrow = f"Part {m['old_part']} -> Part {m['new_part']}" if m["old_part"] != m["new_part"] else f"Part {m['old_part']} (keep)"
        res_lbl = "720p" if m["is_720"] else "1440p"
        print(f"  {arrow:20s} | {res_lbl:5s} | sched={m['new_sched']} | {m['data'].get('title', '')[:58]}")

    if args.apply:
        if not plan["ready_all_3_splits"]:
            raise SystemExit("Waiting for all 3 pre-Dec-5 720p splits before applying reorder.")
        res = apply_reorder(plan)
        print("Applied:", res)


if __name__ == "__main__":
    main()
