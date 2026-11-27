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
    
    # Inspect Pacific Drive tab formatting
    res = service.spreadsheets().get(
        spreadsheetId=SPREADSHEET_ID,
        ranges=["'Pacific Drive'!A1:H3"],
        includeGridData=True
    ).execute()
    
    sheet = res["sheets"][0]
    data = sheet["data"][0]
    row_data = data.get("rowMetadata", [])
    col_data = data.get("columnMetadata", [])
    rows = data.get("rowData", [])
    
    print("=== PACIFIC DRIVE FORMATTING INSPECTION ===")
    if rows:
        header_row = rows[0]
        values = [cell.get("formattedValue") for cell in header_row.get("values", [])]
        print("Header Values:", values)
        
        # Check header cell format
        first_cell_fmt = header_row["values"][0].get("userEnteredFormat", {})
        print("Header Cell Format:", json.dumps(first_cell_fmt, indent=2))
        
        if len(rows) > 1:
            data_cell_fmt = rows[1]["values"][0].get("userEnteredFormat", {})
            print("Data Cell Format:", json.dumps(data_cell_fmt, indent=2))
            
    print("\nColumn Widths:")
    for idx, c in enumerate(col_data[:8]):
        print(f" Col {idx}: width = {c.get('pixelSize')}")

if __name__ == "__main__":
    main()
