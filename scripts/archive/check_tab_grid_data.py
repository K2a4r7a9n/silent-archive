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
    
    res = service.spreadsheets().get(
        spreadsheetId=SPREADSHEET_ID,
        ranges=["'Pacific Drive'!A1:H2", "'Crimson Desert'!A1:H2", "'AFK Journey'!A1:H2"],
        includeGridData=True
    ).execute()
    
    for s in res["sheets"]:
        title = s["properties"]["title"]
        data = s["data"][0]
        rows = data.get("rowData", [])
        print(f"\n================ TAB: {title} ================")
        if len(rows) > 0:
            h_cells = rows[0].get("values", [])
            print("Header Row Format Sample (Cell 0):")
            print(json.dumps(h_cells[0].get("userEnteredFormat", {}), indent=2))
        if len(rows) > 1:
            d_cells = rows[1].get("values", [])
            print("Data Row 1 Format Sample (Cell 0):")
            print(json.dumps(d_cells[0].get("userEnteredFormat", {}), indent=2))

if __name__ == "__main__":
    main()
