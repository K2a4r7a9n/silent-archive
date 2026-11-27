#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")
SPREADSHEET_ID = "1LIdQhbzBegJ7Mn1IMnyLvNCitQpfUNHVgWWPcYi9M6M"

def get_sheets_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("sheets", "v4", credentials=creds)

def main():
    service = get_sheets_service()
    meta = service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
    sheets = meta.get("sheets", [])
    print(f"Spreadsheet Title: {meta.get('properties', {}).get('title')}")
    print(f"Total Sheets (Tabs): {len(sheets)}\n")
    for s in sheets:
        props = s.get("properties", {})
        print(f"Tab Title: '{props.get('title')}' | Sheet ID: {props.get('sheetId')} | GridProperties: {props.get('gridProperties')}")

if __name__ == "__main__":
    main()
