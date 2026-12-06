#!/opt/homebrew/bin/python3.11
"""
Multi-Channel YouTube OAuth CLI (`scripts/auth_channel.py`)
===========================================================
Authorizes and binds tokens for the 3-channel Silent Archive network:
- `ambience`       -> `token_ambience.json` (refuses main channel ID)
- `mobile`         -> `token_mobile.json`   (refuses main channel ID)
- `main`           -> `token.json`          (enforces main channel ID)
- `main_secondary` -> `token_secondary.json`(enforces main channel ID)
- `main_3`         -> `token_3.json`        (enforces main channel ID)
"""

import argparse
import os
import secrets
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import google_auth_oauthlib.flow
import googleapiclient.discovery

from channel_router import (
    SILENT_ARCHIVE_CHANNEL_ID,
    bind_channel_metadata,
    is_channel_ready_for_upload,
    load_channels_config,
)
from youtube_uploader import save_oauth_token_atomic

SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics-monetary.readonly",
]

CHANNEL_AUTH_SPECS = {
    "ambience": {
        "router_key": "ambience",
        "secret_file": "client_secret.json",
        "token_file": "token_ambience.json",
        "verifier_file": ".oauth_verifier_ambience.txt",
        "default_port": 8084,
        "require_main_id": False,
    },
    "mobile": {
        "router_key": "mobile",
        "secret_file": "client_secret.json",
        "token_file": "token_mobile.json",
        "verifier_file": ".oauth_verifier_mobile.txt",
        "default_port": 8085,
        "require_main_id": False,
    },
    "ambience_secondary": {
        "router_key": "ambience",
        "secret_file": "client_secret_secondary.json",
        "token_file": "token_ambience_secondary.json",
        "verifier_file": ".oauth_verifier_ambience_secondary.txt",
        "default_port": 8086,
        "require_main_id": False,
    },
    "ambience_3": {
        "router_key": "ambience",
        "secret_file": "client_secret_3.json",
        "token_file": "token_ambience_3.json",
        "verifier_file": ".oauth_verifier_ambience_3.txt",
        "default_port": 8087,
        "require_main_id": False,
    },
    "mobile_3": {
        "router_key": "mobile",
        "secret_file": "client_secret_3.json",
        "token_file": "token_mobile_3.json",
        "verifier_file": ".oauth_verifier_mobile_3.txt",
        "default_port": 8090,
        "require_main_id": False,
    },
    "mobile_secondary": {
        "router_key": "mobile",
        "secret_file": "client_secret_secondary.json",
        "token_file": "token_mobile_secondary.json",
        "verifier_file": ".oauth_verifier_mobile_secondary.txt",
        "default_port": 8089,
        "require_main_id": False,
    },
    "main": {
        "router_key": "main",
        "secret_file": "client_secret.json",
        "token_file": "token.json",
        "verifier_file": ".oauth_verifier_primary.txt",
        "default_port": 8080,
        "require_main_id": True,
    },
    "main_secondary": {
        "router_key": "main",
        "secret_file": "client_secret_secondary.json",
        "token_file": "token_secondary.json",
        "verifier_file": ".oauth_verifier_secondary.txt",
        "default_port": 8081,
        "require_main_id": True,
    },
    "main_3": {
        "router_key": "main",
        "secret_file": "client_secret_3.json",
        "token_file": "token_3.json",
        "verifier_file": ".oauth_verifier_3.txt",
        "default_port": 8082,
        "require_main_id": True,
    },
}


def _get_or_create_verifier(verifier_path: str, force_new: bool = False) -> str:
    if not force_new and os.path.exists(verifier_path):
        try:
            with open(verifier_path, "r", encoding="utf-8") as f:
                v = f.read().strip()
            if len(v) >= 43:
                return v
        except Exception:
            pass
    v = secrets.token_urlsafe(50)
    with open(verifier_path, "w", encoding="utf-8") as f:
        f.write(v)
    return v


def _active_listener_url(channel_name: str, port: int):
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
    log_p = os.path.join(BASE_DIR, "logs", f"auth_{channel_name}_{int(port)}.log")
    if not os.path.exists(log_p):
        return None
    try:
        with open(log_p, "r", encoding="utf-8", errors="ignore") as f:
            for ln in reversed(f.readlines()):
                s = ln.strip()
                if s.startswith("https://accounts.google.com/"):
                    return s
    except Exception:
        pass
    return None


def print_status() -> int:
    from channel_router import get_token_primary_owner
    from quota_ledger import QuotaLedger

    cfg = load_channels_config()
    channels = cfg.get("channels") or {}
    ledger = QuotaLedger()
    print("=== SILENT ARCHIVE MULTI-CHANNEL AUTH & 3-PROJECT QUOTA STATUS ===")
    for k in ("main", "ambience", "mobile"):
        ent = channels.get(k) or {}
        ready, reason = is_channel_ready_for_upload(k)
        toks = []
        for t in ent.get("tokens") or []:
            exists = os.path.exists(os.path.join(BASE_DIR, t))
            if exists:
                owner = get_token_primary_owner(t, base_dir=BASE_DIR) or "?"
                role = "PRIMARY" if owner == k else f"spillover:{owner}"
                rem = ledger.data.get("tokens", {}).get(t, {}).get("remaining", 10000)
                toks.append(f"{t}({role},{rem}u)")
            else:
                toks.append(f"{t}:missing")
        print(
            f"  [{k}] name={ent.get('name')!r} | channel_id={ent.get('channel_id') or 'UNBOUND'} "
            f"| ready={ready} ({reason}) | tokens=[{', '.join(toks)}]"
        )
    return 0


def _verify_and_save_channel_creds(channel_arg: str, spec: dict, creds, auto_customize: bool = False) -> dict:
    yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    res = yt.channels().list(mine=True, part="id,snippet").execute()
    items = res.get("items") or []
    if not items:
        raise RuntimeError("No YouTube channel found for the authorized Google account!")

    ch_id = items[0]["id"]
    ch_title = items[0]["snippet"]["title"]

    if spec["require_main_id"]:
        if ch_id != SILENT_ARCHIVE_CHANNEL_ID:
            raise RuntimeError(
                f"SAFETY LOCK REJECTED '{channel_arg}': Authenticated '{ch_title}' ({ch_id}), "
                f"expected '{SILENT_ARCHIVE_CHANNEL_ID}'."
            )
    else:
        if ch_id == SILENT_ARCHIVE_CHANNEL_ID:
            raise RuntimeError(
                f"SAFETY LOCK REJECTED '{channel_arg}': You selected 'The Silent Game Archive' ({ch_id}). "
                f"Please pick the new '{channel_arg}' brand channel instead!"
            )

    existing_cfg = (load_channels_config().get("channels") or {}).get(spec["router_key"]) or {}
    expected_cid = existing_cfg.get("channel_id")
    if expected_cid and ch_id != expected_cid:
        raise RuntimeError(
            f"SAFETY LOCK REJECTED '{channel_arg}': Authenticated '{ch_title}' ({ch_id}), "
            f"expected bound '{spec['router_key']}' channel '{existing_cfg.get('name')}' ({expected_cid})."
        )

    tok_path = os.path.join(BASE_DIR, spec["token_file"])
    if not save_oauth_token_atomic(tok_path, creds):
        raise RuntimeError(f"Failed saving token atomically to {spec['token_file']}")

    bind_channel_metadata(
        spec["router_key"],
        ch_id,
        ch_title,
        token_filename=spec["token_file"],
    )
    print(f"✅ AUTHORIZED & BOUND [{channel_arg}] -> '{ch_title}' ({ch_id}) -> {spec['token_file']}", flush=True)

    cust_res = None
    if auto_customize and not spec["require_main_id"]:
        try:
            from scripts.customize_channels import apply_channel_customization
            cust_res = apply_channel_customization(spec["router_key"])
            print(f"🎨 CUSTOMIZATION APPLIED [{spec['router_key']}]: {cust_res}", flush=True)
        except Exception as ce:
            print(f"⚠️ Auto-customization notice for {spec['router_key']}: {ce}", flush=True)

    return {"channel_key": spec["router_key"], "channel_id": ch_id, "name": ch_title, "token_file": spec["token_file"], "customization": cust_res}


def resolve_secret_path_for_channel(channel_arg: str, override_secret: str = None) -> str:
    """Resolves OAuth client secret path: explicit override -> per-channel client_secret_<ch>.json -> spec/shared fallback."""
    if override_secret:
        p = override_secret if os.path.isabs(override_secret) else os.path.join(BASE_DIR, override_secret)
        return p
    spec = CHANNEL_AUTH_SPECS[channel_arg]
    per_channel = os.path.join(BASE_DIR, f"client_secret_{channel_arg}.json")
    if os.path.exists(per_channel):
        return per_channel
    spec_path = os.path.join(BASE_DIR, spec["secret_file"])
    if os.path.exists(spec_path):
        return spec_path
    return os.path.join(BASE_DIR, "client_secret.json")


def main():
    parser = argparse.ArgumentParser(description="Multi-Channel OAuth setup & status tool")
    parser.add_argument("--channel", choices=sorted(CHANNEL_AUTH_SPECS.keys()))
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--listen", action="store_true", help="Listen on localhost:<port> without opening browser and print auth URL")
    parser.add_argument("--get-url", action="store_true", help="Print the auth URL (or active listener URL) and exit")
    parser.add_argument("--url", help="Exchange an explicit redirect URL")
    parser.add_argument("--code", help="Exchange an explicit authorization code")
    parser.add_argument("--client-secret", help="Explicit OAuth client_secret_*.json path for independent GCP quota isolation")
    parser.add_argument("--auto-customize", action="store_true", help="Apply channel banner/description/keywords right after authorization")
    parser.add_argument("--new-verifier", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()

    if args.status or not args.channel:
        sys.exit(print_status())

    spec = CHANNEL_AUTH_SPECS[args.channel]
    port = int(args.port or spec["default_port"])
    secret_path = resolve_secret_path_for_channel(args.channel, override_secret=args.client_secret)
    if not os.path.exists(secret_path):
        print(f"Error: client secret file missing: {secret_path}", flush=True)
        sys.exit(1)

    flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(secret_path, SCOPES)
    flow.redirect_uri = f"http://localhost:{port}/"
    verifier_path = os.path.join(BASE_DIR, spec["verifier_file"])
    flow.code_verifier = _get_or_create_verifier(verifier_path, force_new=args.new_verifier)

    if args.get_url:
        live = None if args.new_verifier else _active_listener_url(args.channel, port)
        if live:
            print(live, flush=True)
        else:
            auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")
            print(auth_url, flush=True)
        return

    if args.url:
        flow.fetch_token(authorization_response=args.url)
        _verify_and_save_channel_creds(args.channel, spec, flow.credentials, auto_customize=args.auto_customize)
        return

    if args.code:
        flow.fetch_token(code=args.code)
        _verify_and_save_channel_creds(args.channel, spec, flow.credentials, auto_customize=args.auto_customize)
        return

    if not args.listen:
        creds = flow.run_local_server(port=port, prompt="consent", access_type="offline")
        _verify_and_save_channel_creds(args.channel, spec, creds, auto_customize=args.auto_customize)
        return

    auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")
    print("=" * 70, flush=True)
    print(f"CHANNEL AUTH LISTENER: {args.channel} -> http://localhost:{port}/", flush=True)
    print(auth_url, flush=True)
    print("=" * 70, flush=True)

    captured = {"url": None}
    chan_label = args.channel

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if "code=" in self.path or "error=" in self.path:
                captured["url"] = f"http://localhost:{port}{self.path}"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                html = (
                    "<html><body style='font-family:sans-serif;background:#111;color:#F4F1EA;padding:40px;text-align:center;'>"
                    f"<h2>✅ Authorization Received for '{chan_label}'</h2>"
                    "<p>Binding channel ID, saving token, and syncing branding... You can close this tab.</p>"
                    "</body></html>"
                )
                self.wfile.write(html.encode("utf-8"))
            else:
                self.send_response(204)
                self.end_headers()

        def log_message(self, format, *args):
            return

    HTTPServer.allow_reuse_address = True
    httpd = HTTPServer(("127.0.0.1", port), CallbackHandler)
    try:
        while captured["url"] is None:
            httpd.handle_request()
    finally:
        httpd.server_close()

    flow.fetch_token(authorization_response=captured["url"])
    _verify_and_save_channel_creds(args.channel, spec, flow.credentials, auto_customize=args.auto_customize)


if __name__ == "__main__":
    main()
