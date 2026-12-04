# code.py for the Raspberry Pi Pico "hands" (CircuitPython 9, needs the adafruit_hid library in /lib).
#
# The Pico is plugged into the OTHER computer's USB port, where it acts as a keyboard and an absolute mouse
# (see boot.py). The Raspberry Pi 5 sends it orders over three wires (a UART at 115200 baud):
#   Pico GP0 (TX, pin 1)  ->  Pi GPIO15 (RXD, pin 10)
#   Pico GP1 (RX, pin 2)  <-  Pi GPIO14 (TXD, pin 8)
#   Pico GND (pin 3)      --  Pi GND (pin 6)
# Optional stop button: GP15 (pin 20) to a button, the button's other leg to GND (pin 18). While it is held,
# every key and mouse button is let go and every order is refused.
#
# Each order is one line of JSON, and the Pico answers each with one line of JSON:
#   {"id":1,"do":"move","x":16384,"y":16384}          put the pointer at a spot (0..32767 each way)
#   {"id":2,"do":"click","button":"left","count":1}   button: left/right/middle, count: 1 or 2
#   {"id":3,"do":"scroll","lines":3}                  -10..10, positive scrolls down
#   {"id":4,"do":"type","text":"hello\n"}             up to 500 characters, plain ASCII and newlines
#   {"id":5,"do":"keys","keys":["CONTROL","C"]}       up to 4 keys held together (adafruit_hid Keycode names)
#   {"id":6,"do":"ping"}
# Answers: {"id":1,"ok":true}  or  {"id":1,"ok":false,"error":"plain reason"}.
#
# The checking (parse, Limiter, respond, mouse_report) needs nothing from the Pico, so the tests on the PC
# import this file and run it. Everything that touches the board is inside main().

import json
import struct
import time

RATE = 40                # most orders allowed in any one second
MAX_TEXT = 500           # most characters one "type" order may type
MAX_KEYS = 4             # most keys one "keys" order may hold together
MAX_LINE = 2048          # a longer line than this is thrown away
MAX_SCROLL = 10
FULL = 32767             # the far edge of the screen for the absolute mouse
COMMANDS = ("move", "click", "scroll", "type", "keys", "ping")
BUTTONS = {"left": 1, "right": 2, "middle": 4}
NAME_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"


class Limiter:
    """Counts orders over the last second and says no once there have been RATE of them."""

    def __init__(self, per_second=RATE):
        self.per_second = per_second
        self.times = []

    def allow(self, now):
        self.times = [t for t in self.times if now - t < 1.0]
        if len(self.times) >= self.per_second:
            return False
        self.times.append(now)
        return True


def _whole(cmd, name, lo, hi, default=None):
    v = cmd.get(name, default)
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(name + " must be a whole number")
    if v < lo or v > hi:
        raise ValueError(name + " must be from " + str(lo) + " to " + str(hi))
    return v


def plain_text(text):
    """True when every character is one the US keyboard layout can type: printable ASCII or a newline."""
    for ch in text:
        n = ord(ch)
        if ch != "\n" and (n < 32 or n > 126):
            return False
    return True


def parse(line, known_key=None):
    """One line from the Pi -> a clean order {"id", "do", ...}. Raises ValueError with a plain reason.
    known_key(name) says whether a key name exists (on the Pico it asks adafruit_hid's Keycode)."""
    if isinstance(line, (bytes, bytearray)):
        if len(line) > MAX_LINE:
            raise ValueError("line too long")
        try:
            line = line.decode("utf-8")
        except Exception:
            raise ValueError("the line isn't readable text")
    if len(line) > MAX_LINE:
        raise ValueError("line too long")
    try:
        cmd = json.loads(line)
    except Exception:
        raise ValueError("the line isn't JSON")
    if not isinstance(cmd, dict):
        raise ValueError("the line isn't a JSON object")
    out = {"id": cmd.get("id")}
    do = cmd.get("do")
    if do not in COMMANDS:
        raise ValueError("unknown command: " + str(do)[:20])
    out["do"] = do
    if do == "move":
        out["x"] = _whole(cmd, "x", 0, FULL)
        out["y"] = _whole(cmd, "y", 0, FULL)
    elif do == "click":
        button = cmd.get("button", "left")
        if button not in BUTTONS:
            raise ValueError("button must be left, right or middle")
        out["button"] = button
        out["count"] = _whole(cmd, "count", 1, 2, 1)
    elif do == "scroll":
        out["lines"] = _whole(cmd, "lines", -MAX_SCROLL, MAX_SCROLL)
    elif do == "type":
        text = cmd.get("text")
        if not isinstance(text, str) or not text:
            raise ValueError("type needs some text")
        if len(text) > MAX_TEXT:
            raise ValueError("text is longer than " + str(MAX_TEXT) + " characters")
        if not plain_text(text):
            raise ValueError("text has a character the keyboard can't type (only plain ASCII and newlines)")
        out["text"] = text
    elif do == "keys":
        keys = cmd.get("keys")
        if not isinstance(keys, list) or not keys:
            raise ValueError("keys needs a list of key names")
        if len(keys) > MAX_KEYS:
            raise ValueError("at most " + str(MAX_KEYS) + " keys at once")
        names = []
        for k in keys:
            if not isinstance(k, str) or not k or any(ch not in NAME_CHARS for ch in k.upper()):
                raise ValueError("bad key name")
            k = k.upper()
            if known_key is not None and not known_key(k):
                raise ValueError("unknown key: " + k[:20])
            names.append(k)
        out["keys"] = names
    return out


def mouse_report(buttons, x, y, wheel=0):
    """The 6 bytes boot.py's absolute mouse expects: buttons, X, Y (little-endian 16-bit), wheel."""
    x = max(0, min(FULL, int(x)))
    y = max(0, min(FULL, int(y)))
    wheel = max(-127, min(127, int(wheel)))
    return struct.pack("<BHHb", buttons & 7, x, y, wheel)


def respond(line, now, limiter, run, known_key=None, stopped=False):
    """Check one line and, if it's fine, do it with run(order). Always returns the answer to send back."""
    try:
        cmd = parse(line, known_key)
    except ValueError as e:
        return {"id": _id_of(line), "ok": False, "error": str(e)}
    if stopped:
        return {"id": cmd["id"], "ok": False, "error": "stopped: the stop button is held"}
    if not limiter.allow(now):
        return {"id": cmd["id"], "ok": False, "error": "too many commands: at most " + str(limiter.per_second) + " a second"}
    if cmd["do"] == "ping":
        return {"id": cmd["id"], "ok": True, "pong": True}
    try:
        run(cmd)
    except Exception as e:
        return {"id": cmd["id"], "ok": False, "error": str(e)[:120] or "it failed"}
    return {"id": cmd["id"], "ok": True}


def _id_of(line):
    """Best effort: the id from a line that failed its checks, so the Pi still knows which order it was."""
    try:
        if isinstance(line, (bytes, bytearray)):
            line = line.decode("utf-8")
        got = json.loads(line)
        return got.get("id") if isinstance(got, dict) else None
    except Exception:
        return None


class PicoHands:
    """Does the orders with the real keyboard and mouse. stop_held() is the optional stop button."""

    def __init__(self, keyboard, layout, mouse, keycode, stop_held):
        self.kbd = keyboard
        self.layout = layout
        self.mouse = mouse            # the usb_hid.Device from boot.py
        self.keycode = keycode
        self.stop_held = stop_held
        self.at = None                # where the pointer was last put; None until the first move

    def _send(self, buttons, wheel=0):
        self.mouse.send_report(mouse_report(buttons, self.at[0], self.at[1], wheel))

    def release_all(self):
        try:
            self.kbd.release_all()
        except Exception:
            pass
        if self.at is not None:
            try:
                self._send(0)
            except Exception:
                pass

    def run(self, cmd):
        do = cmd["do"]
        if do == "move":
            self.at = (cmd["x"], cmd["y"])
            self._send(0)
        elif do in ("click", "scroll"):
            if self.at is None:
                raise ValueError("move the mouse first, so it has a place to land")
            if do == "scroll":
                self._send(0, -cmd["lines"])      # a positive wheel scrolls up, and we want positive to mean down
                self._send(0, 0)
            else:
                bit = BUTTONS[cmd["button"]]
                for i in range(cmd["count"]):
                    if i:
                        time.sleep(0.06)
                    self._send(bit)
                    time.sleep(0.02)
                    self._send(0)
        elif do == "type":
            for ch in cmd["text"]:
                if self.stop_held():
                    self.release_all()
                    raise ValueError("stopped: the stop button was pressed while typing")
                self.kbd.press(*self.layout.keycodes(ch))
                self.kbd.release_all()
        elif do == "keys":
            codes = [getattr(self.keycode, k) for k in cmd["keys"]]
            try:
                self.kbd.press(*codes)
                time.sleep(0.03)
            finally:
                self.kbd.release_all()


def find_abs_mouse(devices):
    for d in devices:
        if d.usage_page == 0x01 and d.usage == 0x02:
            return d
    raise RuntimeError("no absolute mouse: is boot.py on the Pico, and was it unplugged and plugged back in?")


def main():
    import board
    import busio
    import digitalio
    import usb_hid
    from adafruit_hid.keyboard import Keyboard
    from adafruit_hid.keyboard_layout_us import KeyboardLayoutUS
    from adafruit_hid.keycode import Keycode

    uart = busio.UART(board.GP0, board.GP1, baudrate=115200, timeout=0, receiver_buffer_size=2048)
    stop = digitalio.DigitalInOut(board.GP15)
    stop.switch_to_input(pull=digitalio.Pull.UP)       # nothing wired = pulled up = not held
    kbd = Keyboard(usb_hid.devices)
    hands = PicoHands(kbd, KeyboardLayoutUS(kbd), find_abs_mouse(usb_hid.devices), Keycode, lambda: not stop.value)
    limiter = Limiter()

    def known_key(name):
        return isinstance(getattr(Keycode, name, None), int)

    def answer(reply):
        uart.write((json.dumps(reply) + "\n").encode("utf-8"))

    buf = b""
    was_held = False
    while True:
        held = not stop.value
        if held and not was_held:
            hands.release_all()                          # the stop button: let go of everything right now
        was_held = held
        n = uart.in_waiting
        if n:
            buf += uart.read(n) or b""
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            raw = raw.strip()
            if raw:
                answer(respond(raw, time.monotonic(), limiter, hands.run, known_key, stopped=not stop.value))
        if len(buf) > MAX_LINE:
            buf = b""
            answer({"id": None, "ok": False, "error": "line too long"})
        time.sleep(0.001)


try:
    import board  # noqa: F401  only exists on the Pico; on a PC (the tests) this file is just imported
except ImportError:
    board = None

if board is not None:
    main()
