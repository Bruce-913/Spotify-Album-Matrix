"""Minimal Spotify client: token storage/refresh + currently-playing, with
the error handling Spotify's docs ask for (401 refresh-once, 429 reasons,
invalid_grant -> re-authorize)."""
import json
import os
import time

import requests

TOKEN_URL = "https://accounts.spotify.com/api/token"
NOW_PLAYING_URL = "https://api.spotify.com/v1/me/player/currently-playing"
REFRESH_LIFETIME_DAYS = 180  # refresh tokens last 6 months from authorization


class ReauthRequired(Exception):
    """Refresh token is dead. Run auth.py again for this user."""


class QuotaExceeded(Exception):
    """429 with reason QUOTA_EXCEEDED. Stop calling; do not auto-retry."""

    def __init__(self, retry_after):
        super().__init__("Spotify quota exceeded")
        self.retry_after = retry_after


class ForbiddenError(Exception):
    """403: allowlist, owner Premium, or missing scope."""


class TransientError(Exception):
    """Network error, timeout, 5xx, or plain rate limit. Safe to try later."""


def save_token_file(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)  # atomic, so a crash never leaves a half-written file


class SpotifyClient:
    def __init__(self, client_id, token_path):
        self.client_id = client_id
        self.token_path = token_path
        try:
            with open(token_path) as f:
                self.tok = json.load(f)
        except FileNotFoundError:
            raise ReauthRequired(f"{token_path} not found. Run auth.py first.")

    # ---- tokens -------------------------------------------------------
    def days_until_reauth(self):
        age = (time.time() - self.tok.get("authorized_at", time.time())) / 86400
        return REFRESH_LIFETIME_DAYS - age

    def _refresh(self):
        try:
            r = requests.post(
                TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self.tok["refresh_token"],
                    "client_id": self.client_id,
                },
                timeout=10,
            )
        except requests.RequestException as e:
            raise TransientError(f"token endpoint unreachable: {e}")

        # Network trouble / 429 / 5xx: the refresh token may still be fine.
        if r.status_code == 429 or r.status_code >= 500:
            raise TransientError(f"token endpoint returned {r.status_code}")
        if not r.ok:
            # invalid_grant (expired/revoked) or anything else: per the docs,
            # delete stored tokens and send the user through auth again.
            try:
                os.remove(self.token_path)
            except OSError:
                pass
            raise ReauthRequired(f"refresh failed ({r.status_code}): {r.text[:200]}")

        new = r.json()
        self.tok["access_token"] = new["access_token"]
        self.tok["expires_at"] = time.time() + new.get("expires_in", 3600) - 60
        # Spotify may or may not rotate the refresh token; keep the old one if not.
        self.tok["refresh_token"] = new.get("refresh_token") or self.tok["refresh_token"]
        save_token_file(self.token_path, self.tok)

    def _ensure_token(self):
        if time.time() >= self.tok.get("expires_at", 0):
            self._refresh()

    # ---- currently playing --------------------------------------------
    def get_now_playing(self, max_retries=3):
        """Returns None if nothing is active, else a dict (see _parse)."""
        refreshed = False
        attempts = 0
        while True:
            self._ensure_token()
            try:
                r = requests.get(
                    NOW_PLAYING_URL,
                    headers={"Authorization": f"Bearer {self.tok['access_token']}"},
                    timeout=10,
                )
            except requests.RequestException as e:
                raise TransientError(f"network error: {e}")

            if r.status_code == 200:
                return self._parse(r.json())
            if r.status_code == 204:
                return None  # nothing playing

            if r.status_code == 401:
                if refreshed:  # second 401 in a row: stop and re-authorize
                    raise ReauthRequired("access token rejected after refresh")
                self._refresh()
                refreshed = True
                continue

            if r.status_code == 429:
                try:
                    reason = r.json().get("error", {}).get("reason")
                except ValueError:
                    reason = None
                try:
                    retry_after = float(r.headers.get("Retry-After", ""))
                except ValueError:
                    retry_after = None
                if reason == "QUOTA_EXCEEDED":
                    raise QuotaExceeded(retry_after)
                attempts += 1  # plain rate limit: wait and retry a few times
                if attempts > max_retries or (retry_after or 1) > 120:
                    raise TransientError("rate limited, giving up for now")
                time.sleep(retry_after or 1)
                continue

            if r.status_code == 403:
                raise ForbiddenError(
                    "403 from Spotify. Likely causes: this user isn't on the app's "
                    "User Management allowlist, the app owner's Premium lapsed, or "
                    "a scope is missing."
                )
            if r.status_code >= 500:
                raise TransientError(f"Spotify server error {r.status_code}")
            raise TransientError(f"unexpected status {r.status_code}: {r.text[:200]}")

    @staticmethod
    def _parse(data):
        item = data.get("item")
        out = {
            "is_playing": bool(data.get("is_playing")),
            "kind": data.get("currently_playing_type"),
            "progress_ms": data.get("progress_ms") or 0,
            "id": None,
            "title": "Unknown",
            "artists": "",
            "album": "",
            "duration_ms": 0,
            "art_url": None,
        }
        if not item:  # ads, some podcasts, etc. can come back with no item
            return out
        images = (item.get("album") or {}).get("images") or []
        # Smallest image that's at least 64px wide (we only need a tiny one).
        big_enough = [i for i in images if (i.get("width") or 0) >= 64]
        pick = min(big_enough, key=lambda i: i["width"]) if big_enough else (images[0] if images else None)
        out.update(
            id=item.get("id"),
            title=item.get("name", "Unknown"),
            artists=", ".join(a["name"] for a in item.get("artists", [])),
            album=(item.get("album") or {}).get("name", ""),
            duration_ms=item.get("duration_ms") or 0,
            art_url=pick["url"] if pick else None,
        )
        return out