# The talk button: a real push button wired to one of the Pi's pins that works like the assistant's mic.
#
#   Hold it   the hub listens while you hold, and sends what you said when you let go.
#   Tap it    (let go in under 0.4 s) the hub keeps listening; tap again to send. For people who don't want to hold.
#
# Wiring: one leg of the button to the GPIO pin you pick (BCM number), the other leg to any ground (GND) pin.
# No resistor: the Pi's own pull-up inside the chip is used, so the pin reads "pressed" when the button joins it to
# ground. Pick the pin on the "Talk button" page in Apps, or put  "talk_button_pin": 17  in config.json.
#
# This file only turns presses into events. The screen (ui/hub-talk.js) waits on /api/talkbutton/wait (a long poll:
# the request sits open until something happens, so it answers within a few milliseconds of a press and costs
# nothing while nobody presses) and drives the assistant's mic itself.
#
# PLACEHOLDER for the pin part: it has not run on a real Pi. It uses gpiozero (with lgpio underneath on a Pi 5).
# If the library is missing or the pin is busy, the button is simply "not connected", the reason is shown on the
# page, and the hub carries on. On a PC there are no pins, so it always says "not connected".

import asyncio
import time
from collections import deque

from aiohttp import web

HOLD = 0.4            # let go sooner than this and it counts as a tap (toggle), not a hold
DEBOUNCE = 0.03       # a contact has to sit still this long before a change counts
WAIT_MAX = 20         # seconds a long poll stays open before it answers "nothing yet"
PINS = range(2, 28)   # the BCM numbers on the 40-pin header (0 and 1 are kept for the HAT chip)

WIRING = ("One leg of the button to the GPIO pin you pick (BCM number: 17 means GPIO 17, which is physical pin 11), "
          "the other leg to any ground (GND) pin. No resistor needed: the Pi's own pull-up is used.")
NO_PIN = "No pin chosen yet, so the button is off."
NO_LIB = ("The gpiozero library isn't in the hub's Python, so the Pi can't read pins. On the Pi, in the pi folder, run "
          ".venv/bin/pip install gpiozero lgpio  and restart the hub.")
WHAT = {"start": "started listening", "latch": "quick tap: still listening, press again to send", "stop": "stopped and sent",
        "none": ""}


class TalkButton:
    """The button's state and its events. feed() is the one place a press or release turns into an action."""

    def __init__(self, opener=None, clock=time.time):
        self.open_pin = opener or gpio_opener
        self.clock = clock
        self.loop = None
        self.pin = None
        self.dev = None
        self.reason = NO_PIN
        self.held = False
        self.mode = "idle"            # idle | holding | latched | closing (the second press that sent, until it's let go)
        self.down_at = 0.0
        self.presses = 0
        self.seq = 0
        self.events = deque(maxlen=40)
        self._waiters = set()
        self._settle = None

    # ---- connecting the pin ----
    def connect(self, pin):
        """Let go of any old pin and try the new one. Never raises: a problem becomes the reason on the page."""
        self.disconnect()
        self.pin = pin
        if pin is None:
            self.reason = NO_PIN
            return
        try:
            self.dev = self.open_pin(pin, self._edge_from_thread)
            self.reason = ""
            self._settle_now()                  # if it's already held down when the hub starts, count it
        except ImportError:
            self.dev, self.reason = None, NO_LIB
        except Exception as e:                  # pin in use, no pin chip (a PC), wrong pin, no permission
            self.dev, self.reason = None, f"GPIO {pin} couldn't be used: {_plain(e)}"

    def disconnect(self):
        if self._settle:
            self._settle.cancel()
            self._settle = None
        if self.dev is not None:
            try:
                self.dev.close()
            except Exception:
                pass
        self.dev = None

    # ---- from the pin: wait for it to sit still, then read it ----
    def _edge_from_thread(self):
        """gpiozero calls this on its own thread on every change of the contact."""
        loop = self.loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._edge)
        except RuntimeError:
            pass

    def _edge(self):
        if self._settle:
            self._settle.cancel()
        self._settle = self.loop.call_later(DEBOUNCE, self._settle_now)

    def _settle_now(self):
        self._settle = None
        dev = self.dev
        if dev is None:
            return
        try:
            pressed = bool(dev.is_pressed)
        except Exception:
            return
        self.feed(pressed)

    # ---- the rule: hold to talk, or tap to start and tap to stop ----
    def feed(self, pressed, source="button"):
        """A settled press (True) or release (False). Returns the event, or None if nothing changed."""
        pressed = bool(pressed)
        if pressed == self.held:
            return None
        now = self.clock()
        self.held = pressed
        held_for = None
        if pressed:
            self.presses += 1
            self.down_at = now
            if self.mode == "idle":
                action, self.mode = "start", "holding"
            elif self.mode == "latched":
                action, self.mode = "stop", "closing"
            else:
                action = "none"
        else:
            held_for = round(max(0.0, now - self.down_at), 3)
            if self.mode == "holding":
                if held_for < HOLD:
                    action, self.mode = "latch", "latched"
                else:
                    action, self.mode = "stop", "idle"
            else:
                action = "none"
                if self.mode == "closing":
                    self.mode = "idle"
        self.seq += 1
        ev = {"seq": self.seq, "kind": "down" if pressed else "up", "at": now, "action": action, "source": source,
              "held_for": held_for, "what": WHAT[action]}
        self.events.append(ev)
        self._notify()
        return ev

    def reset(self):
        """The screen stopped listening by itself (its 60 s limit, a tap on the screen, no voice): start over."""
        if self.mode != "idle":
            self.mode = "closing" if self.held else "idle"
            self.seq += 1
            self.events.append({"seq": self.seq, "kind": "reset", "at": self.clock(), "action": "none", "source": "screen",
                                "held_for": None, "what": "the screen stopped listening"})
            self._notify()

    # ---- the screen waiting for news ----
    def since(self, after):
        return [e for e in self.events if e["seq"] > after]

    async def wait(self, after, timeout=WAIT_MAX):
        if after > self.seq:                    # the hub restarted since the screen last asked
            after = 0
        if not self.since(after):
            fut = asyncio.get_running_loop().create_future()
            self._waiters.add(fut)
            try:
                await asyncio.wait_for(fut, timeout)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                pass
            finally:
                self._waiters.discard(fut)
        return self.since(after)

    def _notify(self):
        for fut in list(self._waiters):
            if not fut.done():
                fut.set_result(True)
        self._waiters.clear()

    def state(self):
        return {"pin": self.pin, "connected": self.dev is not None, "reason": self.reason, "held": self.held,
                "mode": self.mode, "presses": self.presses, "seq": self.seq, "hold_limit": HOLD,
                "debounce_ms": int(DEBOUNCE * 1000), "wiring": WIRING, "now": self.clock()}


def _plain(e):
    msg = str(e).strip() or type(e).__name__
    return msg[:160]


def gpio_opener(pin, on_change):
    """The part that touches the pins (untested on a real Pi). The pin reads pressed when joined to ground."""
    import gpiozero                            # ImportError here means "not installed": the caller says so
    dev = gpiozero.Button(pin, pull_up=True, bounce_time=None)   # debouncing is done by TalkButton, so no edge is lost
    dev.when_pressed = on_change
    dev.when_released = on_change
    return dev


def parse_pin(value):
    """'17' or 17 -> 17; '' or None -> None (off). Anything else raises ValueError with words for the page."""
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    if text.upper().startswith("GPIO"):
        text = text[4:].strip()
    if not text.isdigit() or int(text) not in PINS:
        raise ValueError("Use a GPIO number from 2 to 27 (the BCM number, like 17), or leave it blank to turn the button off.")
    return int(text)


# ---------------- saved setting ----------------

def init(c):
    c.execute("CREATE TABLE IF NOT EXISTS talk_button (k TEXT PRIMARY KEY, v TEXT)")


def saved_pin(c, cfg):
    row = c.execute("SELECT v FROM talk_button WHERE k = 'pin'").fetchone()
    raw = row[0] if row else (cfg or {}).get("talk_button_pin")
    try:
        return parse_pin(raw)
    except ValueError:
        return None


def save_pin(c, pin):
    c.execute("INSERT INTO talk_button (k, v) VALUES ('pin', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
              ("" if pin is None else str(pin),))


# ---------------- routes ----------------

def _tb(request):
    return request.app["talkbutton"]


async def api_state(request):
    return web.json_response(_tb(request).state())


async def api_wait(request):
    tb = _tb(request)
    try:
        after = int(request.query.get("after", "0"))
    except ValueError:
        after = 0
    try:
        timeout = min(WAIT_MAX, max(0.0, float(request.query.get("timeout", WAIT_MAX))))
    except ValueError:
        timeout = WAIT_MAX
    events = await tb.wait(after, timeout)
    return web.json_response({"events": events, "state": tb.state()})


async def _body(request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    return body if isinstance(body, dict) else {}


async def api_pin(request):
    body = await _body(request)
    try:
        pin = parse_pin(body.get("pin"))
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=400)
    with request.app["talkbutton_db"]() as c:
        save_pin(c, pin)
    tb = _tb(request)
    tb.loop = asyncio.get_running_loop()
    tb.connect(pin)
    return web.json_response(tb.state())


async def api_pretend(request):
    body = await _body(request)
    tb = _tb(request)
    tb.feed(bool(body.get("down")), source="pretend")
    return web.json_response(tb.state())


async def api_reset(request):
    tb = _tb(request)
    tb.reset()
    return web.json_response(tb.state())


async def _start(app):
    tb = app["talkbutton"]
    tb.loop = asyncio.get_running_loop()
    try:
        with app["talkbutton_db"]() as c:
            pin = saved_pin(c, app.get("cfg"))
    except Exception as e:
        print(f"[talkbutton] couldn't read the saved pin: {e}")
        pin = None
    tb.connect(pin)
    if tb.reason and pin is not None:
        print(f"[talkbutton] {tb.reason}")


async def _stop(app):
    tb = app["talkbutton"]
    tb._notify()
    tb.disconnect()


def setup(app, db, opener=None):
    with db() as c:
        init(c)
    app["talkbutton"] = TalkButton(opener=opener)
    app["talkbutton_db"] = db
    app.add_routes([
        web.get("/api/talkbutton", api_state),
        web.get("/api/talkbutton/wait", api_wait),
        web.post("/api/talkbutton/pin", api_pin),
        web.post("/api/talkbutton/pretend", api_pretend),
        web.post("/api/talkbutton/reset", api_reset),
    ])
    app.on_startup.append(_start)
    app.on_cleanup.append(_stop)
