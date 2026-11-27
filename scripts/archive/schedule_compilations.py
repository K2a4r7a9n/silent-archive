#!/usr/bin/env python3
import os
import json
from scheduler import get_next_compilation_publish_time

def schedule_all_compilations():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    queue_dir = os.path.join(base_dir, "upload_queue")
    
    compilation_games = [
        "Click The Button",
        "Little Nightmares 2",
        "Watch Dogs Legion"
    ]
    
    scheduled_summary = []
    
    print("\n==========================================")
    print("[COMPILATION SCHEDULER] Assigning Saturday 3:00 PM EST (19:00 UTC) Release Slots...")
    print("==========================================")
    
    for game in compilation_games:
        pkg_path = os.path.join(queue_dir, f"compilation_package_{game.replace(' ', '_')}.json")
        if os.path.exists(pkg_path):
            with open(pkg_path) as f:
                meta = json.load(f)
                
            date_str, iso_str = get_next_compilation_publish_time(game)
            meta["scheduled_date"] = date_str
            meta["scheduled_iso"] = iso_str
            
            with open(pkg_path, "w") as f:
                json.dump(meta, f, indent=2)
                
            print(f"SUCCESS: Scheduled '{game} Compilation' -> Sat, {date_str} at 15:00 EST ({iso_str})")
            scheduled_summary.append({
                "game": game,
                "date": date_str,
                "iso": iso_str,
                "duration": meta.get("total_duration_str", "")
            })
            
    print("==========================================")
    return scheduled_summary

if __name__ == "__main__":
    schedule_all_compilations()
