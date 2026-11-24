# Devices and Ink: a gadget with its own key can press, send a note or send pen strokes, and nothing else.
# The "device" here is a plain web client standing in for an ESP32. Nothing real is contacted.

import sys
import unittest
from pathlib import Path

from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import devices  # noqa: E402


class DeviceTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.saved = pi.CFG.get("device_port")
        pi.CFG["device_port"] = 8801                       # "the door is open" for adding; the door itself is the test server below
        pi.BAD_KEYS.clear()
        self.door = TestServer(pi.device_app())
        await self.door.start_server()
        self.gate = str(self.door.make_url("")).rstrip("/")

    async def asyncTearDown(self):
        pi.CFG["device_port"] = self.saved or 0
        await self.door.close()
        await super().asyncTearDown()

    async def dev(self, method, path, key, body=None):
        async with self.http.request(method, self.gate + path, json=body, headers={"X-Device-Key": key} if key else {}) as r:
            return r.status, (await r.json() if "json" in r.headers.get("Content-Type", "") else await r.text())

    async def test_a_device_gets_a_key_once_and_can_only_do_three_things(self):
        pi.CFG["device_port"] = 0
        st, out = await self.call("POST", "/api/devices", {"name": "Pocket button", "kind": "button"})
        self.assertEqual(st, 502); self.assertIn("Open the device door first", out["error"])
        pi.CFG["device_port"] = 8801
        for body in ({"name": " ", "kind": "button"}, {"name": "X", "kind": "rocket"}):
            st, out = await self.call("POST", "/api/devices", body)
            self.assertEqual(st, 502)
        st, out = await self.call("POST", "/api/devices", {"name": "Pocket button", "kind": "button"})
        key = out["new"]["key"]
        self.assertTrue(key.startswith("dev_")); self.assertIn(key, out["new"]["code"]); self.assertIn(":8801", out["new"]["code"])
        compile(out["new"]["code"], "main.py", "exec")                                     # the starter code is at least valid Python
        st, again = await self.call("GET", "/api/devices")
        self.assertNotIn(key, str(again))                                                  # shown once, never again
        with pi.db() as c:
            self.assertNotIn(key, str([tuple(r) for r in c.execute("SELECT * FROM devices")]))     # only its fingerprint is kept

        st, out = await self.dev("POST", "/api/device/event", key, {"type": "button"})
        self.assertEqual((st, out["ok"]), (200, True))
        st, out = await self.dev("POST", "/api/device/event", key, {"type": "note", "text": "Buy copper tape"})
        self.assertEqual(out["did"], "in your inbox")
        st, inbox = await self.call("GET", "/api/inbox")
        self.assertEqual([(i["title"], i["text"]) for i in inbox["items"]], [("From Pocket button", "Buy copper tape")])
        for bad in ({"type": "delete_everything"}, {"type": "note", "text": " "}, {"type": "strokes", "strokes": []}, []):
            st, out = await self.dev("POST", "/api/device/event", key, bad)
            self.assertEqual(st, 400, bad)
        st, view = await self.call("GET", "/api/devices")
        self.assertEqual([(e["type"], e["name"]) for e in view["events"]], [("note", "Pocket button"), ("button", "Pocket button")])
        self.assertEqual(view["devices"][0]["last_event"], "Sent a note")
        for path in ("/api/notes", "/api/inbox", "/api/devices", "/api/logins/keeper", "/"):   # the device door leads nowhere else
            st, _ = await self.dev("GET", path, key)
            self.assertEqual(st, 404, path)

    async def test_wrong_keys_are_refused_and_slowed_down(self):
        st, _ = await self.dev("POST", "/api/device/event", "", {"type": "button"})
        self.assertEqual(st, 401)
        for _ in range(19):
            st, _ = await self.dev("GET", "/api/device/poll", "dev_guess")
            self.assertEqual(st, 401)
        st, _ = await self.dev("GET", "/api/device/poll", "dev_guess")
        self.assertEqual(st, 429)
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM device_events").fetchone()[0], 0)

    async def test_messages_for_a_device_are_picked_up_once_and_removal_cuts_it_off(self):
        st, out = await self.call("POST", "/api/devices", {"name": "Desk light", "kind": "other"})
        did, key = out["new"]["id"], out["new"]["key"]
        await self.call("POST", f"/api/devices/{did}/say", {"text": "blink twice"})
        st, view = await self.call("GET", "/api/devices")
        self.assertEqual(view["devices"][0]["waiting"], 1)
        st, out = await self.dev("GET", "/api/device/poll", key)
        self.assertEqual([m["text"] for m in out["messages"]], ["blink twice"])
        st, out = await self.dev("GET", "/api/device/poll", key)
        self.assertEqual(out["messages"], [])
        await self.call("POST", f"/api/devices/{did}/delete", {})
        st, _ = await self.dev("GET", "/api/device/poll", key)
        self.assertEqual(st, 401)

    async def test_a_pen_device_writes_onto_a_page(self):
        st, out = await self.call("POST", "/api/devices", {"name": "Mouse pen", "kind": "pen"})
        key = out["new"]["key"]
        self.assertIn("send_stroke", out["new"]["code"])
        st, out = await self.dev("POST", "/api/device/event", key, {"type": "strokes", "strokes": [{"p": [[10, 10], [50, 60], ["x", 1], [80, 2000]]}, {"p": []}, "junk"]})
        self.assertEqual(st, 200)
        st, pages = await self.call("GET", "/api/ink")
        self.assertEqual([(p["title"], p["strokes"]) for p in pages["pages"]], [("From Mouse pen", 1)])
        st, page = await self.call("GET", f"/api/ink/{pages['pages'][0]['id']}")
        self.assertEqual(page["page"]["strokes"][0]["p"], [[10.0, 10.0], [50.0, 60.0], [80.0, 2000.0]])     # the broken point was dropped
        self.assertGreaterEqual(page["page"]["height"], 2900)                                # the page grew to fit
        await self.dev("POST", "/api/device/event", key, {"type": "strokes", "strokes": [{"p": [[1, 1], [2, 2]]}]})
        st, pages = await self.call("GET", "/api/ink")
        self.assertEqual([(p["title"], p["strokes"]) for p in pages["pages"]], [("From Mouse pen", 2)])     # same page, not a new one each time


class InkTests(Base):
    async def test_pages_save_keep_history_and_can_go_back(self):
        st, out = await self.call("POST", "/api/ink", {})
        pid = out["page"]["id"]
        self.assertTrue(out["page"]["title"].startswith("Page from "))
        one = [{"c": "#1c2942", "s": 3.5, "p": [[10, 10, 0.4], [20, 25, 0.9]]}]
        st, out = await self.call("POST", f"/api/ink/{pid}", {"strokes": one, "title": "Chem notes"})
        self.assertEqual((st, out["page"]["title"]), (200, "Chem notes"))
        with pi.db() as c:
            devices.ink_save(c, pid, one + [{"p": [[30, 30], [40, 40]]}], now=out["page"]["updated"] + 400)        # a later save keeps what was there before
            devices.ink_save(c, pid, [{"p": [[1, 1], [2, 2]], "c": "javascript:alert(1)", "s": 999}], now=out["page"]["updated"] + 900)
        st, page = await self.call("GET", f"/api/ink/{pid}")
        self.assertEqual((page["page"]["strokes"][0]["c"], page["page"]["strokes"][0]["s"]), ("#1c2942", 40.0))    # odd values are tamed
        self.assertEqual([v["strokes"] for v in page["page"]["versions"]], [2, 1])
        st, back = await self.call("POST", f"/api/ink/{pid}/restore", {"version": page["page"]["versions"][1]["id"]})
        self.assertEqual(len(back["page"]["strokes"]), 1); self.assertEqual(back["page"]["strokes"][0]["p"][1], [20.0, 25.0, 0.9])
        st, bad = await self.call("POST", f"/api/ink/{pid}/restore", {"version": 99999})
        self.assertEqual(st, 502)
        st, out = await self.call("POST", f"/api/ink/{pid}/delete", {})
        self.assertEqual(out["pages"], [])
        st, gone = await self.call("GET", f"/api/ink/{pid}")
        self.assertEqual(st, 502)


if __name__ == "__main__":
    unittest.main()
