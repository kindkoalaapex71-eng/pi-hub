# HDMI eyes and Pico hands: the Pi sees another computer's screen and works its keyboard and mouse.
#
#   EYES   a cheap HDMI-to-USB capture stick (UVC, e.g. MS2109) in one of the Pi's USB ports. The other computer's
#          HDMI out goes into it, and Linux shows it as /dev/videoN. OpenCV reads pictures from it.
#   HANDS  a Raspberry Pi Pico running pico/code.py, plugged into the other computer's USB, where it acts as a
#          keyboard and an absolute mouse. The Pi gives it orders over three wires (a UART at 115200 baud):
#              Pi GPIO14 (TXD, pin 8)  ->  Pico GP1 (RX, pin 2)
#              Pi GPIO15 (RXD, pin 10) <-  Pico GP0 (TX, pin 1)
#              Pi GND (pin 6)          --  Pico GND (pin 3)
#          Parts, wiring and setup: pico/README.md.
#
# This file has NO route that does anything to the other computer. The routes only show its status and its
# screen. Actions are plain Python functions (Hands, wake, unlock, driver(cfg).act) that another module calls
# after it has asked for approval; nothing here asks for approval or calls unlock on its own.
#
# driver(cfg) is the small interface the agent layer uses: .screenshot() -> JPEG bytes and .act(action). The same
# interface can later be filled by software on the PC instead of a capture stick and a Pico.
#
# Settings (config.json): "hdmi_device": 0 or "/dev/video0" to pick the capture stick by hand (normally it is found
# on its own), "pico_port": "/dev/serial0" (the default).
#
# PLACEHOLDER for the hardware part: written and tested on a Windows PC with fakes. It has not run with a real
# capture stick or Pico yet.

import asyncio
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from aiohttp import web

import photoread

FULL = 32767              # the far edge of the screen for the Pico's absolute mouse
TYPE_MAX = 500            # the same limits pico/code.py checks, checked here first so mistakes get a clear reason
KEYS_MAX = 4
SCROLL_MAX = 10
RATE = 40                 # most orders a second
REPLY_WAIT = 2.0          # seconds to wait for the Pico's answer
TYPE_WAIT = 0.03          # extra seconds per typed character: the Pico answers once it has typed everything
BAUD = 115200
SYS_V4L = "/sys/class/video4linux"
# Video devices the Pi 5 has on its own (camera port, image processor, video decoder): never a capture stick.
NOT_A_STICK = ("pispbe", "rp1-cfe", "rpi-hevc", "hevc", "bcm2835", "codec", "isp", "unicam")
LOOKS_LIKE_A_STICK = ("capture", "hdmi", "usb video", "ms2109", "macrosilicon", "uvc", "cam link", "video grabber")
KEY_NAME = re.compile(r"[A-Z0-9_]{1,24}")
PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Tailscale-User-Login")    # the same list app.py uses

NO_SERIAL_LIB = ("pyserial isn't installed in the hub's Python, so the Pi can't talk to the Pico. On the Pi, in the "
                 "pi folder, run  .venv/bin/pip install pyserial  and restart the hub.")


class HandsError(Exception):
    """Something about the eyes or hands didn't work. The message is a plain reason that can go on the screen."""


# ---------------- small checks, shared by everything below ----------------

def scale(f):
    """A fraction of the screen (0 = left/top, 1 = right/bottom) -> the Pico's 0..32767. Out of range is clamped."""
    if isinstance(f, bool) or not isinstance(f, (int, float)) or f != f:
        raise HandsError("A screen position must be a number from 0 to 1.")
    return int(round(max(0.0, min(1.0, float(f))) * FULL))


def check_text(text):
    if not isinstance(text, str) or not text:
        raise HandsError("There is no text to type.")
    if len(text) > TYPE_MAX:
        raise HandsError(f"That text is {len(text)} characters; the Pico types at most {TYPE_MAX} at a time.")
    bad = [ch for ch in text if ch != "\n" and not (32 <= ord(ch) <= 126)]
    if bad:
        raise HandsError(f"The text has a character the keyboard can't type ({bad[0]!r}). Only plain ASCII letters, "
                         "numbers, symbols and new lines work.")
    return text


def check_keys(combo):
    """["control", "c"] or "CONTROL+C" -> ["CONTROL", "C"]. Names are adafruit_hid Keycode names."""
    if isinstance(combo, str):
        combo = [k for k in combo.split("+") if k.strip()]
    if not isinstance(combo, (list, tuple)) or not combo:
        raise HandsError("No keys were given.")
    if len(combo) > KEYS_MAX:
        raise HandsError(f"That is {len(combo)} keys; at most {KEYS_MAX} can be held together.")
    out = []
    for k in combo:
        k = str(k).strip().upper()
        if not KEY_NAME.fullmatch(k):
            raise HandsError(f"{k[:24]!r} isn't a key name. Use names like CONTROL, SHIFT, ALT, ENTER, A, F5.")
        out.append(k)
    return out


def check_scroll(lines):
    if isinstance(lines, bool) or not isinstance(lines, int):
        raise HandsError("Scroll needs a whole number of lines.")
    if not -SCROLL_MAX <= lines <= SCROLL_MAX:
        raise HandsError(f"Scroll at most {SCROLL_MAX} lines at a time (up or down).")
    return lines


def encode(cmd):
    """One order -> the line of JSON the Pico reads."""
    return (json.dumps(cmd, separators=(",", ":")) + "\n").encode("ascii")


class Limiter:
    """At most RATE orders in any one second, the same rule the Pico keeps."""

    def __init__(self, per_second=RATE, clock=time.monotonic):
        self.per_second = per_second
        self.clock = clock
        self.times = []

    def allow(self):
        now = self.clock()
        self.times = [t for t in self.times if now - t < 1.0]
        if len(self.times) >= self.per_second:
            return False
        self.times.append(now)
        return True


# ---------------- hands: the Pico over the UART ----------------

def serial_opener(port, baud):
    try:
        import serial        # pyserial, imported here so this file still loads on a PC without it
    except ImportError:
        raise HandsError(NO_SERIAL_LIB) from None
    if not os.path.exists(port):
        raise HandsError(f"There is no serial port at {port}. Turn on the Pi's UART (sudo raspi-config nonint "
                         "do_serial_hw 0, then reboot) and check pico_port in config.json.")
    try:
        return serial.Serial(port, baud, timeout=0.1, write_timeout=1)
    except Exception as e:
        raise HandsError(f"The serial port {port} wouldn't open ({e}). Is something else using it, like the serial "
                         "console? Turn that off with  sudo raspi-config nonint do_serial_cons 1  and reboot.") from None


class Hands:
    """The Pico's keyboard and mouse. Positions are fractions of the screen: 0,0 top-left, 1,1 bottom-right.
    Every method waits for the Pico's answer and raises HandsError with a plain reason when something is wrong."""

    def __init__(self, cfg=None, opener=None, timeout=REPLY_WAIT, clock=time.monotonic):
        cfg = cfg or {}
        self.port = cfg.get("pico_port") or "/dev/serial0"
        self.opener = opener or serial_opener
        self.timeout = timeout
        self.clock = clock
        self.limiter = Limiter(clock=clock)
        self.ser = None
        self.next_id = 0
        self.lock = threading.Lock()

    def close(self):
        with self.lock:
            if self.ser is not None:
                try:
                    self.ser.close()
                except Exception:
                    pass
                self.ser = None

    def send(self, cmd, wait=None):
        """Send one order and wait for its answer. -> the answer dict."""
        with self.lock:
            if not self.limiter.allow():
                raise HandsError(f"Too many actions in one second (the limit is {RATE}). Slow down and try again.")
            if self.ser is None:
                self.ser = self.opener(self.port, BAUD)
            self.next_id += 1
            cmd = {"id": self.next_id, **cmd}
            try:
                reset = getattr(self.ser, "reset_input_buffer", None)
                if reset:
                    reset()                               # drop a late answer to an order that already timed out
                self.ser.write(encode(cmd))
            except Exception as e:
                self.ser = None
                raise HandsError(f"Couldn't send to the Pico on {self.port} ({e}).") from None
            end = self.clock() + (wait or self.timeout)
            while self.clock() < end:
                try:
                    raw = self.ser.readline()
                except Exception as e:
                    self.ser = None
                    raise HandsError(f"Lost the link to the Pico on {self.port} ({e}).") from None
                if not raw:
                    continue
                try:
                    got = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue                              # a stray line (the Pico starting up), not an answer
                if not isinstance(got, dict) or got.get("id") != cmd["id"]:
                    continue
                if not got.get("ok"):
                    raise HandsError(f"The Pico said no: {got.get('error') or 'no reason given'}.")
                return got
            raise HandsError(f"The Pico didn't answer within {wait or self.timeout:g} seconds. Check the three wires "
                             "(GP0 to GPIO15, GP1 to GPIO14, GND to GND), that code.py is on the Pico, and that the "
                             "Pico is plugged into the other computer.")

    # ---- the actions ----
    def ping(self):
        self.send({"do": "ping"})
        return True

    def move(self, xf, yf):
        self.send({"do": "move", "x": scale(xf), "y": scale(yf)})

    def click(self, xf=None, yf=None, button="left", count=1):
        if button not in ("left", "right", "middle"):
            raise HandsError("The mouse button must be left, right or middle.")
        if count not in (1, 2):
            raise HandsError("A click is 1 or 2 presses.")
        if xf is not None or yf is not None:
            self.move(xf, yf)
        self.send({"do": "click", "button": button, "count": count})

    def double_click(self, xf=None, yf=None):
        self.click(xf, yf, count=2)

    def right_click(self, xf=None, yf=None):
        self.click(xf, yf, button="right")

    def scroll(self, lines, xf=None, yf=None):
        """Positive lines scroll down, negative scroll up."""
        lines = check_scroll(lines)
        if xf is not None or yf is not None:
            self.move(xf, yf)
        self.send({"do": "scroll", "lines": lines})

    def type_text(self, text):
        text = check_text(text)
        self.send({"do": "type", "text": text}, wait=self.timeout + TYPE_WAIT * len(text))

    def keys(self, combo):
        self.send({"do": "keys", "keys": check_keys(combo)})


def wake(hands):
    """Wake a sleeping screen: one press of Shift (types nothing)."""
    hands.keys(["SHIFT"])


def unlock(hands, pin, sleep=time.sleep):
    """Wake the screen, wait for the lock screen, type the PIN and press Enter. Only call this once a person has
    approved it (another module does that); this file never calls it. The PIN is never written to any log."""
    pin = str(pin or "")
    if not pin:
        raise HandsError("There is no PIN to type.")
    check_text(pin)
    wake(hands)
    sleep(1.5)
    hands.type_text(pin)
    hands.keys(["ENTER"])


# ---------------- eyes: the HDMI capture stick ----------------

def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def find_capture(cfg=None, sys_root=SYS_V4L):
    """Which /dev/videoN is the capture stick. -> {"index", "device", "name"}. Raises HandsError with the reason."""
    cfg = cfg or {}
    want = cfg.get("hdmi_device")
    if want not in (None, ""):
        m = re.fullmatch(r"(?:/dev/video)?(\d+)", str(want).strip())
        if not m:
            raise HandsError(f"hdmi_device in config.json should be a number like 0 or a path like /dev/video0, not {want!r}.")
        i = int(m.group(1))
        return {"index": i, "device": f"/dev/video{i}", "name": _read(Path(sys_root) / f"video{i}" / "name") or "(set in config.json)"}
    root = Path(sys_root)
    if not root.is_dir():
        raise HandsError("No HDMI capture stick found: this computer has no video devices list (only Linux, like the "
                         "Pi, has one).")
    found = []
    for d in root.iterdir():
        m = re.fullmatch(r"video(\d+)", d.name)
        if not m:
            continue
        name = _read(d / "name")
        if any(word in name.lower() for word in NOT_A_STICK):
            continue
        if _read(d / "index") not in ("", "0"):
            continue                       # a capture stick has two video nodes; the second one carries no pictures
        good = any(word in name.lower() for word in LOOKS_LIKE_A_STICK)
        found.append((not good, int(m.group(1)), name))
    if not found:
        raise HandsError("No HDMI capture stick found. Plug it into one of the Pi's USB ports (the blue ones are "
                         "fastest), then try again.")
    found.sort()
    _, i, name = found[0]
    return {"index": i, "device": f"/dev/video{i}", "name": name or "unnamed video device"}


class Eyes:
    """The other computer's screen, through the capture stick."""

    def __init__(self, cfg=None, opener=None, finder=None):
        self.cfg = cfg or {}
        self.opener = opener or self._open_cv
        self.finder = finder or find_capture
        self.cap = None
        self.where = None
        self.lock = threading.Lock()

    @staticmethod
    def _open_cv(index):
        import cv2
        cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
        if not cap.isOpened():
            raise HandsError(f"The capture stick at /dev/video{index} wouldn't open. Is another program using it?")
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))    # most sticks only give 1080p as MJPG
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)                          # if 1920x1080 isn't offered, the stick
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)                         # keeps the nearest size it has
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def close(self):
        with self.lock:
            if self.cap is not None:
                try:
                    self.cap.release()
                except Exception:
                    pass
                self.cap = None

    def frame(self):
        """The screen right now, as a BGR numpy array. Raises HandsError with a plain reason."""
        with self.lock:
            if self.cap is None:
                self.where = self.finder(self.cfg)
                self.cap = self.opener(self.where["index"])
            self.cap.grab()                                   # throw away the picture waiting in the buffer: it's old
            ok, img = self.cap.read()
            if not ok or img is None:
                try:
                    self.cap.release()
                except Exception:
                    pass
                self.cap = None                               # open it fresh next time (it may have been unplugged)
                raise HandsError("The capture stick gave no picture. Is the other computer on, and is its HDMI cable "
                                 "plugged into the stick?")
            return img

    def jpeg(self, max_w=1280, quality=80):
        """The screen as JPEG bytes, shrunk to at most max_w pixels wide."""
        import cv2
        img = self.frame()
        h, w = img.shape[:2]
        if max_w and w > max_w:
            img = cv2.resize(img, (max_w, max(1, int(h * max_w / w))), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
        if not ok:
            raise HandsError("Couldn't turn the screen picture into a JPEG.")
        return buf.tobytes()


def find_text(frame, words, threads=4):
    """Boxes round words on the screen, as fractions: [{x, y, w, h, label}]. Uses the Pi's own word reader (photoread)."""
    if not photoread.available():
        raise HandsError("The word reader (indra-ocr) isn't installed on the Pi, so words on the screen can't be found.")
    import cv2
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    got = photoread.read_image(gray, threads)
    return photoread.find_text(got["lines"], words)


# ---------------- one shared set of eyes and hands ----------------
# Two copies would fight over the same capture stick and serial port, so everything uses these.

_shared = {}
_shared_lock = threading.Lock()


def get_eyes(cfg):
    key = ("eyes", str((cfg or {}).get("hdmi_device", "")))
    with _shared_lock:
        if key not in _shared:
            _shared[key] = Eyes(cfg)
        return _shared[key]


def get_hands(cfg):
    key = ("hands", (cfg or {}).get("pico_port") or "/dev/serial0")
    with _shared_lock:
        if key not in _shared:
            _shared[key] = Hands(cfg)
        return _shared[key]


def status(cfg, finder=None, hands=None):
    """{"eyes": {...}, "hands": {...}, "ready": bool}, each part with found True/False and a plain reason."""
    cfg = cfg or {}
    try:
        where = (finder or find_capture)(cfg)
        eyes = {"found": True, "device": where["device"], "name": where["name"], "reason": ""}
    except HandsError as e:
        eyes = {"found": False, "device": "", "name": "", "reason": str(e)}
    hands = hands if hands is not None else get_hands(cfg)
    try:
        hands.ping()
        hand = {"found": True, "port": hands.port, "reason": ""}
    except HandsError as e:
        hand = {"found": False, "port": hands.port, "reason": str(e)}
    return {"eyes": eyes, "hands": hand, "ready": eyes["found"] and hand["found"]}


# ---------------- the driver the agent layer uses ----------------

class Driver:
    """screenshot() -> JPEG bytes. act({"kind": ..., "x", "y", "text", "keys", "lines"}) -> {"ok": True, "kind"}.
    kind: click | double_click | right_click | move | scroll | type | keys. x and y are fractions (0..1) of the screen."""

    KINDS = ("click", "double_click", "right_click", "move", "scroll", "type", "keys")

    def __init__(self, cfg=None, eyes=None, hands=None):
        self.cfg = cfg or {}
        self.eyes = eyes if eyes is not None else get_eyes(self.cfg)
        self.hands = hands if hands is not None else get_hands(self.cfg)

    def screenshot(self, max_w=1280):
        return self.eyes.jpeg(max_w=max_w)

    def status(self):
        return status(self.cfg, hands=self.hands)

    def act(self, action):
        if not isinstance(action, dict):
            raise HandsError("An action must be a dict like {\"kind\": \"click\", \"x\": 0.5, \"y\": 0.5}.")
        kind = action.get("kind")
        x, y = action.get("x"), action.get("y")
        h = self.hands
        if kind == "click":
            h.click(x, y)
        elif kind == "double_click":
            h.double_click(x, y)
        elif kind == "right_click":
            h.right_click(x, y)
        elif kind == "move":
            if x is None or y is None:
                raise HandsError("move needs x and y.")
            h.move(x, y)
        elif kind == "scroll":
            h.scroll(action.get("lines"), x, y)
        elif kind == "type":
            h.type_text(action.get("text"))
        elif kind == "keys":
            h.keys(action.get("keys"))
        else:
            raise HandsError(f"Unknown action {str(kind)[:30]!r}. Use one of: {', '.join(self.KINDS)}.")
        return {"ok": True, "kind": kind}


def driver(cfg):
    """The eyes-and-hands interface for the agent layer: .screenshot() and .act(action). See Driver."""
    return Driver(cfg)


# ---------------- routes (look only, never act) ----------------

def _allowed(request):
    """The Pi's own screen, or a request carrying pi_token. app.py's middleware already checks this for every /api/
    route; it is checked again here because these pictures show another computer's screen."""
    if request.remote in ("127.0.0.1", "::1") and not any(h in request.headers for h in PROXY_HEADERS):
        return True
    token = (request.app.get("cfg") or {}).get("pi_token") or ""
    given = request.headers.get("Authorization", "")[7:]
    return bool(token) and secrets.compare_digest(given, token)


async def api_status(request):
    if not _allowed(request):
        return web.json_response({"error": "Only the Pi's own screen, or a phone with pi_token, can see this."}, status=403)
    got = await asyncio.to_thread(status, request.app.get("cfg") or {})
    return web.json_response(got)


async def api_frame(request):
    if not _allowed(request):
        return web.json_response({"error": "Only the Pi's own screen, or a phone with pi_token, can see this."}, status=403)
    cfg = request.app.get("cfg") or {}
    try:
        w = int(request.query.get("w", 1280))
    except ValueError:
        w = 1280
    try:
        jpg = await asyncio.to_thread(get_eyes(cfg).jpeg, max(160, min(1920, w)))
    except HandsError as e:
        return web.json_response({"error": str(e)}, status=503)
    return web.Response(body=jpg, content_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def _stop(app):
    with _shared_lock:
        for thing in _shared.values():
            thing.close()
        _shared.clear()


def setup(app, db):
    app.add_routes([
        web.get("/api/hdmi/status", api_status),
        web.get("/api/hdmi/frame.jpg", api_frame),
    ])
    app.on_cleanup.append(_stop)
