# Things wired to the Pi's pins: a small vibration motor that buzzes on a tap, and a desk light strip that takes
# the colour of the realm you're in.
#
# PLACEHOLDER. Nothing is wired up yet and none of this has run on real pins. With no pins set in config.json (the
# default), every function here does nothing and says so, and the hub works exactly the same. The parts that touch
# the pins are short and marked, and use the gpiozero library that comes with Raspberry Pi OS.
#
#   config.json:  "hw_buzz_pin": 18                      a coin vibration motor through a transistor, on GPIO 18
#                 "hw_led_pins": [17, 27, 22]            a common-cathode RGB LED or a strip driver: red, green, blue
#
# The hub calls buzz() when a tag is tapped or something arrives from your phone, and light() when the realm on
# the Pi's own screen changes.

REALM_COLOURS = {"home": (0.25, 0.25, 0.3), "school": (0.1, 0.35, 1.0), "research": (0.1, 0.9, 0.5), "office": (1.0, 0.6, 0.05), "coding": (0.6, 0.3, 1.0)}
_parts = {}


def _pins(cfg):
    buzz = cfg.get("hw_buzz_pin")
    leds = cfg.get("hw_led_pins")
    return (int(buzz) if str(buzz or "").strip().isdigit() else None,
            [int(p) for p in leds] if isinstance(leds, list) and len(leds) == 3 and all(str(p).isdigit() for p in leds) else None)


def state(cfg):
    buzz, leds = _pins(cfg)
    return {"buzz": buzz is not None, "light": leds is not None, "ready": _gpio() is not None}


def _gpio():
    try:
        import gpiozero            # on Raspberry Pi OS; not on a PC
        return gpiozero
    except Exception:
        return None


def buzz(cfg, ms=60):
    """A short buzz. Returns True if a motor was actually driven."""
    pin, _ = _pins(cfg)
    gz = _gpio()
    if pin is None or gz is None:
        return False
    try:                                                    # --- the part that touches the pins (untested) ---
        motor = _parts.get(("buzz", pin)) or _parts.setdefault(("buzz", pin), gz.OutputDevice(pin))
        motor.blink(on_time=max(0.02, min(ms, 400)) / 1000, off_time=0.01, n=1, background=True)
        return True
    except Exception as e:
        print(f"[hardware] buzz failed: {e}")
        return False


def light(cfg, realm):
    """Set the desk light to a realm's colour. Returns True if a light was actually driven."""
    _, pins = _pins(cfg)
    gz = _gpio()
    if pins is None or gz is None or realm not in REALM_COLOURS:
        return False
    try:                                                    # --- the part that touches the pins (untested) ---
        led = _parts.get(("led", tuple(pins))) or _parts.setdefault(("led", tuple(pins)), gz.RGBLED(*pins))
        led.color = REALM_COLOURS[realm]
        return True
    except Exception as e:
        print(f"[hardware] light failed: {e}")
        return False


# ---------------- a buzz on your wrist ----------------
# PLACEHOLDER, untested: no watch has been picked yet. The hub buzzes anything on your own network that answers a
# web address, which is the simplest thing a screenless band can be: a small Wi-Fi board (an ESP32, say) with a
# vibration motor on a strap.
#   config.json:  "watch_url": "http://192.168.1.50/buzz"
# The hub calls  <watch_url>?pattern=300,120,300  (milliseconds on, off, on...). Only addresses on your own network
# are ever called. With no address set this does nothing.

WRIST = {"urgent": [300, 120, 300, 120, 500], "heads": [200], "tap": [60]}


def _wrist_url(cfg):
    import ipaddress
    from urllib.parse import urlsplit
    url = str(cfg.get("watch_url") or "").strip()
    host = (urlsplit(url).hostname or "").lower()
    if not url.startswith("http://") or not host:
        return ""
    if host.endswith((".local", ".lan")) or host == "localhost":
        return url
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return ""
    return url if ip.is_private or ip.is_loopback else ""


def wrist_state(cfg):
    return {"set": bool(_wrist_url(cfg))}


def wrist(cfg, pattern="heads"):
    """Buzz the watch, without waiting for it. Returns True if a buzz was sent on its way."""
    url = _wrist_url(cfg)
    if not url:
        return False
    import threading
    import urllib.request

    def send():
        try:                                                # --- the part that reaches the watch (untested) ---
            urllib.request.urlopen(url + ("&" if "?" in url else "?") + "pattern=" + ",".join(str(n) for n in WRIST.get(pattern, WRIST["heads"])), timeout=3).close()
        except Exception as e:
            print(f"[hardware] wrist buzz failed: {e}")
    threading.Thread(target=send, daemon=True).start()
    return True
