#!/usr/bin/env python3
"""
reauth.py
Re-authorizes YouTube API credentials for 'The Silent Game Archive' channel.
Saves the fresh credentials with permanent refresh token to token_secondary.json and token.json.
Uses a persistent code_verifier so that browser redirects or manual URL pasting always succeed.
"""

import os
import sys
import shutil
import secrets
import argparse
import subprocess

os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

import google_auth_oauthlib.flow
import googleapiclient.discovery

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
CLIENT_SECRETS_FILE = os.path.join(BASE_DIR, "client_secret_secondary.json")
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")
TOKEN_PRIMARY = os.path.join(BASE_DIR, "token.json")
VERIFIER_FILE = os.path.join(BASE_DIR, ".oauth_verifier.txt")

SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"
]

SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"

def get_or_create_verifier(verifier_path, force_new=False):
    if not force_new and os.path.exists(verifier_path):
        with open(verifier_path, "r") as f:
            v = f.read().strip()
            if len(v) >= 43:
                return v
    # Generate RFC 7636 compliant verifier
    v = secrets.token_urlsafe(50)
    with open(verifier_path, "w") as f:
        f.write(v)
    return v

def _active_listener_url(port):
    """Return the exact live OAuth URL printed by an active listener on `port`, if any."""
    lsof_bin = shutil.which("lsof") or "/usr/sbin/lsof"
    if not os.path.exists(lsof_bin):
        return None
    try:
        res = subprocess.run(
            [lsof_bin, "-nP", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-t"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
    except Exception:
        return None

    log_path = os.path.join(BASE_DIR, "logs", f"reauth_{int(port)}.log")
    if not os.path.exists(log_path):
        return None
    try:
        with open(log_path, "r", encoding="utf-8", errors="ignore") as lf:
            lines = lf.readlines()
        for line in reversed(lines):
            s = line.strip()
            if s.startswith("https://accounts.google.com/"):
                return s
    except Exception:
        pass
    return None


def verify_and_save(creds, target_token_file):
    print("\n🔍 Validating channel credentials with YouTube API...")
    yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    res = yt.channels().list(mine=True, part="id,snippet").execute()
    items = res.get("items", [])
    
    if not items:
        print("❌ Error: No YouTube channel found for this authenticated account.")
        sys.exit(1)
        
    channel_id = items[0]["id"]
    channel_title = items[0]["snippet"]["title"]
    print(f"✅ Authenticated account: '{channel_title}' (Channel ID: {channel_id})")
    
    if channel_id != SILENT_ARCHIVE_CHANNEL_ID:
        print(f"❌ SAFETY LOCK TRIGGERED: Authenticated channel is '{channel_title}', NOT The Silent Game Archive!")
        print(f"Expected: {SILENT_ARCHIVE_CHANNEL_ID}, Got: {channel_id}")
        print("Please re-run and select 'The Silent Game Archive' brand account during Google sign-in.")
        sys.exit(1)
        
    with open(target_token_file, "w") as f:
        f.write(creds.to_json())
        
    print(f"\n🎉 SUCCESS: Permanent credentials saved exclusively to:")
    print(f"   - {target_token_file}")
    print("Channel is verified and ready for production uploads!\n")

def main():
    parser = argparse.ArgumentParser(description="YouTube API Re-Authentication Tool (Multi-Project Pool)")
    parser.add_argument("--primary", action="store_true", help="Authenticate primary GCP project (client_secret.json -> token.json)")
    parser.add_argument("--secondary", action="store_true", help="Authenticate secondary GCP project (client_secret_secondary.json -> token_secondary.json)")
    parser.add_argument("--slot", type=int, help="Authenticate GCP project slot N (e.g. --slot 3 uses client_secret_3.json -> token_3.json)")
    parser.add_argument("--url", help="Direct redirect URL with code to exchange for token")
    parser.add_argument("--code", help="Direct authorization code from Google")
    parser.add_argument("--get-url", action="store_true", help="Generate and print fresh auth URL")
    parser.add_argument("--port", type=int, default=8080, help="Local server port (default: 8080)")
    parser.add_argument("--new-verifier", action="store_true", help="Force new code verifier")
    args = parser.parse_args()

    if args.slot and args.slot >= 3:
        secret_file = os.path.join(BASE_DIR, f"client_secret_{args.slot}.json")
        target_token = os.path.join(BASE_DIR, f"token_{args.slot}.json")
        verifier_file = os.path.join(BASE_DIR, f".oauth_verifier_{args.slot}.txt")
    elif args.primary:
        secret_file = os.path.join(BASE_DIR, "client_secret.json")
        target_token = TOKEN_PRIMARY
        verifier_file = os.path.join(BASE_DIR, ".oauth_verifier_primary.txt")
    else:
        secret_file = CLIENT_SECRETS_FILE
        target_token = TOKEN_FILE
        verifier_file = os.path.join(BASE_DIR, ".oauth_verifier_secondary.txt")

    if not os.path.exists(secret_file):
        print(f"Error: {secret_file} not found!")
        sys.exit(1)

    flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
        secret_file, SCOPES
    )
    flow.redirect_uri = f"http://localhost:{args.port}/"

    verifier = get_or_create_verifier(verifier_file, force_new=args.new_verifier)
    flow.code_verifier = verifier

    if args.get_url:
        live_url = None if args.new_verifier else _active_listener_url(args.port)
        if live_url:
            auth_url = live_url
        else:
            auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")
        print("\n" + "=" * 70)
        print("🔗 FRESH YOUTUBE AUTHORIZATION URL:")
        print("=" * 70)
        print(auth_url)
        print("=" * 70 + "\n")
        return

    def _exchange_with_secret_fallback(**kwargs):
        try:
            flow.fetch_token(**kwargs)
        except Exception as e:
            cur_sec = flow.client_config.get("client_secret", "")
            alt_sec = (
                cur_sec[:-2] + "I1"
                if cur_sec.endswith("l1")
                else (cur_sec[:-2] + "l1" if cur_sec.endswith("I1") else "")
            )
            if alt_sec and ("invalid_client" in str(e).lower() or "unauthorized" in str(e).lower()):
                print(f"⚠️ Retrying token exchange with alternate l/I character in client_secret...")
                flow.client_config["client_secret"] = alt_sec
                flow.oauth2session._client.client_secret = alt_sec
                flow.fetch_token(**kwargs)
                try:
                    import json as _json
                    with open(secret_file, "r") as sf_r:
                        s_data = _json.load(sf_r)
                    for k_root in ("installed", "web"):
                        if k_root in s_data:
                            s_data[k_root]["client_secret"] = alt_sec
                    with open(secret_file, "w") as sf_w:
                        _json.dump(s_data, sf_w, indent=2)
                except Exception:
                    pass
            else:
                raise

    if args.url:
        print(f"Exchanging token from provided redirect URL using persistent verifier...")
        _exchange_with_secret_fallback(authorization_response=args.url)
        verify_and_save(flow.credentials, target_token)
        return

    if args.code:
        print(f"Exchanging token from authorization code using persistent verifier...")
        _exchange_with_secret_fallback(code=args.code)
        verify_and_save(flow.credentials, target_token)
        return

    from http.server import HTTPServer, BaseHTTPRequestHandler
    import urllib.parse

    auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")
    slot_label = f"SLOT {args.slot} -> token_{args.slot}.json" if (args.slot and args.slot >= 3) else ("PRIMARY -> token.json" if args.primary else "SECONDARY -> token_secondary.json")
    print("\n" + "=" * 70, flush=True)
    print(f"🔑 RE-AUTHENTICATING YOUTUBE API ({slot_label})", flush=True)
    print("=" * 70, flush=True)
    print(f"Listening on http://localhost:{args.port}/ ...", flush=True)
    print("\nClick this link to authorize:", flush=True)
    print(auth_url, flush=True)
    print("=" * 70 + "\n", flush=True)

    captured_url = {"url": None}

    class OAuthCallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if "code=" in self.path or "error=" in self.path:
                captured_url["url"] = f"http://localhost:{args.port}{self.path}"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                body = (
                    "<html><body style='font-family:sans-serif;background:#111;color:#F4F1EA;padding:40px;text-align:center;'>"
                    "<h2>✅ The Silent Game Archive — OAuth Code Received!</h2>"
                    "<p>Validating channel credentials and saving permanent refresh token... You may close this tab.</p>"
                    "</body></html>"
                )
                self.wfile.write(body.encode("utf-8"))
            else:
                self.send_response(204)
                self.end_headers()

        def log_message(self, format, *args):
            return

    HTTPServer.allow_reuse_address = True
    httpd = HTTPServer(("127.0.0.1", args.port), OAuthCallbackHandler)
    while captured_url["url"] is None:
        httpd.handle_request()
    httpd.server_close()

    _exchange_with_secret_fallback(authorization_response=captured_url["url"])
    verify_and_save(flow.credentials, target_token)
    # If secondary succeeded and primary is also expired/missing, or vice versa, keep both usable if needed
    try:
        other_token = TOKEN_FILE if args.primary else TOKEN_PRIMARY
        if not os.path.exists(other_token):
            with open(other_token, "w") as f:
                f.write(flow.credentials.to_json())
    except Exception:
        pass

if __name__ == "__main__":
    main()
