#!/usr/bin/env python3
"""
Media Bumper Generator for The Silent Game Archive.
Generates broadcast-grade 60FPS Intro (3s) and Outro (10s) with audio chimes.
"""

import os
import subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
os.makedirs(ASSETS_DIR, exist_ok=True)

def create_intro_frame(width=1920, height=1080):
    img = Image.new("RGBA", (width, height), (10, 14, 20, 255))
    draw = ImageDraw.Draw(img)

    # Subtle radial glow behind center text
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow)
    cx, cy = width // 2, height // 2
    g_draw.ellipse([cx - 500, cy - 200, cx + 500, cy + 200], fill=(0, 180, 230, 45))
    glow = glow.filter(ImageFilter.GaussianBlur(80))
    img = Image.alpha_composite(img, glow)

    # Typography
    font_main = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Black.ttf", 72)
    font_sub = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", 36)

    title = "THE SILENT GAME ARCHIVE"
    bbox = font_main.getbbox(title)
    tw = bbox[2] - bbox[0]
    draw = ImageDraw.Draw(img)

    # Drop shadow
    draw.text(((width - tw) // 2 + 4, cy - 70 + 4), title, font=font_main, fill=(0, 0, 0, 220))
    # Crisp white text with cyan hint
    draw.text(((width - tw) // 2, cy - 70), title, font=font_main, fill=(245, 250, 255, 255))

    sub = "4K 60FPS • NO COMMENTARY"
    sbox = font_sub.getbbox(sub)
    sw = sbox[2] - sbox[0]
    draw.text(((width - sw) // 2, cy + 35), sub, font=font_sub, fill=(0, 220, 255, 240))

    frame_path = os.path.join(ASSETS_DIR, "intro_card.png")
    img.convert("RGB").save(frame_path)
    return frame_path

def create_outro_frame(width=1920, height=1080):
    img = Image.new("RGBA", (width, height), (10, 12, 18, 255))
    draw = ImageDraw.Draw(img)

    # Background ambient lighting
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow)
    g_draw.ellipse([width//2 - 600, 100, width//2 + 600, 500], fill=(0, 160, 220, 35))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    img = Image.alpha_composite(img, glow)

    font_main = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Black.ttf", 64)
    font_sub = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", 32)
    font_card = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", 26)

    draw = ImageDraw.Draw(img)

    # Header
    title = "THANKS FOR WATCHING"
    bbox = font_main.getbbox(title)
    tw = bbox[2] - bbox[0]
    draw.text(((width - tw) // 2, 120), title, font=font_main, fill=(255, 255, 255, 255))

    sub = "SUBSCRIBE FOR DAILY NO COMMENTARY GAMEPLAY"
    sbox = font_sub.getbbox(sub)
    sw = sbox[2] - sbox[0]
    draw.text(((width - sw) // 2, 210), sub, font=font_sub, fill=(0, 220, 255, 230))

    # Safe visual card outlines for YouTube End Screen
    # Video Card 1 (Left)
    v1_box = [200, 360, 780, 686]
    draw.rectangle(v1_box, outline=(0, 200, 240, 180), width=3)
    draw.text((230, 640), "PREVIOUS EPISODE", font=font_card, fill=(180, 230, 255, 200))

    # Video Card 2 (Right)
    v2_box = [1140, 360, 1720, 686]
    draw.rectangle(v2_box, outline=(0, 200, 240, 180), width=3)
    draw.text((1170, 640), "RECOMMENDED NEXT", font=font_card, fill=(180, 230, 255, 200))

    # Subscribe Circular Safe Zone (Center)
    sub_box = [880, 440, 1040, 600]
    draw.ellipse(sub_box, outline=(255, 215, 0, 200), width=3)
    draw.text((915, 620), "SUBSCRIBE", font=font_card, fill=(255, 220, 50, 220))

    frame_path = os.path.join(ASSETS_DIR, "outro_card.png")
    img.convert("RGB").save(frame_path)
    return frame_path

def build_video_bumpers():
    intro_img = create_intro_frame()
    outro_img = create_outro_frame()

    intro_video = os.path.join(ASSETS_DIR, "channel_intro_3s.mp4")
    outro_video = os.path.join(ASSETS_DIR, "channel_outro_10s.mp4")

    # Render 3s Intro Video with fade-in / fade-out & gentle synth sine chime
    cmd_intro = [
        "ffmpeg", "-y",
        "-loop", "1", "-t", "3", "-i", intro_img,
        "-f", "lavfi", "-t", "3", "-i", "sine=frequency=432:duration=3",
        "-filter_complex",
        "[0:v]fade=type=in:duration=0.5,fade=type=out:start_time=2.5:duration=0.5,format=yuv420p[v];"
        "[1:a]volume=0.08,afade=type=in:duration=0.5,afade=type=out:start_time=2.3:duration=0.7[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "h264_videotoolbox", "-b:v", "35M",
        "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
        "-r", "60",
        intro_video
    ]
    subprocess.run(cmd_intro, check=True)
    print(f"✅ Generated 3s Channel Intro: {intro_video}")

    # Render 10s Outro Video with fade-in / fade-out
    cmd_outro = [
        "ffmpeg", "-y",
        "-loop", "1", "-t", "10", "-i", outro_img,
        "-f", "lavfi", "-t", "10", "-i", "sine=frequency=288:duration=10",
        "-filter_complex",
        "[0:v]fade=type=in:duration=0.8,fade=type=out:start_time=9.2:duration=0.8,format=yuv420p[v];"
        "[1:a]volume=0.05,afade=type=in:duration=0.8,afade=type=out:start_time=8.5:duration=1.5[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "h264_videotoolbox", "-b:v", "35M",
        "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
        "-r", "60",
        outro_video
    ]
    subprocess.run(cmd_outro, check=True)
    print(f"✅ Generated 10s Channel Outro: {outro_video}")
    return intro_video, outro_video

if __name__ == "__main__":
    build_video_bumpers()
