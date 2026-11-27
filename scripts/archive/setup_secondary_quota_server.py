#!/usr/bin/env python3
import os
import json
import requests
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler

CLIENT_SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret_secondary.json")
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token_secondary.json")
PORT = 60062

class SecondaryOAuthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(query)
        code = params.get("code", [None])[0]
        
        if code:
            try:
                with open(CLIENT_SECRETS_FILE) as f:
                    secret_data = json.load(f)["installed"]
                
                payload = {
                    "client_id": secret_data["client_id"],
                    "client_secret": secret_data["client_secret"],
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": f"http://localhost:{PORT}/"
                }
                
                resp = requests.post("https://oauth2.googleapis.com/token", data=payload)
                if resp.status_code == 200:
                    token_data = resp.json()
                    # Include scopes if missing
                    if "scopes" not in token_data:
                        token_data["scopes"] = [
                            "https://www.googleapis.com/auth/youtube",
                            "https://www.googleapis.com/auth/youtube.upload",
                            "https://www.googleapis.com/auth/youtube.readonly",
                            "https://www.googleapis.com/auth/youtube.force-ssl"
                        ]
                    with open(TOKEN_FILE, "w") as tf:
                        json.dump(token_data, tf, indent=2)
                    print(f"\n[SUCCESS] token_secondary.json generated for Project 2 ({secret_data['client_id']})!")
                    
                    self.send_response(200)
                    self.send_header("Content-type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body><h1 style='color:green;'>Secondary API Project Authorized!</h1><p>Fresh 10,000 quota unlocked for The Silent Game Archive. You can close this tab.</p></body></html>")
                    return
                else:
                    print(f"Token exchange error: {resp.text}")
            except Exception as e:
                print(f"Callback processing error: {e}")
                
        self.send_response(400)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html><body><h1 style='color:red;'>Authentication Failed</h1></body></html>")

def get_auth_url():
    with open(CLIENT_SECRETS_FILE) as f:
        data = json.load(f)["installed"]
    scopes = [
        "https://www.googleapis.com/auth/youtube",
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/youtube.force-ssl"
    ]
    params = {
        "client_id": data["client_id"],
        "redirect_uri": f"http://localhost:{PORT}/",
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent"
    }
    return f"https://accounts.google.com/o/oauth2/auth?{urllib.parse.urlencode(params)}"

def main():
    auth_url = get_auth_url()
    print("\n==========================================")
    print("🔓 UNLOCK SECONDARY 10,000 YOUTUBE API QUOTA (Project 2: 544137829141)")
    print("==========================================")
    print("Please open the authorization link in your browser:")
    print(auth_url)
    print("==========================================\n")
    
    server_address = ('', PORT)
    httpd = HTTPServer(server_address, SecondaryOAuthHandler)
    httpd.handle_request()

if __name__ == "__main__":
    main()
