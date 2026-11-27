#!/usr/bin/env python3
import os
import sys
import json
import urllib.parse
import requests

CLIENT_SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret.json")
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def complete_auth(code_or_url):
    if "code=" in code_or_url:
        parsed = urllib.parse.urlparse(code_or_url)
        code = urllib.parse.parse_qs(parsed.query).get("code", [code_or_url])[0]
    else:
        code = code_or_url.strip()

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
        token_data["client_id"] = secret_data["client_id"]
        token_data["client_secret"] = secret_data["client_secret"]
        token_data["token_uri"] = secret_data["token_uri"]
        if "access_token" in token_data:
            token_data["token"] = token_data["access_token"]
        with open(TOKEN_FILE, "w") as tf:
            json.dump(token_data, tf, indent=2)
        print(f"SUCCESS: Authorization complete! Token saved to {TOKEN_FILE}")
        return True
    else:
        print(f"ERROR ({resp.status_code}): {resp.text}")
        return False

if __name__ == "__main__":
    if len(sys.argv) > 1:
        complete_auth(sys.argv[1])
    else:
        print("Usage: python3 complete_auth.py <redirect_url_or_code>")
