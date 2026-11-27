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
    
    print("=== CURRENT SHEET INDEX ORDER ===")
    for s in sheets:
        props = s["properties"]
        print(f"Index {props.get('index')}: '{props.get('title')}' (ID: {props.get('sheetId')})")

if __name__ == "__main__":
    main()
