#!/usr/bin/env python3
import os
import json
from datetime import datetime, timedelta

SCHEDULE_STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schedule_state.json")

def load_schedule_state():
    if os.path.exists(SCHEDULE_STATE_FILE):
        with open(SCHEDULE_STATE_FILE) as f:
            return json.load(f)
    return {"last_mwf_date": None, "last_offday_date": None, "scheduled_items": []}

def save_schedule_state(state):
    with open(SCHEDULE_STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def get_next_publish_time(game_title):
    """
    Delegates to the Adaptive 4-Window Daily Grid in video_folder_watcher.py
    (09:00 AM, 01:30 PM, 05:30 PM, 09:00 PM EST) and records the assigned slot in schedule_state.json.
    """
    from video_folder_watcher import get_channel_standard_schedule_slot
    pub_date, publish_iso = get_channel_standard_schedule_slot(game_title, is_compilation=False)
    state = load_schedule_state()
    is_mobile = "AFK" in game_title
    state.setdefault("scheduled_items", []).append({
        "game_title": game_title,
        "is_mobile": is_mobile,
        "publish_date": pub_date,
        "publish_iso": publish_iso,
        "scheduled_time": publish_iso,
    })
    save_schedule_state(state)
    return pub_date, publish_iso

def get_next_compilation_publish_time(game_title):
    state = load_schedule_state()
    now = datetime.now()
    candidate = (now + timedelta(days=1)).replace(hour=19, minute=0, second=0, microsecond=0)
    
    occupied_dates = set(item.get("publish_date") for item in state.get("scheduled_items", []))
    comp_dates = set(item.get("publish_date") for item in state.get("compilation_items", []))
    occupied_dates.update(comp_dates)
    
    while True:
        weekday = candidate.weekday()  # Sat = 5
        date_str = candidate.strftime("%Y-%m-%d")
        date_iso = candidate.strftime("%Y-%m-%dT19:00:00Z")
        
        if weekday == 5 and date_str not in occupied_dates:
            break
            
        candidate += timedelta(days=1)
        candidate = candidate.replace(hour=19, minute=0, second=0, microsecond=0)
        
    publish_iso = candidate.strftime("%Y-%m-%dT19:00:00Z")
    date_str = candidate.strftime("%Y-%m-%d")
    
    if "compilation_items" not in state:
        state["compilation_items"] = []
        
    state["compilation_items"].append({
        "game_title": game_title,
        "is_compilation": True,
        "publish_date": date_str,
        "publish_iso": publish_iso
    })
    save_schedule_state(state)
    
    return date_str, publish_iso

if __name__ == "__main__":
    date_str, iso_str = get_next_publish_time("Click the button")
    print("Next MWF slot:", date_str, iso_str)
    date_str2, iso_str2 = get_next_publish_time("AFK Journey")
    print("Next AFK slot:", date_str2, iso_str2)
