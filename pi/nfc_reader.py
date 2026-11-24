# The NFC reader's side: a small program that runs next to the hub on the Pi and tells it which tag was tapped.
#
# PLACEHOLDER. There is no reader yet, so read_uid() below returns nothing. Everything around it is real: the
# loop, ignoring a tag that's still resting on the reader, the hello that makes "Reader connected" show in the
# NFC shortcuts app, and the call that tells the hub about a tap. When the reader arrives, read_uid() is the only
# part to fill in.
#
#   Try it with no reader:   python3 nfc_reader.py --pretend 04a21b9c
#   Run it for real (later): python3 nfc_reader.py
#
# Which reader, when you buy one (neither has been tried from here):
#   - PN532 board on the Pi's I2C pins: the adafruit-circuitpython-pn532 library; its read_passive_target() gives the id.
#   - ACR122U (USB): the nfcpy library; clf.connect(rdwr={"on-connect": ...}) gives tag.identifier.

import json
import os
import sys
import time
import urllib.error
import urllib.request

HUB = os.environ.get("PIHUB_URL", "http://127.0.0.1:8800")       # the hub on this same Pi; taps are only accepted from here
HELLO_EVERY = 30                    # seconds between "I'm here" messages
SAME_TAG_GAP = 3                    # a tag left on the reader counts once, then again only after this many seconds away


def read_uid():
    """Return the id of the tag on the reader right now as hex text (like "04a21b9c"), or None if there isn't one.

    PLACEHOLDER: no reader is wired up, so this always says "no tag". Replace the body with the reader's own call.
    """
    return None


def tell(path, body):
    req = urllib.request.Request(HUB + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"[nfc] couldn't reach the hub: {e}")
        return None


def loop(read=read_uid, pause=0.2, rounds=None):
    """Watch the reader. `read` and `rounds` are there so this can be tried without hardware."""
    last_uid, last_seen, last_hello, n = None, 0.0, 0.0, 0
    while rounds is None or n < rounds:
        n += 1
        now = time.time()
        if now - last_hello >= HELLO_EVERY:
            tell("/api/nfc/reader", {})
            last_hello = now
        uid = read()
        if uid:
            if uid != last_uid or now - last_seen > SAME_TAG_GAP:      # a new tag, or the same one lifted and put back
                out = tell("/api/nfc/tap", {"uid": uid})
                print(f"[nfc] {uid}: {(out or {}).get('say', 'no answer')}")
            last_uid, last_seen = uid, now
        time.sleep(pause)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--pretend":
        tell("/api/nfc/reader", {})
        print(tell("/api/nfc/tap", {"uid": sys.argv[2]}))
    else:
        print("[nfc] watching the reader (placeholder: no reader is wired up yet, so nothing will be read)")
        loop()
