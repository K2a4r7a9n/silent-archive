#!/usr/bin/env python3
import os
import json
import requests
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler

CLIENT_SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret.json")
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

class OAuthCallbackHandler(BaseHTTPRequestHandler):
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
                    "redirect_uri": "http://localhost:8080/"
                }
                
                resp = requests.post(secret_data["token_uri"], data=payload)
                if resp.status_code == 200:
                    token_data = resp.json()
                    with open(TOKEN_FILE, "w") as tf:
                        json.dump(token_data, tf, indent=2)
                    print("\n[SUCCESS] token.json updated with full YouTube scopes!")
                    
                    self.send_response(200)
                    self.send_header("Content-type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body><h1 style='color:green;'>Authentication Successful!</h1><p>YouTube full write permissions granted. You can close this browser tab.</p></body></html>")
                    return
                else:
                    print(f"Token exchange error: {resp.text}")
            except Exception as e:
                print(f"Callback processing error: {e}")
                
        self.send_response(400)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html><body><h1 style='color:red;'>Authentication Failed</h1><p>Please try again.</p></body></html>")

def run_server(port=8080):
    server_address = ('', port)
    httpd = HTTPServer(server_address, OAuthCallbackHandler)
    print(f"OAuth Callback Listener active on http://localhost:{port}/")
    httpd.handle_request() # Process one auth request

if __name__ == "__main__":
    run_server()
