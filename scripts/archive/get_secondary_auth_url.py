#!/usr/bin/env python3
import os
import json
import urllib.parse

CLIENT_SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret_secondary.json")
SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl"
]

def get_secondary_auth_url():
    with open(CLIENT_SECRETS_FILE) as f:
        data = json.load(f)["installed"]
    params = {
        "client_id": data["client_id"],
        "redirect_uri": "http://localhost:60062/",
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": "secondary_project_auth"
    }
    return f"https://accounts.google.com/o/oauth2/auth?{urllib.parse.urlencode(params)}"

if __name__ == "__main__":
    print(get_secondary_auth_url())
