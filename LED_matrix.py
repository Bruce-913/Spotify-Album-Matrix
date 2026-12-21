"""Drive a 16x16 WS2812B matrix from a Raspberry Pi (GPIO18) with rpi_ws281x.

Run anything that imports this with sudo (the library needs hardware access).

Adjust the LAYOUT section to match YOUR panel. Use `sudo python matrix_test.py corners`
to find out which settings are right.
"""
import time

from PIL import Image, ImageDraw, ImageFont

try:
    from rpi_ws281x import Color, PixelStrip, ws
    HAVE_HW = True
except ImportError:  # lets you import/test the drawing code on a laptop
    HAVE_HW = False

# ---- Panel size ---------------------------------------------------------
WIDTH = 16
HEIGHT = 16

# ---- Hardware settings --------------------------------------------------
LED_PIN = 18            # GPIO18 = physical pin 12 (PWM)
LED_FREQ_HZ = 800000
LED_DMA = 10
LED_CHANNEL = 0
LED_INVERT = False      # True only if you use an inverting level shifter
BRIGHTNESS = 40         # 0-255 = brightest value any color channel can reach. Keep low:
                        # 256 LEDs at full white can pull ~15A. Applied in software below.
GAMMA = 1.8             # <2.2 keeps dim colors visible at low brightness (2.2 = "textbook")
FLOOR_FROM = 24         # any pixel with a color value >= this never rounds to fully off...
MIN_LEVEL = 1           # ...it gets at least this level on its strongest channel
COLOR_ORDER = "GRB"     # WS2812B is usually GRB. If red/green look swapped, try "RGB".

# ---- Layout (how the LED chain snakes across the panel) -----------------
COLUMN_MAJOR = True     # True: chain runs down/up columns. False: along rows.
SERPENTINE = True       # True: direction flips on every other column/row (zigzag).
FLIP_X = False          # Mirror left-right if the picture is backwards.
FLIP_Y = False          # Mirror top-bottom if the picture is upside down.

# Gamma + brightness in ONE step, in floating point, rounded once at the end.
# (Applying them separately lets dim values round down to 0 twice.)
_LUT = [int(round(((i / 255) ** GAMMA) * BRIGHTNESS)) for i in range(256)]


def _to_led(r, g, b):
    out = [_LUT[r], _LUT[g], _LUT[b]]
    if not any(out) and max(r, g, b) >= FLOOR_FROM:  # would vanish: keep it faintly lit
        out = [MIN_LEVEL if c >= FLOOR_FROM else 0 for c in (r, g, b)]  # keeps grays gray
    return out


def xy_to_index(x, y):
    """Convert (column, row) with (0,0) at top-left to the LED's number in the chain."""
    if FLIP_X:
        x = WIDTH - 1 - x
    if FLIP_Y:
        y = HEIGHT - 1 - y
    if COLUMN_MAJOR:
        pos = y
        if SERPENTINE and x % 2 == 1:
            pos = HEIGHT - 1 - y
        return x * HEIGHT + pos
    pos = x
    if SERPENTINE and y % 2 == 1:
        pos = WIDTH - 1 - x
    return y * WIDTH + pos


# Precompute once so drawing a frame is just table lookups.
_INDEX = [[xy_to_index(x, y) for x in range(WIDTH)] for y in range(HEIGHT)]


def _font():
    return ImageFont.load_default()


def render_text_strip(text, fg=(255, 255, 255), bg=(0, 0, 0)):
    """Render text into a wide image: one screen of blank on each side so it scrolls in and out."""
    font = _font()
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    text_w = int(probe.textlength(text, font=font))
    img = Image.new("RGB", (text_w + 2 * WIDTH, HEIGHT), bg)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"  # no anti-aliasing: crisp pixels read better on a tiny matrix
    bbox = font.getbbox("Ag")
    y = (HEIGHT - (bbox[3] - bbox[1])) // 2 - bbox[1]  # center vertically
    d.text((WIDTH, y), text, font=font, fill=fg)
    return img


def pick_colors(art):
    """Text colors based on album art: white text on a dim version of the art's average color."""
    avg = art.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    bg = tuple(int(c * 0.25) for c in avg)
    return (255, 255, 255), bg


class Matrix:
    def __init__(self):
        self.strip = None
        if HAVE_HW:
            order = {"GRB": ws.WS2811_STRIP_GRB, "RGB": ws.WS2811_STRIP_RGB}[COLOR_ORDER]
            self.strip = PixelStrip(
                WIDTH * HEIGHT, LED_PIN, LED_FREQ_HZ, LED_DMA,
                LED_INVERT, 255, LED_CHANNEL, order,  # brightness handled in software
            )
            self.strip.begin()
        else:
            print("[matrix] rpi_ws281x not installed: drawing is a no-op (fine on a laptop).")

    def show_image(self, img):
        """Draw a PIL image. It's resized to the panel size if it isn't already."""
        if img.size != (WIDTH, HEIGHT):
            img = img.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        img = img.convert("RGB")
        if not self.strip:
            return
        px = img.load()
        for y in range(HEIGHT):
            for x in range(WIDTH):
                r, g, b = px[x, y]
                self.strip.setPixelColor(_INDEX[y][x], Color(*_to_led(r, g, b)))
        self.strip.show()

    def fill(self, color):
        self.show_image(Image.new("RGB", (WIDTH, HEIGHT), color))

    def clear(self):
        self.fill((0, 0, 0))

    def scroll_text(self, text, fg=(255, 255, 255), bg=(0, 0, 0), delay=0.06, should_stop=None):
        """Scroll text across once. Returns False if should_stop() interrupted it."""
        strip = render_text_strip(text, fg, bg)
        for x in range(strip.width - WIDTH + 1):
            if should_stop and should_stop():
                return False
            self.show_image(strip.crop((x, 0, x + WIDTH, HEIGHT)))
            time.sleep(delay)
        return True