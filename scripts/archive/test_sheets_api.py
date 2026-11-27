#!/usr/bin/env python3
import os
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")
SPREADSHEET_ID = "1LIdQhbzBegJ7Mn1IMnyLvNCitQpfUNHVgWWPcYi9M6M"

def main():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    service = googleapiclient.discovery.build("sheets", "v4", credentials=creds)
    try:
        res = service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
        print("Success fetching spreadsheet metadata:")
        print(res.get("properties", {}).get("title"))
    except Exception as e:
        print(f"Error accessing Google Sheets API: {e}")

if __name__ == "__main__":
    main()
