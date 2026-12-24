"""Two-wire "button" on GPIO17 (pin 11) <-> GND (pin 9).

  tap  (touch wires briefly)        -> on_tap()   e.g. lock / unlock the current album cover
  hold (keep touching >= HOLD_S)    -> on_hold()  e.g. clear the panel and shut the Pi down

Bare wires bounce a lot, so a "release" only counts after the contact has stayed
open for RELEASE_S, and very short touches (glitches) are ignored.
Touches between TAP_MAX_S and HOLD_S do nothing, so a clumsy press can't shut the Pi down.
"""
import threading
import time

PIN = 17
HOLD_S = 3.0       # keep touching this long to trigger on_hold
TAP_MAX_S = 1.5    # touches longer than this (but shorter than HOLD_S) are ignored
MIN_PRESS_S = 0.05 # touches shorter than this are treated as glitches
RELEASE_S = 0.15   # contact must stay open this long to count as released
POLL_S = 0.01


class TouchButton:
    def __init__(self, read_closed, on_tap, on_hold, *, hold_s=HOLD_S, tap_max_s=TAP_MAX_S,
                 min_press_s=MIN_PRESS_S, release_s=RELEASE_S, poll_s=POLL_S):
        self.read_closed, self.on_tap, self.on_hold = read_closed, on_tap, on_hold
        self.hold_s, self.tap_max_s = hold_s, tap_max_s
        self.min_press_s, self.release_s, self.poll_s = min_press_s, release_s, poll_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def _run(self):
        pressed = False
        start = last_closed = 0.0
        hold_fired = False
        while not self._stop.is_set():
            now = time.monotonic()
            if self.read_closed():
                last_closed = now
                if not pressed:
                    pressed, start, hold_fired = True, now, False
                elif not hold_fired and now - start >= self.hold_s:
                    hold_fired = True
                    self._fire(self.on_hold)
            elif pressed and now - last_closed >= self.release_s:
                pressed = False
                dur = last_closed - start
                if not hold_fired and self.min_press_s <= dur <= self.tap_max_s:
                    self._fire(self.on_tap)
            time.sleep(self.poll_s)

    @staticmethod
    def _fire(fn):
        try:
            fn()
        except Exception as e:          # a callback error must never kill the button thread
            print(f"[button] callback error: {e}")


def gpio_reader(pin=PIN):
    """Returns a function that is True while the two wires are touching. Needs gpiozero."""
    from gpiozero import InputDevice
    d = InputDevice(pin, pull_up=True)   # internal pull-up; touching pulls the pin to GND
    return lambda: d.is_active           # with pull_up=True, "active" means pulled low = touching