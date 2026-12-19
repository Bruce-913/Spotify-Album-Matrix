"""One-time login for ONE Spotify user (PKCE flow, no client secret needed).

Run this on a computer with a browser, then copy the token file to that
user's device:

    python auth.py --out token.json          # you
    python auth.py --out token_friend1.json  # a friend (they sign in in the browser)
"""
import argparse
import base64
import hashlib
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from dotenv import load_dotenv

from spotify_client import TOKEN_URL, save_token_file

SCOPES = "user-read-currently-playing user-read-playback-state"


class Handler(BaseHTTPRequestHandler):
    result = {}

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != Handler.expected_path:
            self.send_response(404)
            self.end_headers()
            return
        Handler.result = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"All set. You can close this tab and go back to the terminal.")

    def log_message(self, *args):
        pass


def main():
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="token.json")
    args = ap.parse_args()

    client_id = os.environ["SPOTIFY_CLIENT_ID"]
    redirect_uri = os.environ.get("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback")
    u = urlparse(redirect_uri)
    Handler.expected_path = u.path

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)

    url = "https://accounts.spotify.com/authorize?" + urlencode({
        "response_type": "code",
        "client_id": client_id,
        "scope": SCOPES,
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    })
    print("Opening your browser. If it doesn't open, paste this URL:\n" + url + "\n")
    webbrowser.open(url)

    server = HTTPServer((u.hostname, u.port), Handler)
    while "code" not in Handler.result and "error" not in Handler.result:
        server.handle_request()
    res = Handler.result
    if "error" in res:
        raise SystemExit(f"Spotify returned an error: {res['error']}")
    if res.get("state") != state:
        raise SystemExit("State mismatch, aborting.")

    r = requests.post(TOKEN_URL, data={
        "grant_type": "authorization_code",
        "code": res["code"],
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": verifier,
    }, timeout=10)
    if not r.ok:
        raise SystemExit(f"Token exchange failed ({r.status_code}): {r.text}")
    t = r.json()
    save_token_file(args.out, {
        "access_token": t["access_token"],
        "refresh_token": t["refresh_token"],
        "expires_at": time.time() + t.get("expires_in", 3600) - 60,
        "authorized_at": time.time(),  # refresh token lifetime counts from here
    })
    print(f"Saved {args.out}. Keep it private, it's like a password.")


if __name__ == "__main__":
    main()