# HDMI eyes and Pico hands. No capture stick, serial port or Pico is touched: the serial port is a fake that answers
# with pico/code.py's own checking code, and the capture stick is a fake that hands back a made-up picture.

import asyncio
import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pi"))

import hdmihands  # noqa: E402
from hdmihands import HandsError  # noqa: E402


def load_pico():
    """pico/code.py loaded under another name ("code" is also a module in Python's own library). Its board-only parts
    sit in main(), which only runs when the CircuitPython "board" module exists, so nothing needs stubbing here."""
    spec = importlib.util.spec_from_file_location("pico_code", ROOT / "pico" / "code.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pico = load_pico()
KNOWN = {"CONTROL", "SHIFT", "ALT", "ENTER", "C", "V", "A", "TAB", "F5", "GUI", "DELETE"}


class FakePicoSerial:
    """Stands in for the UART: records every line written and answers the way code.py does."""

    def __init__(self, silent=False, stopped=False):
        self.lines = []
        self.out = []
        self.done = []
        self.silent = silent
        self.stopped = stopped
        self.limiter = pico.Limiter()
        self.closed = False

    def write(self, data):
        assert data.endswith(b"\n")
        self.lines.append(data)
        if self.silent:
            return len(data)
        reply = pico.respond(data.strip(), time.monotonic(), self.limiter, self.done.append, KNOWN.__contains__, self.stopped)
        self.out.append((json.dumps(reply) + "\n").encode())
        return len(data)

    def readline(self):
        return self.out.pop(0) if self.out else b""

    def reset_input_buffer(self):
        pass

    def close(self):
        self.closed = True

    def sent(self):
        return [json.loads(l) for l in self.lines]


def hands_with(fake, timeout=2.0):
    return hdmihands.Hands({"pico_port": "/dev/fake"}, opener=lambda port, baud: fake, timeout=timeout)


class PicoParserTests(unittest.TestCase):
    """pico/code.py's checking, run in ordinary Python."""

    def test_good_commands_parse(self):
        self.assertEqual(pico.parse('{"id":1,"do":"move","x":0,"y":32767}'), {"id": 1, "do": "move", "x": 0, "y": 32767})
        self.assertEqual(pico.parse(b'{"id":2,"do":"click"}'), {"id": 2, "do": "click", "button": "left", "count": 1})
        self.assertEqual(pico.parse('{"id":3,"do":"keys","keys":["control","c"]}', KNOWN.__contains__)["keys"], ["CONTROL", "C"])
        self.assertEqual(pico.parse('{"id":4,"do":"type","text":"hi\\nthere"}')["text"], "hi\nthere")

    def test_bad_commands_are_refused(self):
        bad = ['{"id":1,"do":"format_disk"}', '{"id":1,"do":"move","x":40000,"y":1}', '{"id":1,"do":"move","x":true,"y":1}',
               '{"id":1,"do":"click","button":"side"}', '{"id":1,"do":"click","count":3}', '{"id":1,"do":"scroll","lines":11}',
               '{"id":1,"do":"type","text":""}', json.dumps({"id": 1, "do": "type", "text": "x" * 501}),
               json.dumps({"id": 1, "do": "type", "text": "café"}), '{"id":1,"do":"keys","keys":["A","B","C","D","E"]}',
               '{"id":1,"do":"keys","keys":["NOPE"]}', "not json", "[1,2]", b"\xff\xfe"]
        for line in bad:
            with self.assertRaises(ValueError, msg=line):
                pico.parse(line, KNOWN.__contains__)

    def test_respond_keeps_the_id_and_the_rate_limit(self):
        lim = pico.Limiter()
        done = []
        for i in range(40):
            self.assertTrue(pico.respond('{"id":%d,"do":"ping"}' % i, 100.0, lim, done.append)["ok"])
        r = pico.respond('{"id":41,"do":"ping"}', 100.5, lim, done.append)
        self.assertEqual((r["id"], r["ok"]), (41, False))
        self.assertIn("too many", r["error"])
        self.assertTrue(pico.respond('{"id":42,"do":"ping"}', 101.01, lim, done.append)["ok"])     # a second later it's fine
        r = pico.respond('{"id":7,"do":"jump"}', 200.0, lim, done.append)
        self.assertEqual((r["id"], r["ok"]), (7, False))

    def test_the_stop_button_refuses_everything(self):
        done = []
        r = pico.respond('{"id":1,"do":"move","x":1,"y":1}', 1.0, pico.Limiter(), done.append, stopped=True)
        self.assertFalse(r["ok"])
        self.assertIn("stop button", r["error"])
        self.assertEqual(done, [])

    def test_mouse_report_bytes(self):
        self.assertEqual(pico.mouse_report(1, 32767, 0, -3), bytes([1, 0xFF, 0x7F, 0, 0, 0xFD]))
        self.assertEqual(len(pico.mouse_report(0, 99999, -5)), 6)
        self.assertEqual(pico.mouse_report(0, 99999, -5)[1:5], bytes([0xFF, 0x7F, 0, 0]))     # clamped to the screen

    def test_click_needs_a_move_first(self):
        sent = []

        class Mouse:
            def send_report(self, b):
                sent.append(b)
        hands = pico.PicoHands(None, None, Mouse(), None, lambda: False)
        with self.assertRaises(ValueError):
            hands.run({"do": "click", "button": "left", "count": 1})
        hands.run({"do": "move", "x": 100, "y": 200})
        hands.run({"do": "click", "button": "right", "count": 1})
        self.assertEqual([b[0] for b in sent], [0, 2, 0])


class HandsTests(unittest.TestCase):
    def test_fractions_scale_and_clamp(self):
        self.assertEqual(hdmihands.scale(0), 0)
        self.assertEqual(hdmihands.scale(1), 32767)
        self.assertEqual(hdmihands.scale(0.5), 16384)
        self.assertEqual(hdmihands.scale(-0.2), 0)
        self.assertEqual(hdmihands.scale(7), 32767)
        for bad in (None, "0.5", True, float("nan")):
            with self.assertRaises(HandsError):
                hdmihands.scale(bad)

    def test_commands_are_encoded_as_one_json_line(self):
        fake = FakePicoSerial()
        h = hands_with(fake)
        h.click(0.25, 0.75)
        h.double_click()
        h.right_click()
        h.scroll(3)
        h.type_text("hello\n")
        h.keys("control+c")
        self.assertTrue(h.ping())
        got = fake.sent()
        self.assertEqual([g["do"] for g in got], ["move", "click", "click", "click", "scroll", "type", "keys", "ping"])
        self.assertEqual((got[0]["x"], got[0]["y"]), (8192, 24575))
        self.assertEqual([g["id"] for g in got], list(range(1, 9)))
        self.assertEqual(got[2]["count"], 2)
        self.assertEqual(got[3]["button"], "right")
        self.assertEqual(got[6]["keys"], ["CONTROL", "C"])
        self.assertEqual(fake.lines[0], b'{"id":1,"do":"move","x":8192,"y":24575}\n')
        self.assertEqual(len(fake.done), 7)                                  # the pretend Pico did all but the ping

    def test_no_answer_is_a_plain_timeout(self):
        h = hands_with(FakePicoSerial(silent=True), timeout=0.2)
        t = time.monotonic()
        with self.assertRaises(HandsError) as e:
            h.ping()
        self.assertLess(time.monotonic() - t, 1.5)
        self.assertIn("didn't answer", str(e.exception))

    def test_the_pico_saying_no_becomes_an_error(self):
        h = hands_with(FakePicoSerial())
        with self.assertRaises(HandsError) as e:
            h.keys(["NOTAKEY"])                                              # a fine-looking name the Pico doesn't know
        self.assertIn("unknown key", str(e.exception))
        h2 = hands_with(FakePicoSerial(stopped=True))
        with self.assertRaises(HandsError) as e:
            h2.move(0.5, 0.5)
        self.assertIn("stop button", str(e.exception))

    def test_limits_are_checked_on_the_pi_before_sending(self):
        fake = FakePicoSerial()
        h = hands_with(fake)
        for bad in (lambda: h.type_text("x" * 501), lambda: h.type_text(""), lambda: h.type_text("tab\there"),
                    lambda: h.keys(["CONTROL", "ALT", "SHIFT", "DELETE", "A"]), lambda: h.keys([]), lambda: h.keys(["ctrl-c!"]),
                    lambda: h.scroll(11), lambda: h.scroll(1.5), lambda: h.click(button="side")):
            with self.assertRaises(HandsError):
                bad()
        self.assertEqual(fake.lines, [])
        h.type_text("x" * 500)                                               # exactly the limit is fine
        self.assertEqual(len(fake.lines), 1)

    def test_rate_limit_on_the_pi(self):
        fake = FakePicoSerial()
        h = hands_with(fake)
        for _ in range(40):
            h.ping()
        with self.assertRaises(HandsError) as e:
            h.ping()
        self.assertIn("Too many", str(e.exception))
        self.assertEqual(len(fake.lines), 40)

    def test_unlock_order(self):
        calls = []

        class Rec:
            def keys(self, combo):
                calls.append(("keys", list(combo)))

            def type_text(self, text):
                calls.append(("type", text))
        hdmihands.unlock(Rec(), "4821", sleep=lambda s: calls.append(("wait", s)))
        self.assertEqual(calls, [("keys", ["SHIFT"]), ("wait", 1.5), ("type", "4821"), ("keys", ["ENTER"])])
        with self.assertRaises(HandsError):
            hdmihands.unlock(Rec(), "")

    def test_unlock_over_the_fake_pico(self):
        fake = FakePicoSerial()
        hdmihands.unlock(hands_with(fake), 1234, sleep=lambda s: None)
        self.assertEqual([(g["do"], g.get("keys") or g.get("text")) for g in fake.sent()],
                         [("keys", ["SHIFT"]), ("type", "1234"), ("keys", ["ENTER"])])


class FakeCapture:
    def __init__(self, ok=True):
        self.ok = ok
        self.img = np.zeros((1080, 1920, 3), dtype=np.uint8)
        self.img[100:200, 100:400] = (255, 255, 255)
        self.released = False

    def grab(self):
        return True

    def read(self):
        return (True, self.img.copy()) if self.ok else (False, None)

    def release(self):
        self.released = True


STICK = {"index": 2, "device": "/dev/video2", "name": "USB Video: USB Video"}


class EyesTests(unittest.TestCase):
    def test_frame_and_jpeg(self):
        import cv2
        opened = []
        eyes = hdmihands.Eyes({}, opener=lambda i: opened.append(i) or FakeCapture(), finder=lambda cfg: STICK)
        self.assertEqual(eyes.frame().shape, (1080, 1920, 3))
        jpg = eyes.jpeg(max_w=640)
        self.assertEqual(jpg[:2], b"\xff\xd8")
        back = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(back.shape[:2], (360, 640))
        self.assertEqual(opened, [2])                                       # opened once, then kept

    def test_no_picture_is_a_plain_error(self):
        cap = FakeCapture(ok=False)
        eyes = hdmihands.Eyes({}, opener=lambda i: cap, finder=lambda cfg: STICK)
        with self.assertRaises(HandsError) as e:
            eyes.frame()
        self.assertIn("HDMI cable", str(e.exception))
        self.assertTrue(cap.released)

    def test_finding_the_stick(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name, dev, index in (("pispbe", "video0", "0"), ("rp1-cfe", "video1", "0"),
                                     ("USB Video: USB Video", "video3", "0"), ("USB Video: USB Video", "video4", "1")):
                (root / dev).mkdir()
                (root / dev / "name").write_text(name + "\n")
                (root / dev / "index").write_text(index + "\n")
            got = hdmihands.find_capture({}, sys_root=d)
            self.assertEqual((got["index"], got["device"], got["name"]), (3, "/dev/video3", "USB Video: USB Video"))
            self.assertEqual(hdmihands.find_capture({"hdmi_device": "/dev/video7"}, sys_root=d)["index"], 7)
            self.assertEqual(hdmihands.find_capture({"hdmi_device": 5}, sys_root=d)["device"], "/dev/video5")
            with self.assertRaises(HandsError):
                hdmihands.find_capture({"hdmi_device": "the stick"}, sys_root=d)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(HandsError) as e:
                hdmihands.find_capture({}, sys_root=d)
            self.assertIn("Plug it into", str(e.exception))

    def test_find_text_uses_photoread(self):
        import photoread
        seen = {}
        old = photoread.available, photoread.read_image
        try:
            photoread.available = lambda: True
            photoread.read_image = lambda gray, threads=4: seen.update(shape=gray.shape) or {
                "text": "Sign in", "lines": [{"x": 0.1, "y": 0.2, "w": 0.2, "h": 0.05, "text": "Sign in", "conf": 0.9}], "ms": 1}
            boxes = hdmihands.find_text(FakeCapture().img, "sign in")
        finally:
            photoread.available, photoread.read_image = old
        self.assertEqual(seen["shape"], (1080, 1920))                       # turned grey before reading
        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0]["label"], "sign in")


class StatusAndDriverTests(unittest.TestCase):
    def test_nothing_plugged_in_gives_plain_reasons(self):
        with tempfile.TemporaryDirectory() as d:
            def no_port(port, baud):
                raise HandsError(f"There is no serial port at {port}.")
            hands = hdmihands.Hands({"pico_port": "/dev/serial0"}, opener=no_port)
            got = hdmihands.status({}, finder=lambda cfg: hdmihands.find_capture(cfg, sys_root=d), hands=hands)
        self.assertFalse(got["ready"])
        self.assertFalse(got["eyes"]["found"])
        self.assertIn("No HDMI capture stick", got["eyes"]["reason"])
        self.assertFalse(got["hands"]["found"])
        self.assertIn("/dev/serial0", got["hands"]["reason"])

    def test_on_a_pc_status_still_answers(self):
        got = hdmihands.status({"pico_port": str(ROOT / "no-such-port")}, hands=hdmihands.Hands({"pico_port": str(ROOT / "no-such-port")}))
        self.assertFalse(got["ready"])
        self.assertTrue(got["eyes"]["reason"] and got["hands"]["reason"])

    def test_all_plugged_in_is_ready(self):
        got = hdmihands.status({}, finder=lambda cfg: STICK, hands=hands_with(FakePicoSerial()))
        self.assertTrue(got["ready"])
        self.assertEqual(got["eyes"]["name"], "USB Video: USB Video")

    def test_driver_screenshot_and_act(self):
        fake = FakePicoSerial()
        eyes = hdmihands.Eyes({}, opener=lambda i: FakeCapture(), finder=lambda cfg: STICK)
        drv = hdmihands.Driver({}, eyes=eyes, hands=hands_with(fake))
        self.assertEqual(drv.screenshot()[:2], b"\xff\xd8")
        self.assertEqual(drv.act({"kind": "click", "x": 0.5, "y": 0.5}), {"ok": True, "kind": "click"})
        drv.act({"kind": "double_click", "x": 0.1, "y": 0.1})
        drv.act({"kind": "right_click"})
        drv.act({"kind": "scroll", "lines": -2, "x": 0.5, "y": 0.5})
        drv.act({"kind": "type", "text": "abc"})
        drv.act({"kind": "keys", "keys": ["CONTROL", "V"]})
        drv.act({"kind": "move", "x": 1, "y": 0})
        self.assertEqual([g["do"] for g in fake.sent()],
                         ["move", "click", "move", "click", "click", "move", "scroll", "type", "keys", "move"])
        for bad in ({"kind": "drag"}, {"kind": "move", "x": 0.5}, "click", {"kind": "type", "text": "x" * 600}):
            with self.assertRaises(HandsError):
                drv.act(bad)


class FakeRequest:
    def __init__(self, remote="127.0.0.1", headers=None, cfg=None, query=None):
        self.remote = remote
        self.headers = headers or {}
        self.app = {"cfg": cfg or {}}
        self.query = query or {}


class RouteTests(unittest.TestCase):
    def test_who_may_look(self):
        self.assertTrue(hdmihands._allowed(FakeRequest()))
        self.assertFalse(hdmihands._allowed(FakeRequest(headers={"X-Forwarded-For": "1.2.3.4"})))             # via tailscale serve
        self.assertFalse(hdmihands._allowed(FakeRequest(remote="100.1.2.3")))                                 # no token set
        self.assertFalse(hdmihands._allowed(FakeRequest(remote="100.1.2.3", cfg={"pi_token": "abc"},
                                                        headers={"Authorization": "Bearer nope"})))
        self.assertTrue(hdmihands._allowed(FakeRequest(remote="100.1.2.3", cfg={"pi_token": "abc"},
                                                       headers={"Authorization": "Bearer abc"})))

    def test_frame_route_refuses_strangers_and_explains_a_missing_stick(self):
        r = asyncio.run(hdmihands.api_frame(FakeRequest(remote="100.1.2.3")))
        self.assertEqual(r.status, 403)
        r = asyncio.run(hdmihands.api_frame(FakeRequest(cfg={"hdmi_device": "/dev/video99"})))
        self.assertEqual(r.status, 503)
        hdmihands._shared.clear()

    def test_only_look_routes_are_added(self):
        from aiohttp import web
        app = web.Application()
        hdmihands.setup(app, None)
        routes = sorted((r.method, r.resource.canonical) for r in app.router.routes() if r.method != "HEAD")
        self.assertEqual(routes, [("GET", "/api/hdmi/frame.jpg"), ("GET", "/api/hdmi/status")])


if __name__ == "__main__":
    unittest.main()
