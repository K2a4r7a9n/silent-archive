#!/usr/bin/env python3
import os
import sys
import json
import shutil
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from youtube_uploader import get_authenticated_service, verify_target_channel, upload_video
from googleapiclient.http import MediaFileUpload

def make_cyan_glowing_title(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 80
    w = tw + pad * 2
    h = th + pad * 2
    
    glow_wide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_wide = ImageDraw.Draw(glow_wide)
    gd_wide.text((pad, pad), text, fill=(0, 220, 255, 220), font=font, stroke_width=20, stroke_fill=(0, 180, 240, 180))
    blur_wide = glow_wide.filter(ImageFilter.GaussianBlur(radius=16))
    
    glow_intense = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_int = ImageDraw.Draw(glow_intense)
    gd_int.text((pad, pad), text, fill=(180, 245, 255, 245), font=font, stroke_width=8, stroke_fill=(0, 200, 255, 220))
    blur_int = glow_intense.filter(ImageFilter.GaussianBlur(radius=5))
    
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((pad + 4, pad + 4), text, fill=(0, 0, 0, 250), font=font, stroke_width=8, stroke_fill=(0, 0, 0, 250))
    blur_shadow = shadow.filter(ImageFilter.GaussianBlur(radius=4))
    
    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=2, stroke_fill=(0, 100, 150, 255))
    
    result = Image.alpha_composite(blur_shadow, blur_wide)
    result = Image.alpha_composite(result, blur_int)
    result = Image.alpha_composite(result, core)
    return result

def make_clean_white_part_text(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 20
    w = tw + pad * 2
    h = th + pad * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(canvas)
    
    cd.text((pad + 4, pad + 4), text, fill=(0, 0, 0, 240), font=font, stroke_width=6, stroke_fill=(0, 0, 0, 240))
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=4, stroke_fill=(20, 20, 20, 255))
    
    return canvas, tw, th, pad

def generate_movie_thumbnail(game_title, bg_file, output_path):
    target_w, target_h = 1920, 1080
    if os.path.exists(bg_file):
        img = Image.open(bg_file).convert("RGBA")
    else:
        img = Image.new("RGBA", (target_w, target_h), (15, 20, 30, 255))

    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.25)
    img = ImageEnhance.Color(img).enhance(1.30)
    img = ImageEnhance.Sharpness(img).enhance(1.25)

    base_dir = os.path.dirname(os.path.abspath(__file__))
    bebas_font = os.path.join(base_dir, "BebasNeue-Regular.ttf")
    if not os.path.exists(bebas_font):
        bebas_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
    try:
        font_part = ImageFont.truetype(bebas_font, 96)
        font_title = ImageFont.truetype(bebas_font, 130)
    except Exception:
        font_part = font_title = ImageFont.load_default()

    # Vignette
    vignette = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    v_draw = ImageDraw.Draw(vignette)
    v_draw.rectangle([0, 0, 650, 1080], fill=(0, 0, 0, 100))
    v_draw.rectangle([950, 0, 1920, 350], fill=(0, 0, 0, 100))
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=30))
    img = Image.alpha_composite(img, vignette)

    # Top-Left Logo / Title
    logo_x = 55
    logo_y = 35
    logo_img = make_cyan_glowing_title(game_title.upper(), font_part)
    logo_h = logo_img.height // 2
    img.paste(logo_img, (logo_x - 40, logo_y - 40), logo_img)

    # White FULL MOVIE text under logo
    white_part_comp, tw, th, pad = make_clean_white_part_text("FULL MOVIE", font_part)
    img.paste(white_part_comp, (logo_x + 10, logo_y + logo_h + 10), white_part_comp)

    # Top-Right Cyan Title Header
    cyan_title_comp = make_cyan_glowing_title("FULL GAME PLAYTHROUGH", font_title)
    img.paste(cyan_title_comp, (800, 20), cyan_title_comp)

    img_sharp = img.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.8, percent=130, threshold=2))
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    img_sharp.save(output_path, "JPEG", quality=90)
    print(f"Generated Movie Thumbnail for {game_title} at: {output_path}")
    return output_path

def run_master_pipeline():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    queue_dir = os.path.join(base_dir, "upload_queue")
    thumb_dir = os.path.join(base_dir, "thumbnails")
    unproc_dir = os.path.join(base_dir, "Unprocessed videos")
    proc_base = os.path.join(unproc_dir, "processed")

    yt = get_authenticated_service()
    if not yt:
        print("Error: YouTube service authentication failed!")
        return
        
    verify_target_channel(yt)
    print("\n==========================================")
    print("🔒 [SAFETY LOCK ACTIVE] Fully locked to 'The Silent Game Archive'!")
    print("==========================================")

    # STEP 1: Overhaul Movie Compilation Thumbnails & Update Live
    movies = [
        {
            "title": "Click The Button",
            "video_id": "sJC4lvSQbQ0",
            "bg": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/click_comp_concept_bg_1788970832007.jpg"
        },
        {
            "title": "Little Nightmares 2",
            "video_id": "X74CnyRj1TQ",
            "bg": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/ln2_comp_concept_bg_1788970850181.jpg"
        },
        {
            "title": "Watch Dogs Legion",
            "video_id": "_aRl_eSZrQk",
            "bg": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/wdl_comp_concept_bg_1788970882170.jpg"
        }
    ]

    print("\n🎬 STEP 1: Updating Movie Compilation Thumbnails Live on YouTube Studio...")
    for m in movies:
        out_thumb = os.path.join(thumb_dir, f"thumb_movie_{m['title'].replace(' ', '_')}.jpg")
        generate_movie_thumbnail(m["title"], m["bg"], out_thumb)
        
        try:
            yt.thumbnails().set(
                videoId=m["video_id"],
                media_body=MediaFileUpload(out_thumb)
            ).execute()
            print(f"SUCCESS: Updated Movie Thumbnail for '{m['title']}' (ID: {m['video_id']})")
        except Exception as err:
            print(f"Note updating movie thumbnail for {m['title']}: {err}")

    # STEP 2: Process / Update Episode Videos (AFK 3-7, Crimson Desert 29, Hell Is Us 1)
    episodes = [
        "package_AFK_Journey_Part_3.json",
        "package_AFK_Journey_Part_4.json",
        "package_AFK_Journey_Part_5.json",
        "package_AFK_Journey_Part_6.json",
        "package_AFK_Journey_Part_7.json",
        "package_Crimson_Desert_Part_29.json",
        "package_Hell_Is_Us_Part_1.json"
    ]

    print("\n🎬 STEP 2: Processing & Updating/Uploading Episode Packages...")
    for pkg_file in episodes:
        pkg_path = os.path.join(queue_dir, pkg_file)
        if not os.path.exists(pkg_path):
            continue
            
        with open(pkg_path) as f:
            meta = json.load(f)
            
        vid_id = meta.get("youtube_video_id")
        video_path = meta.get("video_path")
        thumb_path = meta.get("thumbnail_path")
        pub_iso = meta.get("scheduled_iso")
        game_title = meta.get("game_title")
        part_num = meta.get("part_num")

        if vid_id:
            print(f"\nUpdating existing video '{meta['title']}' (ID: {vid_id}) live on YouTube Studio...")
            try:
                # Update Video Snippet & Status
                yt.videos().update(
                    part="snippet,status",
                    body={
                        "id": vid_id,
                        "snippet": {
                            "title": meta["title"],
                            "description": meta["description"],
                            "tags": meta.get("tags", []),
                            "categoryId": "20"
                        },
                        "status": {
                            "privacyStatus": "private",
                            "publishAt": pub_iso,
                            "selfDeclaredMadeForKids": False
                        }
                    }
                ).execute()
                print(f"SUCCESS: Updated Video Snippet for '{game_title} Part {part_num}'!")

                # Update Thumbnail
                if thumb_path and os.path.exists(thumb_path):
                    yt.thumbnails().set(
                        videoId=vid_id,
                        media_body=MediaFileUpload(thumb_path)
                    ).execute()
                    print(f"SUCCESS: Updated Thumbnail for '{game_title} Part {part_num}'!")
            except Exception as e:
                print(f"Note updating video {vid_id}: {e}")
        else:
            if video_path and os.path.exists(video_path):
                print(f"\nFresh Uploading '{meta['title']}' to YouTube Studio...")
                try:
                    new_vid_id = upload_video(yt, video_path, meta, thumb_path, pub_iso)
                    meta["youtube_video_id"] = new_vid_id
                    with open(pkg_path, "w") as f:
                        json.dump(meta, f, indent=2)
                    print(f"SUCCESS: Uploaded '{game_title} Part {part_num}' (ID: {new_vid_id})!")
                except Exception as e:
                    print(f"Error uploading {game_title} Part {part_num}: {e}")

    # STEP 3: Move Processed Raw Videos into Game Subdirectories
    print("\n📁 STEP 3: Moving Processed Raw Video Files to Game Subdirectories...")
    raw_mappings = {
        "AFK part 3.MP4": "AFK_Journey",
        "AFK part 4.MP4": "AFK_Journey",
        "AFK part 5.MP4": "AFK_Journey",
        "AFK part 6.MP4": "AFK_Journey",
        "AFK part 7.MP4": "AFK_Journey",
        "Crimson desert part 29.mp4": "Crimson_Desert",
        "Hell is Us part 1.mp4": "Hell_Is_Us"
    }

    for raw_name, game_subfolder in raw_mappings.items():
        src_path = os.path.join(unproc_dir, raw_name)
        if os.path.exists(src_path):
            target_folder = os.path.join(proc_base, game_subfolder)
            os.makedirs(target_folder, exist_ok=True)
            dest_path = os.path.join(target_folder, raw_name)
            shutil.move(src_path, dest_path)
            print(f"Moved {raw_name} -> {dest_path}")

    print("\n==========================================")
    print("🎉 MASTER PIPELINE EXECUTION FINISHED SUCCESSFULLY!")
    print("==========================================")

if __name__ == "__main__":
    run_master_pipeline()
