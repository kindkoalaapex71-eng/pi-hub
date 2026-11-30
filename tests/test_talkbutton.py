# The talk button: a real push button on a GPIO pin that starts and stops the mic. No pin is touched here: the button is
# a pretend one, and the clock is a number the test moves.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import talkbutton  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.tb = talkbutton.TalkButton(opener=lambda pin, on_change: object(), clock=self.clock)

    def press(self, down, after=0.0):
        self.clock.t += after
        return self.tb.feed(down)

    def test_holding_it_down_starts_and_letting_go_sends(self):
        self.assertEqual(self.press(True)["action"], "start")
        up = self.press(False, 2.0)
        self.assertEqual((up["action"], self.tb.mode, round(up["held_for"], 1)), ("stop", "idle", 2.0))

    def test_a_quick_tap_keeps_listening_until_the_next_press(self):
        self.press(True)
        self.assertEqual(self.press(False, 0.1)["action"], "latch")
        self.assertEqual(self.tb.mode, "latched")
        self.assertEqual(self.press(True, 5.0)["action"], "stop")
        self.assertEqual(self.press(False, 0.1)["action"], "none")       # letting go of the second press does nothing
        self.assertEqual(self.tb.mode, "idle")
        self.assertEqual(self.press(True, 1.0)["action"], "start")       # and the next press starts fresh

    def test_the_screen_giving_up_puts_the_button_back_to_the_start(self):
        self.press(True); self.press(False, 0.1)
        self.tb.reset()
        self.assertEqual(self.tb.mode, "idle")
        self.assertEqual(self.tb.events[-1]["source"], "screen")
        self.assertEqual(self.press(True, 1.0)["action"], "start")

    def test_pin_names(self):
        self.assertEqual([talkbutton.parse_pin(v) for v in ("17", 17, "GPIO17", " gpio 4 ", "", None)], [17, 17, 17, 4, None, None])
        for bad in ("banana", "0", "1", "40", "-3"):
            with self.assertRaises(ValueError):
                talkbutton.parse_pin(bad)

    def test_a_pin_that_cannot_be_opened_is_not_connected_and_says_why(self):
        def broken(pin, on_change):
            raise RuntimeError("pin is busy")
        tb = talkbutton.TalkButton(opener=broken)
        tb.connect(17)
        st = tb.state()
        self.assertEqual((st["connected"], st["pin"]), (False, 17))
        self.assertIn("busy", st["reason"])
        tb.connect(None)
        self.assertEqual(tb.state()["reason"], talkbutton.NO_PIN)


class RouteTests(Base):
    async def test_pretend_presses_reach_the_screen_through_the_wait_call(self):
        st, state = await self.call("GET", "/api/talkbutton")
        self.assertEqual((st, state["connected"]), (200, False))            # no pin on a test machine
        start = state["seq"]
        await self.call("POST", "/api/talkbutton/pretend", {"down": True})
        await self.call("POST", "/api/talkbutton/pretend", {"down": False})    # let go at once: a quick tap
        st, out = await self.call("GET", f"/api/talkbutton/wait?after={start}&timeout=0")
        self.assertEqual([(e["action"], e["source"]) for e in out["events"]], [("start", "pretend"), ("latch", "pretend")])
        self.assertEqual(out["state"]["mode"], "latched")
        st, quiet = await self.call("GET", f"/api/talkbutton/wait?after={out['state']['seq']}&timeout=0")
        self.assertEqual(quiet["events"], [])
        await self.call("POST", "/api/talkbutton/reset", {})
        self.assertEqual((await self.call("GET", "/api/talkbutton"))[1]["mode"], "idle")

    async def test_choosing_a_pin_is_saved_and_a_wrong_one_is_refused(self):
        st, bad = await self.call("POST", "/api/talkbutton/pin", {"pin": "banana"})
        self.assertEqual(st, 400)
        self.assertTrue(bad["error"])
        st, state = await self.call("POST", "/api/talkbutton/pin", {"pin": "GPIO17"})
        self.assertEqual((st, state["pin"]), (200, 17))
        with pi.db() as c:
            self.assertEqual(talkbutton.saved_pin(c, pi.CFG), 17)
        st, state = await self.call("POST", "/api/talkbutton/pin", {"pin": ""})
        self.assertEqual((state["pin"], state["connected"]), (None, False))
        with pi.db() as c:
            self.assertIsNone(talkbutton.saved_pin(c, {}))


if __name__ == "__main__":
    unittest.main()
