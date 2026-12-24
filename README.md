# Spotify-Album-Matrix
A project made to access user data to show album cover art on a LED matrix. 



init requirements/dependencies
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

## How it works
 
```
spotify_authentication.py (laptop, once per person) -> token.json -> Pi
Pi: spotify_listening_data.py -> Spotify API (poll) -> matrix_art.py (resize) -> LED_matrix.py -> LEDs
```
 
- `spotify_authentication.py` runs on a computer **with a browser**, once per Spotify user. It uses the PKCE flow, so **no Client Secret is needed anywhere**. It saves a token file.
- Every Pi runs identical code. The only per-person difference is that Pi's `token.json`.
- The Pi refreshes its own access token and rewrites `token.json` as it goes. Never overwrite it with an old copy.

Notes on Spotify's current rules (check the docs, they change):
- Development Mode: Premium for the owner, 5 authorized users per Client ID, up to 25 apps per developer account.
- Request quota is shared across all apps on the developer account. The limits are not published.
- Refresh tokens expire about 6 months after authorization, and refreshing does not extend that.

## Software setup
 
### Laptop (to log people in)
 
```
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python auth.py --out token_<name>.json
```
 
When logging in a friend, use a private/incognito window or log out of Spotify first, otherwise it authorizes whoever the browser is already signed in as. Their email must already be on the allowlist.

## Hardware Used
 
Parts: Raspberry Pi 3 B+ with its own USB supply, BTF-Lighting 16x16 WS2812B matrix, separate 5V 6A LED power supply, 2 F-M Dupont wires, a way to join the supply to the panel's power wires. Also 2 F-M dupont wires acting as on/off(or pause album).

### Wiring
 
| From | To |
|---|---|
| Pi pin 12 (GPIO18) | Panel female plug, **green** wire (data in) |
| Pi pin 14 (GND) | Panel female plug, **white** wire (ground) |
| LED supply 5V (+) | Panel separate **red** power wire |
| LED supply GND (-) | Panel separate **black** power wire |
| Female plug **red** (5V) | **Leave unconnected** |
| Male plug (DOUT, 5V, GND) | **Leave unconnected** (it is the chain output) |
| Pi pin 9 (GND) | Panel female plug, **black** wire (ground) |
| Pi pin 11 (GPIO18) | Panel female plug, **green/blue** wire (data in) |
 
- Verify each wire against the small printed labels next to the panel's solder pads. Red/white/green is the usual convention, not a guarantee.
- **Never connect any 5V wire between the panel and the Pi.** They have separate supplies.
- The Pi and the panel must share a ground (the white wire provides it).
- Connect ground first. Wire everything with power off. Don't plug or unplug the data wire while the LED supply is on.
- Check the pins against pinout.xyz before powering on. Pin 12 = GPIO18, pin 14 = Ground.
- Keep the data wire short (under about 15-20 cm).
- Use thick wire for panel power. The data wire can be thin.
Note: no level shifter, resistor, or capacitors used so flickering, wrong colors , goofy things might occur :|

### Power and Brightness
- 256 LEDs can draw roughly 15A at full white. The 6A supply is protected by capping `BRIGHTNESS` in `matrix.py` (currently 40 of 255). Stay at or below about 80.
- If the far side of the panel looks dim or yellow at high brightness, lower the brightness.

### Matrix layout
 
Panels differ in how the LED chain snakes. If the picture is mirrored, flipped, or scrambled, run `sudo venv/bin/python matrix_test.py corners` and adjust `COLUMN_MAJOR`, `SERPENTINE`, `FLIP_X`, `FLIP_Y` in `matrix.py` until red is top-left, green top-right, blue bottom-left, white bottom-right. If colors are swapped, change `COLOR_ORDER`.

## Behavior to know about
 
- **Polling:** every 5s while playing, 10s paused, 20s idle, with random jitter and a random start offset so several Pis don't poll in lockstep. It also wakes up right after a song ends.
- **429 handling:** a plain rate limit waits for `Retry-After` and retries a few times. `QUOTA_EXCEEDED` stops the program (no auto-retry), because the quota is shared by all devices.
- **403:** user not on the allowlist, owner's Premium lapsed, or a missing scope.
- **Re-authorization:** when the refresh token dies, the token file is deleted and the program exits telling you to run `auth.py` again. The startup message shows days left. Re-authorize about every 5 months.
- **Ads and podcasts:** may come back with no track data, shown as "Unknown".
- **Art cache:** in memory only (last 50), nothing is written to the SD card.
- The built-in font has no accents or non-Latin characters; those titles show boxes.

## TODO / ideas

- Idle screen (clock or blank) when nothing is playing.
- `systemd` service running as root (the LED library needs it) with restart on failure.
- A visible "needs reconnect" pattern when the token expires, so a friend knows to message me.
- Remote access (e.g. Tailscale) to swap token files without visiting.
- Optional "connect Spotify" web flow instead of token files (needs HTTPS hosting and the standard Authorization Code flow with a server-held secret).

