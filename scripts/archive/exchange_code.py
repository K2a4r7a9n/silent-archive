#!/usr/bin/env python3
import os
import json
import requests

CLIENT_SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret.json")
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def main():
    code = "4/0ATsMZqAvXJPLUtGy_xXU77NEduFkFWggVtatGeB42n6j01eQTvD6V6na9mPjqLVSRHh2vg"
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
    print("Response status:", resp.status_code)
    print("Response text:", resp.text)
    if resp.status_code == 200:
        token_data = resp.json()
        with open(TOKEN_FILE, "w") as tf:
            json.dump(token_data, tf, indent=2)
        print(f"SUCCESS! token.json updated at {TOKEN_FILE}")

if __name__ == "__main__":
    main()
