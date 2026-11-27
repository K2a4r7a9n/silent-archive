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
    
    meta = service.spreadsheets().get(
        spreadsheetId=SPREADSHEET_ID,
        includeGridData=True
    ).execute()
    
    for sheet in meta.get("sheets", []):
        props = sheet["properties"]
        title = props["title"]
        sid = props["sheetId"]
        data = sheet.get("data", [{}])[0]
        rows = data.get("rowData", [])
        print(f"Sheet '{title}' (ID: {sid}) -> Total rows in grid: {len(rows)}")
        if rows:
            header_vals = [c.get("formattedValue") for c in rows[0].get("values", [])]
            print(f"   Header values: {header_vals[:5]}")
            if len(rows) > 1:
                row1_vals = [c.get("formattedValue") for c in rows[1].get("values", [])]
                print(f"   Row 1 values: {row1_vals[:5]}")
                fmt = rows[0]["values"][0].get("userEnteredFormat", {})
                bg = fmt.get("backgroundColor", {})
                print(f"   Header BG Color: {bg}")

if __name__ == "__main__":
    main()
