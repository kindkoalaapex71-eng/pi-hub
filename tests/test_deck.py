# Macros, progress (XP, level, streak), the wake tag, things sent from the phone, and the pin placeholders.
# No brain and no hardware anywhere. Everything is made up.

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402
from test_assistant import Script, say  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import deck  # noqa: E402
import hardware  # noqa: E402


class DeckTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k) for k in ("pc_mac", "hw_buzz_pin", "hw_led_pins")}

        async def no_brain(*a, **k):
            raise AssertionError("this must not call the brain")
        assistant.chat = no_brain

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        for k, v in self.keep.items():
            pi.CFG.pop(k, None) if v is None else pi.CFG.__setitem__(k, v)
        await super().asyncTearDown()

    async def test_a_macro_runs_its_steps_in_order(self):
        await self.call("POST", "/api/habits", {"title": "Drink water"})
        st, out = await self.call("POST", "/api/macros", {"name": "Homework start", "steps": "todo: clear the desk\n\n  timer 25 \ndone: water"})
        self.assertEqual((st, out["macros"][0]["steps"]), (200, ["todo: clear the desk", "timer 25", "done: water"]))
        mid = out["macros"][0]["id"]
        for bad, why in (({"name": " ", "steps": "next"}, "Give the macro a name"), ({"name": "X", "steps": ""}, "at least one step"),
                         ({"name": "X", "steps": "write my essay"}, "isn't an instant command"), ({"name": "X", "steps": "ask: a\nask: b"}, "Only one ask step"),
                         ({"name": "X", "steps": "ask:"}, "needs a question"), ({"name": "X", "steps": "run homework start"}, "can't run another macro"),
                         ({"name": "X", "steps": "\n".join(["next"] * 9)}, "8 steps is the most"), ({"name": "homework START", "steps": "next"}, "already a macro")):
            st, out = await self.call("POST", "/api/macros", bad)
            self.assertEqual(st, 502, bad); self.assertIn(why, out["error"])
        st, out = await self.call("POST", "/api/assistant", {"text": "run homework"})
        self.assertEqual((out["instant"], out["macro"], out["timer"]), (True, "Homework start", 25))
        self.assertEqual(out["reply"].split("\n\n")[0], "todo: clear the desk\nAdded to your to-do list: clear the desk")
        self.assertIn("Ticked for today: Drink water", out["reply"])
        st, view = await self.call("GET", "/api/macros")
        self.assertEqual(view["macros"][0]["runs"], 1)
        # one ask step: handed to the screen, and skipped by a tag
        st, out = await self.call("POST", "/api/macros", {"id": mid, "name": "Homework start", "steps": ["tasks", "ask: what should I revise tonight?"]})
        self.assertEqual(len(out["macros"]), 1)
        st, out = await self.call("POST", "/api/assistant", {"text": "macro: homework start"})
        self.assertEqual(out["ask"], "what should I revise tonight?"); self.assertIn("Now asking the brain", out["reply"])
        st, view = await self.call("POST", "/api/nfc", {"name": "Desk tag", "uid": "aa01", "kind": "command", "arg": "run homework start"})
        st, tap = await self.call("POST", "/api/nfc/tap", {"uid": "aa01"})
        self.assertNotIn("ask", tap["result"]); self.assertIn("skipped: a tag never calls the brain", tap["say"])
        # words that only look like a macro go to the brain; a named one that's missing says so
        assistant.chat = Script(say("Sure, the chain rule is..."))
        st, out = await self.call("POST", "/api/assistant", {"text": "run me through the chain rule"})
        self.assertEqual(out["reply"], "Sure, the chain rule is...")
        st, out = await self.call("POST", "/api/assistant", {"text": "macro: nope"})
        self.assertIn('no macro called "nope"', out["reply"])
        st, out = await self.call("POST", f"/api/macros/{mid}/delete", {})
        self.assertEqual(out["macros"], [])

    async def test_progress_comes_only_from_things_that_happened(self):
        st, p = await self.call("GET", "/api/progress")
        self.assertEqual((p["xp"], p["level"], p["into"], p["need"], p["streak"], p["today"], p["recent"]), (0, 1, 0, 100, 0, 0, []))
        await self.call("POST", "/api/projects", {"name": "Bio", "kind": "school"})
        await self.call("POST", "/api/deadlines", {"project": "Bio", "title": "Lab report", "kind": "assignment", "due": time.time() + 86400})
        st, dl = await self.call("GET", "/api/deadlines")
        await self.call("POST", f"/api/deadlines/{dl['deadlines'][0]['id']}/done", {})                                  # 25
        await self.call("POST", "/api/assistant", {"text": "todo: buy tape"}); await self.call("POST", "/api/assistant", {"text": "done: tape"})      # 8
        await self.call("POST", "/api/habits", {"title": "Read"}); await self.call("POST", "/api/assistant", {"text": "done: read"})                  # 5
        pi.add_note("Bio", "note", "Mitosis"); pi.add_note("Bio", "source", "an imported file earns nothing")           # 2
        st, p = await self.call("POST", "/api/focus", {"mins": 25})                                                     # 10
        self.assertEqual((p["xp"], p["today"], p["streak"], p["level"]), (50, 50, 1, 1))
        self.assertEqual(p["week"][-1]["xp"], 50); self.assertEqual(sorted(e["xp"] for e in p["recent"]), [2, 5, 8, 10, 25])
        st, out = await self.call("POST", "/api/focus", {"mins": 25})                                                   # a second "finished" timer a moment later: no
        self.assertEqual(st, 502); self.assertIn("overlaps", out["error"])
        for bad in ({"mins": 0}, {"mins": 999}, {"mins": "lots"}):
            st, out = await self.call("POST", "/api/focus", bad)
            self.assertEqual(st, 502, bad)
        with pi.db() as c:                                                                                             # yesterday and the day before count toward the streak
            for days in (1, 2):
                c.execute("INSERT INTO focus_log (at, mins) VALUES (?, 50)", (time.time() - days * 86400,))
            c.execute("INSERT INTO focus_log (at, mins) VALUES (?, 50)", (time.time() - 5 * 86400,))                    # a gap: not part of it
        st, p = await self.call("GET", "/api/progress")
        self.assertEqual((p["xp"], p["streak"], p["level"], p["into"], p["need"]), (110, 3, 2, 10, 200))
        await self.call("POST", f"/api/deadlines/{dl['deadlines'][0]['id']}/done", {})                                  # un-finish it: its XP goes too
        st, p = await self.call("GET", "/api/progress")
        self.assertEqual(p["xp"], 85)
        self.assertEqual([deck.level_of(x)[0] for x in (0, 99, 100, 299, 300, 600)], [1, 1, 2, 2, 3, 4])

    async def test_a_wake_tag_a_drop_from_the_phone_and_pins_that_are_not_there(self):
        st, out = await self.call("POST", "/api/nfc", {"name": "PC card", "uid": "bb01", "kind": "wake"})
        self.assertEqual(out["tags"][0]["does"], "Wakes the PC")
        pi.CFG["pc_mac"] = ""
        st, tap = await self.call("POST", "/api/nfc/tap", {"uid": "bb01"})
        self.assertTrue(tap["bad"]); self.assertIn("network card address", tap["say"])
        sent = []
        real = pi.send_wake
        pi.send_wake = lambda: sent.append(1)
        try:
            st, tap = await self.call("POST", "/api/nfc/tap", {"uid": "bb01"})
        finally:
            pi.send_wake = real
        self.assertEqual((sent, tap["say"]), ([1], "Wake signal sent to the PC."))
        self.assertEqual(len(pi.magic_packet("3C:52:82:AB:CD:EF")), 102)

        st, ev = await self.call("GET", "/api/nfc/events?after=0")
        last = ev["last"]
        st, out = await self.call("POST", "/api/drop/ping", {"what": "link"})
        self.assertEqual(st, 200)
        st, ev = await self.call("GET", f"/api/nfc/events?after={last}")
        self.assertEqual([(e["kind"], e["say"]) for e in ev["events"]], [("drop", "From your phone: a link. It's in your inbox.")])
        st, out = await self.call("POST", "/api/drop/ping", {"what": "<script>"})
        self.assertEqual(st, 502)

        st, hw = await self.call("GET", "/api/hardware")
        self.assertEqual((hw["buzz"], hw["light"]), (False, False))                                                    # nothing wired: everything is a no-op
        self.assertFalse(hardware.buzz(pi.CFG)); self.assertFalse(hardware.light(pi.CFG, "school"))
        st, out = await self.call("POST", "/api/hardware/realm", {"realm": "school"})
        self.assertEqual(out, {"ok": False})
        pi.CFG.update({"hw_buzz_pin": 18, "hw_led_pins": [17, 27, 22]})
        st, hw = await self.call("GET", "/api/hardware")
        self.assertEqual((hw["buzz"], hw["light"]), (True, True))
        self.assertFalse(hardware.light(pi.CFG, "mars"))
        pi.CFG.update({"hw_buzz_pin": "eighteen", "hw_led_pins": [1, 2]})
        self.assertEqual(hardware._pins(pi.CFG), (None, None))


if __name__ == "__main__":
    unittest.main()
