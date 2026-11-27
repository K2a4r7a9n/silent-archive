#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")
SPREADSHEET_ID = "1LIdQhbzBegJ7Mn1IMnyLvNCitQpfUNHVgWWPcYi9M6M"

def reorder_tabs():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    service = googleapiclient.discovery.build("sheets", "v4", credentials=creds)
    meta = service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
    existing_sheets = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta.get("sheets", [])}
    
    desired_order = [
        "Overview Dashboard",
        "Two-Point Museum",
        "AFK Journey",
        "Crimson Desert",
        "Click The Button",
        "Pacific Drive",
        "Atomfall",
        "Fortnite",
        "Spider-Man 2",
        "Cyberpunk 2077",
        "AC Valhalla",
        "Dying Light 2",
        "Stray",
        "The Outer Worlds",
        "The Outer Worlds 2",
        "Saints Row",
        "Watch Dogs Legion",
        "Little Nightmares 2",
        "Call of Duty & Arcade",
        "Standalone Games",
        "Cult of the Lamb",
        "Metro Exodus",
        "Destruction All Stars",
        "Ambience"
    ]
    
    # Collect remaining sheets if any
    for title in existing_sheets:
        if title not in desired_order:
            desired_order.append(title)
            
    requests = []
    for idx, title in enumerate(desired_order):
        if title in existing_sheets:
            sid = existing_sheets[title]
            requests.append({
                "updateSheetProperties": {
                    "properties": {
                        "sheetId": sid,
                        "index": idx
                    },
                    "fields": "index"
                }
            })
            
    print(f"Reordering {len(requests)} tabs so most recent series appear first...")
    service.spreadsheets().batchUpdate(
        spreadsheetId=SPREADSHEET_ID,
        body={"requests": requests}
    ).execute()
    print("SUCCESS: Tab order updated successfully!")

if __name__ == "__main__":
    reorder_tabs()
