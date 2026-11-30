# Hub tests with stand-in Chrome profiles (no real browser, no real chat sites).
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest discover -s tests -v

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
os.environ["HUB_WATCH_INTERVAL"] = "0.05"
os.environ["HUB_WATCH_TIMEOUT"] = "3"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import hub  # noqa: E402

AUTH = {"Authorization": "Bearer test-token"}


class FakeProfile:
    """Acts like the extension in one Chrome profile. Each tab holds replies; sending
    makes the tab 'write' a reply over a few steps, like a real chat."""

    def __init__(self, name, tabs, write_steps=3, step=0.05):
        self.name, self.tabs, self.write_steps, self.step = name, tabs, write_steps, step
        self.sent = []

    async def connect(self, session, base):
        self.ws = await session.ws_connect(f"{base}/ws?profile={self.name}&token=test-token")
        await self.ws.send_json({"type": "tabs", "tabs": [{"name": n, "host": "x", "open": True} for n in self.tabs]})
        self.task = asyncio.create_task(self.loop())

    async def loop(self):
        async for msg in self.ws:
            cmd = msg.json()
            tab = self.tabs.get(cmd["tab"])
            if tab is None:
                out = {"ok": False, "error": f'No tab is registered as "{cmd["tab"]}" in this Chrome profile'}
            elif cmd["action"] == "grab":
                if not tab["replies"]:
                    out = {"ok": False, "error": "Couldn't find a reply"}
                else:
                    out = {"ok": True, "text": tab["replies"][-1], "busy": tab["busy"]}
            else:
                self.sent.append((cmd["tab"], cmd["text"], cmd["submit"]))
                if cmd["submit"]:
                    asyncio.create_task(self.write(tab, cmd["text"]))
                out = {"ok": True, "submitted": "button" if cmd["submit"] else "no"}
            await self.ws.send_json({"type": "result", "id": cmd["id"], **out})

    async def write(self, tab, prompt):
        tab["busy"] = True
        tab["replies"].append("")
        for i in range(self.write_steps):
            await asyncio.sleep(self.step)
            tab["replies"][-1] = f"answer to: {prompt[:20]} part {i + 1}"
        tab["busy"] = False


class HubTests(unittest.IsolatedAsyncioTestCase):
    HOLD = 0

    async def asyncSetUp(self):
        hub.profiles.clear(); hub.pending.clear(); hub.watches.clear(); hub.waiting.clear(); hub.cancelled_reqs.clear()
        self._hold, hub.HOLD_SECONDS = hub.HOLD_SECONDS, self.HOLD   # these tests check the plain (no-hold) behaviour
        self.addCleanup(setattr, hub, "HOLD_SECONDS", self._hold)
        self.tmp = tempfile.TemporaryDirectory()
        hub.LOG_FILE = Path(self.tmp.name) / "relays.jsonl"
        self.server = TestServer(hub.make_app())
        await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")
        self.http = ClientSession()
        self.a = FakeProfile("main", {"gemini": {"replies": ["Gemini's research summary"], "busy": False}})
        self.b = FakeProfile("work", {"claude": {"replies": ["old claude reply"], "busy": False},
                                      "perplexity": {"replies": [], "busy": False}})
        await self.a.connect(self.http, self.base)
        await self.b.connect(self.http, self.base)
        await self.wait_for(lambda: len(hub.profiles) == 2 and all(p["tabs"] for p in hub.profiles.values()))

    async def asyncTearDown(self):
        for p in (self.a, self.b):
            await p.ws.close()
        await self.http.close()
        await self.server.close()
        self.tmp.cleanup()

    async def wait_for(self, cond, timeout=3):
        end = asyncio.get_running_loop().time() + timeout
        while not cond():
            if asyncio.get_running_loop().time() > end:
                raise AssertionError("timed out waiting")
            await asyncio.sleep(0.02)

    async def call(self, method, path, body=None, headers=AUTH):
        async with self.http.request(method, self.base + path, json=body, headers=headers) as r:
            return r.status, await r.json()

    async def state(self):
        return (await self.call("GET", "/api/state"))[1]

    async def test_token_required(self):
        status, _ = await self.call("GET", "/api/state", headers={})
        self.assertEqual(status, 401)

    async def test_single_relay_still_works_with_a_plain_string(self):
        status, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": "work/claude", "prefix": "Audit:"})
        self.assertEqual((status, item["status"], item["to"]), (200, "pending", ["work/claude"]))
        self.assertEqual(item["text"], "Audit:\n\nGemini's research summary")
        status, sent = await self.call("POST", f"/api/pending/{item['id']}/confirm", {})
        self.assertEqual(status, 200)
        self.assertEqual(self.b.sent, [("claude", "Audit:\n\nGemini's research summary", True)])

    async def test_fan_out_sends_to_every_destination_and_collects_both_replies(self):
        _, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": ["work/claude", "work/perplexity"], "project": "TARS"})
        _, sent = await self.call("POST", f"/api/pending/{item['id']}/confirm", {})
        self.assertEqual([r["ok"] for r in sent["results"]], [True, True])
        self.assertEqual(sorted(t for t, _, _ in self.b.sent), ["claude", "perplexity"])
        await self.wait_for(lambda: len(hub.watches) == 2 and all(w["status"] == "done" for w in hub.watches.values()))
        st = await self.state()
        replies = {w["target"]: w["reply"] for w in st["watches"]}
        self.assertEqual(replies["work/claude"], "answer to: Gemini's research su part 3")   # the finished reply, not a partial one
        self.assertEqual(replies["work/perplexity"], "answer to: Gemini's research su part 3")
        self.assertTrue(all(w["project"] == "TARS" and w["relay_id"] == item["id"] for w in st["watches"]))
        self.assertNotIn("_baseline", st["watches"][0])

    async def test_one_bad_destination_does_not_block_the_others(self):
        _, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": ["work/claude", "ghost/tab"]})
        status, sent = await self.call("POST", f"/api/pending/{item['id']}/confirm", {})
        self.assertEqual(status, 200)
        by = {r["to"]: r for r in sent["results"]}
        self.assertTrue(by["work/claude"]["ok"])
        self.assertIn("not connected", by["ghost/tab"]["error"])

    async def test_all_destinations_failing_is_an_error(self):
        _, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": ["ghost/tab"]})
        status, body = await self.call("POST", f"/api/pending/{item['id']}/confirm", {})
        self.assertEqual(status, 502)
        self.assertIn("not connected", body["error"])

    async def test_source_cannot_be_a_destination(self):
        status, body = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": ["main/gemini", "work/claude"]})
        self.assertEqual(status, 502)
        self.assertIn("source", body["error"])

    async def test_unsent_text_is_not_watched(self):
        _, item = await self.call("POST", "/api/relay", {"from": "main/gemini", "to": "work/claude", "submit": False})
        await self.call("POST", f"/api/pending/{item['id']}/confirm", {})
        self.assertEqual(hub.watches, {})

    async def test_manual_watch_reports_when_the_next_reply_finishes(self):
        status, w = await self.call("POST", "/api/watch", {"target": "work/claude"})
        self.assertEqual((status, w["status"]), (200, "waiting"))
        await asyncio.sleep(0.2)
        self.assertEqual(hub.watches[w["id"]]["status"], "waiting")  # nothing new yet: old reply doesn't count
        asyncio.create_task(self.b.write(self.b.tabs["claude"], "typed by hand"))
        await self.wait_for(lambda: hub.watches[w["id"]]["status"] == "done")
        self.assertEqual(hub.watches[w["id"]]["reply"], "answer to: typed by hand part 3")

    async def test_watch_on_a_closed_tab_fails_clearly(self):
        status, body = await self.call("POST", "/api/watch", {"target": "work/nope"})
        self.assertEqual(status, 502)
        self.assertIn("No tab is registered", body["error"])

    async def test_dismiss_removes_a_watch(self):
        _, w = await self.call("POST", "/api/watch", {"target": "work/claude"})
        await self.call("POST", f"/api/watches/{w['id']}/dismiss", {})
        self.assertEqual((await self.state())["watches"], [])

    async def test_watch_times_out(self):
        hub.WATCH_TIMEOUT = 0.3
        try:
            _, w = await self.call("POST", "/api/watch", {"target": "work/claude"})
            await self.wait_for(lambda: hub.watches[w["id"]]["status"] == "timeout")
        finally:
            hub.WATCH_TIMEOUT = 3


if __name__ == "__main__":
    unittest.main()
