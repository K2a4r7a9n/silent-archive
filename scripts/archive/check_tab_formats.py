#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")
SPREADSHEET_ID = "1LIdQhbzBegJ7Mn1IMnyLvNCitQpfUNHVgWWPcYi9M6M"

def main():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    service = googleapiclient.discovery.build("sheets", "v4", credentials=creds)
    
    meta = service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
    sheets = meta.get("sheets", [])
    
    for s in sheets[:6]:
        title = s["properties"]["title"]
        sid = s["properties"]["sheetId"]
        idx = s["properties"].get("index")
        
        val_res = service.spreadsheets().values().get(
            spreadsheetId=SPREADSHEET_ID,
            range=f"'{title}'!A1:C2"
        ).execute()
        vals = val_res.get("values", [])
        print(f"Tab '{title}' (Index: {idx}, ID: {sid}):")
        if vals:
            print("  Header:", vals[0])
            if len(vals) > 1:
                print("  Row 1:", vals[1])
        else:
            print("  [EMPTY TAB]")

if __name__ == "__main__":
    main()
