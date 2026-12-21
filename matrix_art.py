"""Download album art, shrink it to matrix size, keep the last N in memory.
Nothing is written to disk, so there's no SD card wear and nothing to clean up."""
from collections import OrderedDict
from io import BytesIO

import requests
from PIL import Image
from light_correction import fix_light

# ---- Dark-cover boost ---------------------------------------------------------
# At very low panel brightness only a few of the brightest shades light up at all, so a dark
# cover turns into a black square. We stretch each cover so its brightest pixels sit near
# TARGET_HI, which spreads the image across the levels the panel CAN show. Hue is preserved
# (all three channels of a pixel are scaled together). The panel's power cap is unaffected.
DARK_BOOST = True
TARGET_HI = 220    # brightest ~2% of pixels get stretched to about this (0-255). Lower = moodier.
MAX_GAIN = 6.0     # never amplify more than this (protects near-black covers from noise)
LIFT = 0.75        # <1 lifts shadows after the stretch (1.0 = no lift)
BLACK_CLIP = 6     # pixels this dark are treated as true black (hides JPEG noise)
PERCENTILE = 0.98


def boost_dark(img):
    px = img.load()
    w, h = img.size
    v = sorted(max(px[x, y]) for y in range(h) for x in range(w))
    hi = v[int(PERCENTILE * (len(v) - 1))]
    if hi < BLACK_CLIP + 2 or hi >= TARGET_HI:  # pure black cover, or already bright enough
        return img
    gain = min(MAX_GAIN, TARGET_HI / hi)
    out = img.copy()
    op = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            v0 = max(r, g, b)
            if v0 <= BLACK_CLIP:
                op[x, y] = (0, 0, 0)
                continue
            v1 = min(255.0, v0 * gain)
            v2 = 255.0 * (v1 / 255.0) ** LIFT
            f = v2 / v0
            op[x, y] = (min(255, int(r * f + 0.5)), min(255, int(g * f + 0.5)), min(255, int(b * f + 0.5)))
    return out


class ArtCache:
    def __init__(self, size=(16, 16), max_items=50):
        self.size = size
        self.max_items = max_items
        self._cache = OrderedDict()

    def get(self, url):
        if not url:
            return None
        if url in self._cache:
            self._cache.move_to_end(url)  # mark as recently used
            return self._cache[url]
        try:
            r = requests.get(url, timeout=10)
            r.raise_for_status()
            img = Image.open(BytesIO(r.content)).convert("RGB")
            img = img.resize(self.size, Image.Resampling.LANCZOS)
            if DARK_BOOST:
                img = boost_dark(img)
            img = fix_light(img)
        except Exception as e:
            print(f"[art] couldn't load album art: {e}")
            return None
        self._cache[url] = img
        while len(self._cache) > self.max_items:
            self._cache.popitem(last=False)  # drop the oldest
        return img