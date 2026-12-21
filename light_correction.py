"""Light-cover fix for a low-brightness LED matrix.

Call fix_light(img) on the already-resized 16x16 RGB PIL image (e.g. right after
boost_dark() in art.py). Dark/normal covers pass through unchanged.
"""
import numpy as np
from PIL import Image

LIGHT_FIX = True
LIGHT_MEDIAN = 150    # cover counts as "light" if median luminance >= this
LO_PCT, HI_PCT = 3, 97  # percentiles mapped to the output range ends
OUT_LO, OUT_HI = 10, 240  # where those percentiles land (0-255 scale)
MID_GAMMA = 1.0       # >1 pushes mid-tones down so they spread across the levels
LOCAL_K = 1.5         # local-contrast strength: separates faces/objects from the bright background
LOCAL_RADIUS = 3      # blur radius in pixels for local contrast
SAT_BOOST = 2.0       # restores warm/cool tint that rounds away at few levels
GREEN_TRIM = 0.90     # WS2812B green looks strong; trims it so tints don't go white

def _lum(a):
    return 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]

def _blur(y, radius):
    """Separable gaussian blur with edge replication (numpy only)."""
    r = max(1, int(round(radius * 2)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-(x ** 2) / (2 * float(radius) ** 2)); k /= k.sum()
    p = np.pad(y, r, mode="edge")
    p = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"), 0, p)
    p = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"), 1, p)
    return p.astype(np.float32)

def fix_light(img):
    if not LIGHT_FIX:
        return img
    a = np.asarray(img.convert("RGB"), dtype=np.float32)
    y = _lum(a)
    if np.median(y) < LIGHT_MEDIAN:
        return img
    if LOCAL_K > 0:                       # 0) local contrast on luminance
        blur = _blur(y, LOCAL_RADIUS)
        yd = np.clip(y + LOCAL_K * (y - blur), 1, 255)
        a = np.clip(a * (yd / np.maximum(y, 1.0))[..., None], 0, 255)
        y = _lum(a)
    lo, hi = np.percentile(y, [LO_PCT, HI_PCT])
    if hi - lo < 8:                       # flat cover, nothing to stretch
        return img
    # 1) stretch luminance, then bend mid-tones down
    t = np.clip((y - lo) / (hi - lo), 0, 1) ** MID_GAMMA
    y2 = OUT_LO + t * (OUT_HI - OUT_LO)
    # 2) rescale each pixel's colour to the new luminance (keeps hue)
    scale = (y2 / np.maximum(y, 1.0))[..., None]
    b = np.clip(a * scale, 0, 255)
    # 3) boost saturation around the new luminance
    yb = _lum(b)[..., None]
    b = np.clip(yb + (b - yb) * SAT_BOOST, 0, 255)
    # 4) trim green
    b[..., 1] *= GREEN_TRIM
    return Image.fromarray(b.astype(np.uint8), "RGB")