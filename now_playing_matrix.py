"""Show what a Spotify account is playing on the LED matrix. Run one copy per Pi.

    sudo venv/bin/python nowplaying.py --token token.json

Two threads:
  - poller thread: talks to Spotify, downloads/shrinks album art, updates shared state
  - display (main) thread: draws the album art and reacts to state changes
so slow network calls never freeze the scrolling.
"""
import argparse
import os
import random
import signal
import threading
import time

from dotenv import load_dotenv
from PIL import Image, ImageEnhance

from matrix_art import ArtCache
from LED_matrix import HEIGHT, WIDTH, Matrix
from spotify_client import (ForbiddenError, QuotaExceeded, ReauthRequired,
                            SpotifyClient, TransientError)

PLAY_INTERVAL = 5     # seconds between checks while a song is playing
PAUSED_INTERVAL = 10  # something is loaded but paused
IDLE_INTERVAL = 20    # nothing playing at all
ERROR_BACKOFF = 30    # after a network/5xx/rate-limit hiccup
PAUSED_DIM = 0.3      # album art brightness multiplier while paused


class Shared:
    """State handed from the poller thread to the display thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self.version = 0  # bumps on every change; the display uses it to interrupt itself
        self._s = {"mode": "idle", "text": "", "art": None, "message": ""}

    def update(self, **kw):
        with self._lock:
            self._s.update(kw)
            self.version += 1

    def snapshot(self):
        with self._lock:
            return dict(self._s), self.version


# ---------------------------------------------------------------- poller
def poll_loop(client, art, shared, stop):
    if stop.wait(random.uniform(0, PLAY_INTERVAL)):  # random offset: Pis don't poll in lockstep
        return
    last_key = None
    while not stop.is_set():
        try:
            now = client.get_now_playing()
        except QuotaExceeded as e:
            print(f"Quota exceeded; stopping polling. Spotify says wait ~{e.retry_after}s (can be long).")
            shared.update(mode="error", message="Spotify limit reached")
            return
        except ReauthRequired as e:
            print(f"Re-authorization needed: {e}\nRun auth.py on your laptop and copy the new token file here.")
            shared.update(mode="error", message="Reconnect Spotify")
            return
        except ForbiddenError as e:
            print(e)
            shared.update(mode="error", message="No Spotify access")
            return
        except TransientError as e:
            print(f"[temporary problem] {e}. Retrying in {ERROR_BACKOFF}s (display keeps its last state).")
            stop.wait(ERROR_BACKOFF + random.uniform(0, 5))
            continue

        if now is None:
            delay = IDLE_INTERVAL
            key = ("idle", None)
            if key != last_key:
                print("Nothing playing.")
                shared.update(mode="idle", text="", art=None)
        else:
            playing = now["is_playing"]
            key = ("playing" if playing else "paused", now["id"])
            if key != last_key:
                img = art.get(now["art_url"])  # network call, but not on the display thread
                text = now["title"] + (f" - {now['artists']}" if now["artists"] else "")
                shared.update(mode=key[0], text=text, art=img)
                print(f"{'Now playing' if playing else 'Paused'}: {text}")
            if playing:
                delay = PLAY_INTERVAL
                remaining = (now["duration_ms"] - now["progress_ms"]) / 1000
                if 0 < remaining < delay:  # song ends before the next poll: check just after it ends
                    delay = remaining + 0.5
            else:
                delay = PAUSED_INTERVAL
        last_key = key
        stop.wait(delay + random.uniform(0, 0.5))


# ---------------------------------------------------------------- display
def sleep_until_change(seconds, shared, version, stop):
    """Sleep up to `seconds`, but wake early if the state changed. True if interrupted."""
    end = time.time() + seconds
    while time.time() < end:
        if stop.is_set() or shared.version != version:
            return True
        time.sleep(0.1)
    return False


def display_loop(mx, shared, stop):
    blank = Image.new("RGB", (WIDTH, HEIGHT), (20, 20, 20))
    while not stop.is_set():
        s, ver = shared.snapshot()

        def changed():
            return stop.is_set() or shared.version != ver

        mode = s["mode"]
        if mode == "idle":
            mx.clear()
            sleep_until_change(1.0, shared, ver, stop)
        elif mode == "paused":
            img = s["art"] or blank
            mx.show_image(ImageEnhance.Brightness(img).enhance(PAUSED_DIM))
            sleep_until_change(1.0, shared, ver, stop)
        elif mode == "playing":
            # Album art stays up the whole time; a track change wakes us immediately.
            mx.show_image(s["art"] or blank)
            sleep_until_change(2.0, shared, ver, stop)
        elif mode == "error":
            # Amber scrolling message so a friend knows to message you.
            mx.scroll_text(s["message"], (255, 160, 0), (25, 10, 0), should_stop=changed)
            sleep_until_change(3.0, shared, ver, stop)
        else:
            sleep_until_change(1.0, shared, ver, stop)


# ---------------------------------------------------------------- main
def main():
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", default="token.json")
    args = ap.parse_args()

    try:
        client = SpotifyClient(os.environ["SPOTIFY_CLIENT_ID"], args.token)
    except ReauthRequired as e:
        print(e)
        return 1

    days_left = client.days_until_reauth()
    print(f"Refresh token has about {days_left:.0f} days left before you must re-run auth.py")
    if days_left < 14:
        print("WARNING: re-authorize soon.")

    mx = Matrix()
    art = ArtCache(size=(WIDTH, HEIGHT))
    shared = Shared()
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())  # systemd stop

    threading.Thread(target=poll_loop, args=(client, art, shared, stop), daemon=True).start()
    try:
        display_loop(mx, shared, stop)
    finally:
        stop.set()
        mx.clear()  # leave the panel dark on exit
    return 0


if __name__ == "__main__":
    raise SystemExit(main())