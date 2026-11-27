#!/usr/bin/env python3
import os
import json
import re
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")
SPREADSHEET_ID = "1LIdQhbzBegJ7Mn1IMnyLvNCitQpfUNHVgWWPcYi9M6M"

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    sheets_service = googleapiclient.discovery.build("sheets", "v4", credentials=creds)
    yt_service = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    return sheets_service, yt_service

def ensure_tabs_exist(sheets_service):
    meta = sheets_service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
    existing_tabs = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta.get("sheets", [])}
    
    required_tabs = ["Overview Dashboard", "Crimson Desert", "AFK Journey", "Two-Point Museum", "Click The Button"]
    
    requests = []
    for tab_name in required_tabs:
        if tab_name not in existing_tabs:
            print(f"Creating missing tab: '{tab_name}'")
            requests.append({
                "addSheet": {
                    "properties": {
                        "title": tab_name,
                        "gridProperties": {
                            "rowCount": 1000,
                            "columnCount": 26,
                            "frozenRowCount": 1
                        }
                    }
                }
            })
            
    if requests:
        sheets_service.spreadsheets().batchUpdate(
            spreadsheetId=SPREADSHEET_ID,
            body={"requests": requests}
        ).execute()
        print("Missing tabs created successfully!")

def sync_master_tracker():
    sheets_service, yt_service = get_service()
    ensure_tabs_exist(sheets_service)
    
    game_videos = {
        "Crimson Desert": [
            "amgJvTAyqnw", "bDrDAvazAsw", "GVGCdUQNdlk", "iEuWwvyFfKo", "qF_xELK74xM",
            "UvVYvpyLSqE", "nSu7x9gfteI", "EgZkz3HcI58", "CrIXewfNBwo", "yg8LKaNAvoI",
            "vy1gF_pt5_k", "Pt1eP3I5EG8", "wgD_RL7H6eE", "P7sQoWBGfAc", "IArzZdfrRCU",
            "Uht_JBX1fks", "1wxPftWKlfM", "Scjir8jPlpA", "yazcHJG69jA", "cpb3015HZpo",
            "8YiG8QtZIRc", "R6ND4RsGsas", "KTjmCpcDa1A", "rWNcd8toOvk", "-BFFrHE4qLs",
            "__Kb99URftM", "dvypImB8cAk"
        ],
        "AFK Journey": [
            "nbQ4dAIVOsg", "ns0dIgzTGuk"
        ],
        "Two-Point Museum": [
            "vWb_QXnOY2k"
        ],
        "Click The Button": [
            "rRXnzP5x5kA", "wLtENBNJexU", "umkWIIJLYnA"
        ]
    }
    
    all_rows_for_overview = []
    
    for game_tab, vids in game_videos.items():
        print(f"\n[SYNCING TAB] '{game_tab}' ({len(vids)} videos)...")
        resp = yt_service.videos().list(part="snippet,status", id=",".join(vids)).execute()
        items = resp.get("items", [])
        
        tab_rows = [
            ["Part #", "Publish Date", "Current Video Title", "Full Description", "SEO Tags", "Status", "Video ID", "YouTube Link"]
        ]
        
        def extract_part(item):
            t = item["snippet"].get("title", "")
            m = re.search(r'Part\s*(\d+)', t, re.IGNORECASE)
            return int(m.group(1)) if m else 999
            
        sorted_items = sorted(items, key=extract_part)
        
        for item in sorted_items:
            vid = item["id"]
            snip = item["snippet"]
            stat = item["status"]
            
            title = snip.get("title", "")
            desc = snip.get("description", "")
            tags_list = snip.get("tags", [])
            tags_str = ", ".join(tags_list)
            
            privacy = stat.get("privacyStatus", "private")
            pub_at = stat.get("publishAt", "")
            if privacy == "public":
                status_str = "Published"
            elif pub_at:
                status_str = "Scheduled"
            else:
                status_str = "Private"
                
            m = re.search(r'Part\s*(\d+)', title, re.IGNORECASE)
            part_num = m.group(1) if m else ""
            yt_link = f"https://www.youtube.com/watch?v={vid}"
            
            row = [part_num, pub_at, title, desc, tags_str, status_str, vid, yt_link]
            tab_rows.append(row)
            all_rows_for_overview.append([game_tab] + row)
            
        sheets_service.spreadsheets().values().update(
            spreadsheetId=SPREADSHEET_ID,
            range=f"'{game_tab}'!A1",
            valueInputOption="USER_ENTERED",
            body={"values": tab_rows}
        ).execute()
        print(f"Tab '{game_tab}' updated with {len(tab_rows)-1} rows.")
        
    print("\n[SYNCING OVERVIEW DASHBOARD]...")
    overview_header = [["Game Series", "Part #", "Publish Date", "Current Video Title", "Full Description", "SEO Tags", "Status", "Video ID", "YouTube Link"]]
    
    def overview_sort_key(row):
        pub = row[2]
        return pub if pub else "9999-99-99"
        
    sorted_overview = sorted(all_rows_for_overview, key=overview_sort_key)
    overview_data = overview_header + sorted_overview
    
    sheets_service.spreadsheets().values().update(
        spreadsheetId=SPREADSHEET_ID,
        range="'Overview Dashboard'!A1",
        valueInputOption="USER_ENTERED",
        body={"values": overview_data}
    ).execute()
    print("Overview Dashboard updated successfully!")
    
    print("\n[FORMATTING] Applying master visual formatting rules...")
    from format_master_tracker import format_all_tabs
    format_all_tabs()
    
    print("\n[REORDER TABS] Ordering sheets so most recent series appear first...")
    from reorder_tabs import reorder_tabs
    reorder_tabs()

if __name__ == "__main__":
    sync_master_tracker()
