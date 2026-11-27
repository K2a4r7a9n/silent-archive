#!/usr/bin/env python3
import os
import sys
import json
from video_analyzer import build_metadata
from thumbnail_generator import generate_thumbnail, generate_ab_thumbnails
from scheduler import get_next_publish_time
from youtube_uploader import get_authenticated_service, upload_video
from playlist_manager import get_or_create_playlist, add_video_to_playlist
from social_media_generator import generate_social_media_package
from shorts_renderer import render_vertical_short
from twitter_publisher import publish_tweet
from comment_manager import post_pinned_comment
from cleanup_manager import cleanup_old_published_videos
from audit_gatekeeper import run_preflight_audit

def process_pipeline():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    unprocessed_dir = os.path.join(base_dir, "Unprocessed videos")
    processed_dir = os.path.join(base_dir, "processed")
    queue_dir = os.path.join(base_dir, "upload_queue")
    thumb_dir = os.path.join(base_dir, "thumbnails")
    social_dir = os.path.join(base_dir, "social_media_packages")
    
    os.makedirs(unprocessed_dir, exist_ok=True)
    os.makedirs(processed_dir, exist_ok=True)
    os.makedirs(queue_dir, exist_ok=True)
    os.makedirs(thumb_dir, exist_ok=True)
    os.makedirs(social_dir, exist_ok=True)
    
    # Try getting YouTube Service
    yt_service = None
    try:
        yt_service = get_authenticated_service()
    except Exception as e:
        print("YouTube authentication note:", e)
        
    results = []
    
    # Scan Unprocessed videos & root directory for new video files
    video_files = []
    for sdir in [unprocessed_dir, base_dir]:
        if os.path.exists(sdir):
            for f in os.listdir(sdir):
                if f.lower().endswith((".mp4", ".mov", ".mkv", ".avi", ".webm")):
                    full_p = os.path.join(sdir, f)
                    if full_p not in video_files:
                        video_files.append(full_p)
                        
    for video_path in video_files:
        filename = os.path.basename(video_path)
        print(f"\n==========================================")
        print(f"Processing: {filename}")
        print(f"==========================================")
        
        # 0. Pre-Analysis Video Editing (Trim head/tail dead air, low-battery popups, & accelerate extended menus)
        try:
            from video_editor import smart_trim_and_excise_dead_air
            from voice_intro_outro_mixer import trim_extended_menu_dead_air
            is_afk_vid = "screenrecording_" in filename.lower() or "afk" in filename.lower()
            smart_trim_and_excise_dead_air(video_path, is_afk=is_afk_vid, in_place=True)
            trim_extended_menu_dead_air(video_path, min_dead_duration_sec=35.0, mode="fastforward")
        except Exception as pre_ed_err:
            print(f"[PRE-EDIT NOTE] {pre_ed_err}")

        # 1. Analyze video & generate metadata (strictly on final post-edit timeline)
        print("Extracting keyframes & generating explicit quest metadata...")
        meta = build_metadata(video_path)
        
        # 2. Generate A/B Dual Thumbnails for Testing
        print(f"Generating Dual-Variant A/B 16:9 thumbnails...")
        ab_paths = generate_ab_thumbnails(meta, thumb_dir)
        thumb_path = ab_paths["variant_a"]
        meta["thumbnail_path"] = thumb_path
        meta["thumbnail_variant_b"] = ab_paths["variant_b"]
        
        # 3. Schedule Publish Time (9:00 AM EST)
        pub_date, pub_iso = get_next_publish_time(meta["game_title"])
        meta["scheduled_date"] = pub_date
        meta["scheduled_iso"] = pub_iso
        print(f"Assigned Publish Slot: {pub_date} at 09:00 AM EST ({pub_iso})")
        
        # 4. Save Subtitle Track & Upload Package JSON
        from subtitle_generator import generate_subtitles
        sub_filename = f"subtitles_{meta['game_title']}_Part_{meta['part_num']}.vtt".replace(" ", "_")
        sub_path = os.path.join(queue_dir, sub_filename)
        generate_subtitles(meta, sub_path)
        meta["subtitle_path"] = sub_path

        package_filename = f"package_{meta['game_title']}_Part_{meta['part_num']}.json".replace(" ", "_")
        package_path = os.path.join(queue_dir, package_filename)
        with open(package_path, "w") as f:
            json.dump(meta, f, indent=2)
        print(f"Saved upload package: {package_path}")
        
        # 5. Generate Social Media Package & Community Post & 9:16 Short Clip
        generate_social_media_package(meta, social_dir)
        
        from community_post_generator import generate_community_post
        comm_dir = os.path.join(social_dir, "community_posts")
        comm_pkg = generate_community_post(meta, comm_dir)
        meta["community_post"] = comm_pkg
        
        # 5b. Render 9:16 Vertical Short Highlight Clip via Google Flow / Gemini AI Discovery
        shorts_dir = os.path.join(social_dir, "shorts")
        try:
            from ai_shorts_discovery import render_ai_discovered_short
            ai_short_pkg = render_ai_discovered_short(video_path, meta["game_title"], meta["part_num"], shorts_dir, chapters=meta.get("chapters"))
            if ai_short_pkg:
                meta["short_clip_path"] = ai_short_pkg.get("output_file")
                meta["short_ai_metadata"] = ai_short_pkg
        except Exception as e:
            print(f"[AI SHORTS NOTE] Using fallback renderer: {e}")
            short_path = render_vertical_short(video_path, 120, 155, meta["game_title"], meta["part_num"], shorts_dir, mode="crop", subtitle_text=meta.get("dynamic_subtitle"))
            if short_path:
                meta["short_clip_path"] = short_path

        # 5b-2. Auto-Schedule Future Short into 3-Shorts/Week Cadence Queue
        if meta.get("short_clip_path") and os.path.exists(meta["short_clip_path"]):
            try:
                from shorts_manager import schedule_future_short
                short_fname = os.path.basename(meta["short_clip_path"])
                moment_title = (meta.get("short_ai_metadata") or {}).get("moment_title") or meta.get("dynamic_subtitle") or "Epic Action"
                schedule_future_short(
                    video_filename=short_fname,
                    game_title=meta["game_title"],
                    part_num=meta["part_num"],
                    moment_title=moment_title
                )
            except Exception as sched_err:
                print(f"[SHORTS SCHEDULER NOTE] Could not auto-schedule Short: {sched_err}")
            
        # 5c. Prepare Twitter X Post (dispatched via social_dispatcher only once video is live & public on YouTube)
        promo_img = os.path.join(social_dir, f"promo_{meta['game_title']}_Part_{meta['part_num']}.jpg".replace(" ", "_"))
        tweet_text = (
            f"🎮 {meta['game_title']} - Part {meta['part_num']} is live!\n\n"
            f"📺 Watch 4K No Commentary:\n"
            f"https://www.youtube.com/@thesilentgamearchive\n\n"
            f"#{meta['game_title'].replace(' ', '')} #TheSilentGameArchive #Gaming"
        )
        meta["prepared_tweet_text"] = tweet_text
        meta["prepared_promo_img"] = promo_img if os.path.exists(promo_img) else None
        
        # 5d. PRE-FLIGHT AUDIT GATEKEEPER CHECK (A-Grade Assurance)
        print("\n🔍 Running Pre-Flight Audit Gatekeeper...")
        audit_report = run_preflight_audit(meta, base_dir)
        meta["audit_report"] = audit_report
        
        # Save structured audit report
        audit_log_dir = os.path.join(base_dir, "logs", "audit_reports")
        os.makedirs(audit_log_dir, exist_ok=True)
        audit_file = os.path.join(audit_log_dir, f"audit_{meta['game_title']}_Part_{meta['part_num']}.json".replace(" ", "_"))
        with open(audit_file, "w") as f:
            json.dump(audit_report, f, indent=2)

        if not audit_report["passed"]:
            print("\n❌ [CRITICAL AUDIT FAILURE] Video failed pre-flight gatekeeper checks!")
            for cf in audit_report["critical_failures"]:
                print(f"   ⛔ {cf}")
            print("Aborting YouTube upload for this video to protect channel standards.")
            results.append(meta)
            continue
        else:
            print(f"✅ Pre-Flight Audit Passed! Score: {audit_report['audit_score']}% (Zero lexical or spec violations)")

        # 5e. Broadcast EBU R128 Audio Mastering (-14.0 LUFS, -1.0 dBTP, 48kHz)
        try:
            from audio_mastering import master_video_audio
            print("🎚️ Running Broadcast EBU R128 Audio Mastering (-14.0 LUFS / -1.0 dBTP)...")
            audio_res = master_video_audio(video_path, in_place=True)
            meta["audio_mastering"] = audio_res
            print(f"   🔊 Audio Mastered: {audio_res.get('action')} (Input: {audio_res.get('before', {}).get('input_i')} LUFS)")
        except Exception as aud_err:
            print(f"   ⚠️ Audio mastering note: {aud_err}")

        # 6. Upload to YouTube, Assign Playlist & Post Pinned Comment
        if yt_service:
            try:
                # Auto Create / Get Playlist for Game Title
                playlist_id = get_or_create_playlist(yt_service, meta["game_title"])
                meta["playlist_id"] = playlist_id
                
                # Upload & Schedule Video on YouTube
                vid_id = upload_video(yt_service, video_path, meta, thumb_path, pub_iso)
                meta["youtube_video_id"] = vid_id
                
                # Assign to Playlist
                if vid_id and playlist_id:
                    add_video_to_playlist(yt_service, vid_id, playlist_id)
                    
                # Auto-post Structured Pinned Comment
                if vid_id:
                    post_pinned_comment(yt_service, vid_id, meta["game_title"], meta["part_num"], playlist_id)
                    
                # Move processed video to processed directory
                try:
                    import shutil
                    dest_video_path = os.path.join(processed_dir, filename)
                    if os.path.abspath(video_path) != os.path.abspath(dest_video_path):
                        shutil.move(video_path, dest_video_path)
                        meta["video_path"] = dest_video_path
                        print(f"📦 Moved processed video to: {dest_video_path}")
                except Exception as move_err:
                    print(f"Warning: Could not move {filename} to processed directory: {move_err}")
            except Exception as upload_err:
                print(f"Upload error for {filename}: {upload_err}")
                
        # 6b. Post-Series Finale Trigger: Check if this video finishes a series
        sub_lower = meta.get("dynamic_subtitle", "").lower()
        if "final" in sub_lower or "ending" in sub_lower or meta.get("is_final_part"):
            print(f"\n🎬 [POST-SERIES FINALE TRIGGER] Final episode detected for '{meta['game_title']}'! Auto-generating Master Full Game Compilation...")
            try:
                from compilation_builder import build_compilation
                from scheduler import get_next_compilation_publish_time
                comp_meta = build_compilation(meta["game_title"], [meta], queue_dir)
                comp_date, comp_iso = get_next_compilation_publish_time(meta["game_title"])
                comp_meta["scheduled_date"] = comp_date
                comp_meta["scheduled_iso"] = comp_iso
                print(f"SUCCESS: Auto-scheduled '{meta['game_title']} Full Game Movie' -> Sat, {comp_date} at 3:00 PM EST ({comp_iso})")
            except Exception as comp_err:
                print(f"Compilation trigger warning: {comp_err}")
                
        results.append(meta)
        
    # 7. Sync Master Google Sheet Tracker
    if yt_service:
        try:
            print("\n[GOOGLE SHEET SYNC] Synchronizing Master Tracker tabs & Overview Dashboard...")
            from sync_google_sheet import sync_sheet
            sync_sheet()
        except Exception as sync_err:
            print(f"Google Sheet sync warning: {sync_err}")
            
        # 8. Run 7-day Cleanup Manager to keep local storage clean (One-Week Retention Rule)
        try:
            cleanup_old_published_videos(7)
        except Exception as clean_err:
            print(f"Storage cleanup warning: {clean_err}")

    return results

if __name__ == "__main__":
    process_pipeline()
