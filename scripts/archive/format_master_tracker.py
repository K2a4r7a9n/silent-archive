#!/usr/bin/env python3
import os
import json
import re
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")
SPREADSHEET_ID = "1LIdQhbzBegJ7Mn1IMnyLvNCitQpfUNHVgWWPcYi9M6M"

def get_services():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    sheets_service = googleapiclient.discovery.build("sheets", "v4", credentials=creds)
    yt_service = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    return sheets_service, yt_service

def color_rgb(hex_str):
    hex_str = hex_str.lstrip('#')
    r = int(hex_str[0:2], 16) / 255.0
    g = int(hex_str[2:4], 16) / 255.0
    b = int(hex_str[4:6], 16) / 255.0
    return {"red": r, "green": g, "blue": b}

def format_all_tabs():
    sheets_service, yt_service = get_services()
    
    meta = sheets_service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID).execute()
    sheet_map = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta.get("sheets", [])}
    
    tab_themes = {
        "Overview Dashboard": "#2D3748",
        "Two-Point Museum": "#1F618D",
        "Click The Button": "#A93226",
        "AFK Journey": "#9B6B1F",
        "Crimson Desert": "#8F4A41"
    }
    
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
    
    border_style = {
        "style": "SOLID",
        "width": 1,
        "color": color_rgb("D1D5DB")
    }
    
    batch_requests = []
    all_rows_for_overview = []
    
    for game_tab, vids in game_videos.items():
        if game_tab not in sheet_map:
            continue
            
        sid = sheet_map[game_tab]
        header_color = color_rgb(tab_themes.get(game_tab, "#2D3748"))
        
        print(f"[FORMATTING GAME TAB] '{game_tab}' (Sheet ID: {sid})...")
        resp = yt_service.videos().list(part="snippet,status", id=",".join(vids)).execute()
        items = resp.get("items", [])
        
        def extract_part(item):
            t = item["snippet"].get("title", "")
            m = re.search(r'Part\s*(\d+)', t, re.IGNORECASE)
            return int(m.group(1)) if m else 999
            
        sorted_items = sorted(items, key=extract_part)
        
        tab_rows = [
            ["Part #", "Publish Date", "Current Video Title", "Full Description", "SEO Tags", "Status", "Video ID", "YouTube Link"]
        ]
        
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
            yt_link = f'=HYPERLINK("https://www.youtube.com/watch?v={vid}", "Watch Video")'
            
            row = [part_num, pub_at, title, desc, tags_str, status_str, vid, yt_link]
            tab_rows.append(row)
            all_rows_for_overview.append([game_tab] + row)
            
        sheets_service.spreadsheets().values().update(
            spreadsheetId=SPREADSHEET_ID,
            range=f"'{game_tab}'!A1",
            valueInputOption="USER_ENTERED",
            body={"values": tab_rows}
        ).execute()
        
        num_rows = len(tab_rows)
        
        # Freeze header row
        batch_requests.append({
            "updateSheetProperties": {
                "properties": {
                    "sheetId": sid,
                    "gridProperties": {"frozenRowCount": 1}
                },
                "fields": "gridProperties.frozenRowCount"
            }
        })
        
        # Header Row Format & Borders
        batch_requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": sid,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": 8
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": header_color,
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                        "textFormat": {
                            "fontFamily": "Montserrat",
                            "fontSize": 11,
                            "bold": True,
                            "foregroundColor": color_rgb("FFFFFF")
                        },
                        "borders": {
                            "top": border_style,
                            "bottom": border_style,
                            "left": border_style,
                            "right": border_style
                        }
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,textFormat,borders)"
            }
        })
        
        # Data Rows Base Format & Borders
        for r_idx in range(1, num_rows):
            bg = color_rgb("F8FAFC") if r_idx % 2 == 0 else color_rgb("FFFFFF")
            batch_requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": sid,
                        "startRowIndex": r_idx,
                        "endRowIndex": r_idx + 1,
                        "startColumnIndex": 0,
                        "endColumnIndex": 8
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": bg,
                            "verticalAlignment": "TOP",
                            "wrapStrategy": "CLIP",
                            "textFormat": {
                                "fontFamily": "Roboto",
                                "fontSize": 10,
                                "foregroundColor": color_rgb("1F2937")
                            },
                            "borders": {
                                "top": border_style,
                                "bottom": border_style,
                                "left": border_style,
                                "right": border_style
                            }
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,verticalAlignment,wrapStrategy,textFormat,borders)"
                }
            })
            
            # Status Badge Column F (Index 5)
            status_val = tab_rows[r_idx][5]
            if status_val == "Published":
                badge_bg = color_rgb("D4EDDA")
                badge_fg = color_rgb("155724")
            elif status_val == "Scheduled":
                badge_bg = color_rgb("D1ECF1")
                badge_fg = color_rgb("0C5460")
            else:
                badge_bg = color_rgb("E2E3E5")
                badge_fg = color_rgb("383D41")
                
            batch_requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": sid,
                        "startRowIndex": r_idx,
                        "endRowIndex": r_idx + 1,
                        "startColumnIndex": 5,
                        "endColumnIndex": 6
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": badge_bg,
                            "horizontalAlignment": "CENTER",
                            "verticalAlignment": "MIDDLE",
                            "textFormat": {
                                "fontFamily": "Roboto",
                                "fontSize": 10,
                                "bold": True,
                                "foregroundColor": badge_fg
                            },
                            "borders": {
                                "top": border_style,
                                "bottom": border_style,
                                "left": border_style,
                                "right": border_style
                            }
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,textFormat,borders)"
                }
            })
            
            # Center alignments for Part #, Publish Date, Video ID, YouTube Link
            for c_idx in [0, 1, 6, 7]:
                batch_requests.append({
                    "repeatCell": {
                        "range": {
                            "sheetId": sid,
                            "startRowIndex": r_idx,
                            "endRowIndex": r_idx + 1,
                            "startColumnIndex": c_idx,
                            "endColumnIndex": c_idx + 1
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "horizontalAlignment": "CENTER",
                                "verticalAlignment": "MIDDLE"
                            }
                        },
                        "fields": "userEnteredFormat(horizontalAlignment,verticalAlignment)"
                    }
                })

        widths = [80, 180, 400, 500, 400, 110, 140, 140]
        for col_idx, w in enumerate(widths):
            batch_requests.append({
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sid,
                        "dimension": "COLUMNS",
                        "startIndex": col_idx,
                        "endIndex": col_idx + 1
                    },
                    "properties": {"pixelSize": w},
                    "fields": "pixelSize"
                }
            })
            
    # Format Overview Dashboard
    if "Overview Dashboard" in sheet_map:
        sid = sheet_map["Overview Dashboard"]
        header_color = color_rgb(tab_themes["Overview Dashboard"])
        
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
        
        num_rows = len(overview_data)
        
        batch_requests.append({
            "updateSheetProperties": {
                "properties": {
                    "sheetId": sid,
                    "gridProperties": {"frozenRowCount": 1}
                },
                "fields": "gridProperties.frozenRowCount"
            }
        })
        
        batch_requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": sid,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": 9
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": header_color,
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                        "textFormat": {
                            "fontFamily": "Montserrat",
                            "fontSize": 11,
                            "bold": True,
                            "foregroundColor": color_rgb("FFFFFF")
                        },
                        "borders": {
                            "top": border_style,
                            "bottom": border_style,
                            "left": border_style,
                            "right": border_style
                        }
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,textFormat,borders)"
            }
        })
        
        for r_idx in range(1, num_rows):
            bg = color_rgb("F8FAFC") if r_idx % 2 == 0 else color_rgb("FFFFFF")
            batch_requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": sid,
                        "startRowIndex": r_idx,
                        "endRowIndex": r_idx + 1,
                        "startColumnIndex": 0,
                        "endColumnIndex": 9
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": bg,
                            "verticalAlignment": "TOP",
                            "wrapStrategy": "CLIP",
                            "textFormat": {
                                "fontFamily": "Roboto",
                                "fontSize": 10,
                                "foregroundColor": color_rgb("1F2937")
                            },
                            "borders": {
                                "top": border_style,
                                "bottom": border_style,
                                "left": border_style,
                                "right": border_style
                            }
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,verticalAlignment,wrapStrategy,textFormat,borders)"
                }
            })
            
            # Status Badge Column G (Index 6)
            status_val = overview_data[r_idx][6]
            if status_val == "Published":
                badge_bg = color_rgb("D4EDDA")
                badge_fg = color_rgb("155724")
            elif status_val == "Scheduled":
                badge_bg = color_rgb("D1ECF1")
                badge_fg = color_rgb("0C5460")
            else:
                badge_bg = color_rgb("E2E3E5")
                badge_fg = color_rgb("383D41")
                
            batch_requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": sid,
                        "startRowIndex": r_idx,
                        "endRowIndex": r_idx + 1,
                        "startColumnIndex": 6,
                        "endColumnIndex": 7
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": badge_bg,
                            "horizontalAlignment": "CENTER",
                            "verticalAlignment": "MIDDLE",
                            "textFormat": {
                                "fontFamily": "Roboto",
                                "fontSize": 10,
                                "bold": True,
                                "foregroundColor": badge_fg
                            },
                            "borders": {
                                "top": border_style,
                                "bottom": border_style,
                                "left": border_style,
                                "right": border_style
                            }
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,textFormat,borders)"
                }
            })
            
            for c_idx in [0, 1, 2, 7, 8]:
                batch_requests.append({
                    "repeatCell": {
                        "range": {
                            "sheetId": sid,
                            "startRowIndex": r_idx,
                            "endRowIndex": r_idx + 1,
                            "startColumnIndex": c_idx,
                            "endColumnIndex": c_idx + 1
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "horizontalAlignment": "CENTER",
                                "verticalAlignment": "MIDDLE"
                            }
                        },
                        "fields": "userEnteredFormat(horizontalAlignment,verticalAlignment)"
                    }
                })

        overview_widths = [160, 80, 180, 400, 500, 400, 110, 140, 140]
        for col_idx, w in enumerate(overview_widths):
            batch_requests.append({
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sid,
                        "dimension": "COLUMNS",
                        "startIndex": col_idx,
                        "endIndex": col_idx + 1
                    },
                    "properties": {"pixelSize": w},
                    "fields": "pixelSize"
                }
            })

    print(f"\n[APPLYING ENHANCED FORMATTING & BORDERS] Batching {len(batch_requests)} formatting rules...")
    # Execute in chunks of 50 to prevent API payload limits
    chunk_size = 50
    for i in range(0, len(batch_requests), chunk_size):
        chunk = batch_requests[i:i + chunk_size]
        sheets_service.spreadsheets().batchUpdate(
            spreadsheetId=SPREADSHEET_ID,
            body={"requests": chunk}
        ).execute()
        
    print("SUCCESS: Master Tracker visual formatting & status badges updated perfectly!")

if __name__ == "__main__":
    format_all_tabs()
