"""Poll Spotify for what's playing. Run one copy per Spotify user/device.

    python nowplaying.py --token token.json
"""
import argparse
import os
import random
import time

from dotenv import load_dotenv

from matrix_art import ArtCache
from spotify_client import (ForbiddenError, QuotaExceeded, ReauthRequired,
                            SpotifyClient, TransientError)

PLAY_INTERVAL = 5     # seconds between checks while a song is playing
PAUSED_INTERVAL = 10  # something is loaded but paused
IDLE_INTERVAL = 20    # nothing playing at all
ERROR_BACKOFF = 30    # after a network/5xx/rate-limit hiccup


def main():
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", default="token.json")
    ap.add_argument("--size", type=int, default=16, help="matrix width/height in pixels")
    args = ap.parse_args()

    client = SpotifyClient(os.environ["SPOTIFY_CLIENT_ID"], args.token)
    art = ArtCache(size=(args.size, args.size))

    days_left = client.days_until_reauth()
    print(f"Refresh token has about {days_left:.0f} days left before you must re-run auth.py")
    if days_left < 14:
        print("WARNING: re-authorize soon.")

    # Random start offset so several devices don't poll in lockstep.
    time.sleep(random.uniform(0, PLAY_INTERVAL))

    last_state = None
    while True:
        try:
            now = client.get_now_playing()
        except QuotaExceeded as e:
            print(f"Quota exceeded. Stopping. Spotify says to wait about {e.retry_after} seconds "
                  "(it can be long). Reduce request volume before restarting.")
            return 1
        except ReauthRequired as e:
            print(f"Re-authorization needed: {e}\nRun: python auth.py --out {args.token}")
            return 1
        except ForbiddenError as e:
            print(e)
            return 1
        except TransientError as e:
            print(f"[temporary problem] {e}. Retrying in {ERROR_BACKOFF}s.")
            time.sleep(ERROR_BACKOFF + random.uniform(0, 5))
            continue

        if now is None:
            delay = IDLE_INTERVAL
            state = "idle"
        elif not now["is_playing"]:
            delay = PAUSED_INTERVAL
            state = ("paused", now["id"])
        else:
            delay = PLAY_INTERVAL
            state = ("playing", now["id"])
            # If the song ends before the next poll, check right after it ends.
            remaining = (now["duration_ms"] - now["progress_ms"]) / 1000
            if 0 < remaining < delay:
                delay = remaining + 0.5

        if state != last_state:  # only print when something changes
            if now is None:
                print("Nothing playing.")
            else:
                img = art.get(now["art_url"])
                art_note = f"art {img.size[0]}x{img.size[1]}" if img else "no art"
                label = "Paused" if not now["is_playing"] else "Now playing"
                print(f"{label}: {now['title']} - {now['artists']} [{art_note}]")
            last_state = state

        time.sleep(delay + random.uniform(0, 0.5))


if __name__ == "__main__":
    raise SystemExit(main())