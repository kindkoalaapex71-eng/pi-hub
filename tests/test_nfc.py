# NFC shortcuts: a tag is set up, a tap does what it says, unknown tags can be linked, and taps only come from the Pi.
# The "reader" is the reader program's own loop fed pretend tag ids. No hardware, no brain. Everything is made up.

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import nfc  # noqa: E402
import nfc_reader  # noqa: E402


class NfcTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat

        async def no_brain(*a, **k):
            raise AssertionError("a tap must never call the brain")
        assistant.chat = no_brain

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        await super().asyncTearDown()

    async def add(self, **body):
        st, out = await self.call("POST", "/api/nfc", body)
        self.assertEqual(st, 200, out)
        return out, next(t for t in out["tags"] if t["name"] == body["name"])

    async def test_setting_up_tags(self):
        st, out = await self.call("GET", "/api/nfc")
        self.assertEqual((out["tags"], out["state"]), ([], {"reader": False, "reader_ever": False, "unknown": ""}))
        self.assertEqual(set(out["kinds"]), {"open", "app", "command", "clock", "wake"})
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        out, t = await self.add(name="Calc binder", uid="04:A2:1B:9C", kind="open", arg="calculus")
        self.assertEqual((t["uid"], t["arg"], t["does"]), ("04a21b9c", "Calculus", "Opens Calculus"))                   # the id is tidied, the class matched to its real name
        out, t2 = await self.add(name="Focus coaster", kind="command", arg="timer 25")
        self.assertEqual((t2["uid"], t2["does"]), (None, 'Runs "timer 25"'))                                            # no tag yet: set up now, link later
        for bad, why in (({"name": " ", "kind": "open", "arg": "school"}, "Give the tag a name"), ({"name": "X", "kind": "fly", "arg": "y"}, "Pick what the tag does"),
                         ({"name": "X", "kind": "open", "arg": "Underwater Basket Weaving"}, "no class or project"), ({"name": "X", "kind": "app", "arg": "../etc"}, "isn't one of the hub's apps"),
                         ({"name": "X", "kind": "command", "arg": "write my essay for me"}, "only run an instant command"), ({"name": "X", "kind": "clock", "arg": ""}, "Name what"),
                         ({"name": "X", "uid": "04a21b9c", "kind": "open", "arg": "school"}, 'already "Calc binder"'), ({"name": "X", "uid": "zz", "kind": "open", "arg": "school"}, "doesn't look like a tag id")):
            st, out = await self.call("POST", "/api/nfc", bad)
            self.assertEqual(st, 502, bad); self.assertIn(why, out["error"])
        out, t = await self.add(id=t["id"], name="Calc binder", uid="04a21b9c", kind="open", arg="school")              # editing keeps its own id
        self.assertEqual((len(out["tags"]), t["does"]), (2, "Opens School"))
        st, out = await self.call("POST", f"/api/nfc/{t2['id']}/delete", {})
        self.assertEqual([x["name"] for x in out["tags"]], ["Calc binder"])

    async def test_a_tap_does_what_the_tag_says(self):
        await self.call("POST", "/api/projects", {"name": "Deform", "kind": "research"})
        await self.call("POST", "/api/habits", {"title": "Drink water"})
        await self.add(name="Lab notebook", uid="aa01", kind="open", arg="Deform")
        await self.add(name="Water bottle", uid="aa02", kind="command", arg="done: water")
        await self.add(name="Desk coaster", uid="aa03", kind="command", arg="timer 25")
        await self.add(name="Sketchpad", uid="aa04", kind="app", arg="ink")
        _, clock = await self.add(name="Olympiad bench", uid="aa05", kind="clock", arg="Science Olympiad")
        st, ev = await self.call("GET", "/api/nfc/events")
        self.assertEqual(ev, {"events": [], "last": 0})

        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "AA:01"})
        self.assertEqual((out["go"], out["say"]), (["research", "Deform"], "Opening Deform"))
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "aa02"})
        self.assertEqual(out["say"], "Ticked for today: Drink water (1 day in a row).")
        st, hab = await self.call("GET", f"/api/habits?day={time.strftime('%Y-%m-%d')}")
        self.assertTrue(hab["habits"][0]["done"])
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "aa03"})
        self.assertEqual(out["result"]["timer"], 25)
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "aa04"})
        self.assertEqual(out["app"], "ink")
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "aa05"})
        self.assertEqual(out["say"], "Started Science Olympiad. Tap again when you stop.")
        with pi.db() as c:
            c.execute("UPDATE nfc_sessions SET start = start - 5400")                                                  # an hour and a half ago
        st, view = await self.call("GET", "/api/nfc")
        self.assertEqual(next(t for t in view["tags"] if t["id"] == clock["id"])["running"], "1 h 30 min")
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "aa05"})
        self.assertEqual(out["say"], "Stopped Science Olympiad: 1 h 30 min this time, 1 h 30 min in total.")
        st, view = await self.call("GET", "/api/nfc")
        bench = next(t for t in view["tags"] if t["id"] == clock["id"])
        self.assertEqual((bench["total"], bench["running"], bench["taps"]), ("1 h 30 min", "", 2))
        self.assertTrue(view["state"]["reader"])                                                                       # a tap came from the reader, so it's connected

        st, ev = await self.call("GET", "/api/nfc/events?after=0")                                                     # what the screens are told, in order
        self.assertEqual([e["name"] for e in ev["events"]], ["Lab notebook", "Water bottle", "Desk coaster", "Sketchpad", "Olympiad bench", "Olympiad bench"])
        st, ev2 = await self.call("GET", f"/api/nfc/events?after={ev['last']}")
        self.assertEqual(ev2["events"], [])
        st, fresh = await self.call("GET", "/api/nfc/events")                                                          # a screen that just opened doesn't replay old taps
        self.assertEqual((fresh["events"], fresh["last"]), ([], ev["last"]))
        st, out = await self.call("POST", f"/api/nfc/{clock['id']}/try", {})                                           # the Try button is the same as a tap
        self.assertIn("Started Science Olympiad", out["say"])
        await self.call("POST", "/api/projects/delete", {"name": "Deform"})
        with pi.db() as c:
            c.execute("DELETE FROM projects WHERE name = 'Deform'")
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "aa01"})
        self.assertIn("doesn't exist any more", out["say"])

    async def test_an_unknown_tag_can_be_linked_and_taps_only_come_from_the_pi(self):
        _, t = await self.add(name="Focus coaster", kind="command", arg="next")
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "04 BE EF 01"})
        self.assertEqual((out["kind"], out["uid"]), ("unknown", "04beef01"))
        st, view = await self.call("GET", "/api/nfc")
        self.assertEqual(view["state"]["unknown"], "04beef01")
        st, view = await self.call("POST", f"/api/nfc/{t['id']}/link", {"uid": view["state"]["unknown"]})
        self.assertEqual((view["tags"][0]["uid"], view["state"]["unknown"]), ("04beef01", ""))
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": "04beef01"})
        self.assertEqual((out["kind"], out["result"]["instant"]), ("command", True))
        _, other = await self.add(name="Other", kind="open", arg="school")
        st, out = await self.call("POST", f"/api/nfc/{other['id']}/link", {"uid": "04beef01"})
        self.assertEqual(st, 502); self.assertIn('already "Focus coaster"', out["error"])
        for path in ("/api/nfc/tap", "/api/nfc/reader"):                                                               # through the remote door: refused
            st, _ = await self.call_raw(path, {"uid": "04beef01"}, {"X-Forwarded-For": "100.64.0.9"})
            self.assertIn(st, (401, 403), path)
        st, out = await self.call("POST", "/api/nfc/tap", {"uid": ""})
        self.assertEqual(st, 502)

    async def call_raw(self, path, body, headers):
        async with self.http.post(self.base + path, json=body, headers=headers) as r:
            return r.status, await r.text()

    async def test_the_reader_program_with_pretend_tags(self):
        _, t = await self.add(name="Clock", uid="c0ffee01", kind="clock", arg="Robotics")
        self.assertIsNone(nfc_reader.read_uid())                                                                       # the placeholder reads nothing
        sent = []
        nfc_reader.tell = lambda path, body: sent.append((path, body)) or {"say": "ok"}
        feed = iter(["c0ffee01", "c0ffee01", "c0ffee01", None, "c0ffee01", "beef0002", None])                          # resting on the reader, lifted, tapped again, then another tag
        nfc_reader.loop(read=lambda: next(feed), pause=0, rounds=7)
        self.assertEqual(sent[0], ("/api/nfc/reader", {}))                                                             # it says hello first
        self.assertEqual([b["uid"] for p, b in sent if p == "/api/nfc/tap"], ["c0ffee01", "beef0002"])                 # a tag left on the reader counts once
        self.assertEqual(nfc.span(59 * 60), "59 min"); self.assertEqual(nfc.span(2 * 3600), "2 h"); self.assertEqual(nfc.clean_uid("04:A2-1b 9C"), "04a21b9c")


if __name__ == "__main__":
    unittest.main()
