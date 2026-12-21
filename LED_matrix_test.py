"""Hardware test: `colors`, `sweep`, `corners`, `text`. Run with sudo, from the project folder, inside your venv:

    sudo venv/bin/python matrix_test.py colors    # red, green, blue: checks color order
    sudo venv/bin/python matrix_test.py sweep     # lights LEDs 0,1,2... one at a time
    sudo venv/bin/python matrix_test.py corners   # marks the 4 corners: checks layout settings
    sudo venv/bin/python matrix_test.py text      # scrolls some text
"""
import sys
import time

from PIL import Image

import LED_matrix as m

mode = sys.argv[1] if len(sys.argv) > 1 else "colors"
mx = m.Matrix()

try:
    if mode == "colors":
        for name, c in [("RED", (255, 0, 0)), ("GREEN", (0, 255, 0)), ("BLUE", (0, 0, 255))]:
            print("Showing", name, "(if it's the wrong color, change COLOR_ORDER in matrix.py)")
            mx.fill(c)
            time.sleep(1.5)

    elif mode == "sweep":
        # Bypasses the layout math on purpose: shows the REAL order of the chain.
        print("Watch where the single lit pixel starts and which way it travels.")
        for i in range(m.WIDTH * m.HEIGHT):
            mx.strip and [mx.strip.setPixelColor(j, 0) for j in range(m.WIDTH * m.HEIGHT)]
            mx.strip and mx.strip.setPixelColor(i, m.Color(0, 0, 60))
            mx.strip and mx.strip.show()
            time.sleep(0.05)

    elif mode == "corners":
        img = Image.new("RGB", (m.WIDTH, m.HEIGHT), (0, 0, 0))
        img.putpixel((0, 0), (255, 0, 0))                          # top-left: red
        img.putpixel((m.WIDTH - 1, 0), (0, 255, 0))                # top-right: green
        img.putpixel((0, m.HEIGHT - 1), (0, 0, 255))               # bottom-left: blue
        img.putpixel((m.WIDTH - 1, m.HEIGHT - 1), (255, 255, 255)) # bottom-right: white
        mx.show_image(img)
        print("With the panel oriented how you'll mount it, you should see:")
        print("  red top-left, green top-right, blue bottom-left, white bottom-right.")
        print("Mirrored left-right? Toggle FLIP_X. Upside down? Toggle FLIP_Y.")
        print("Scrambled/striped? Toggle COLUMN_MAJOR or SERPENTINE.")
        time.sleep(30)

    elif mode == "text":
        mx.scroll_text("Hello Spotify")
    else:
        print(__doc__)
finally:
    mx.clear()