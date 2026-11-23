# Pi app tests: command parsing, model-output checks, reply filing, and a full
# Pi -> hub -> stand-in Chrome profiles run. No local model, Groq, office or Bluetooth needed.

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
os.environ["HUB_WATCH_INTERVAL"] = "0.05"
os.environ["HUB_WATCH_TIMEOUT"] = "3"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import hub  # noqa: E402
from test_hub import FakeProfile  # noqa: E402

TABS = ["main/gemini", "work/claude", "work/perplexity"]


class RuleTests(unittest.TestCase):
    def test_fan_out_by_voice(self):
        self.assertEqual(pi.rule_based("send gemini to claude and perplexity", TABS),
                         {"action": "relay", "from": "main/gemini", "to": ["work/claude", "work/perplexity"]})

    def test_single_relay_by_voice(self):
        self.assertEqual(pi.rule_based("relay gemini to claude", TABS),
                         {"action": "relay", "from": "main/gemini", "to": ["work/claude"]})

    def test_watch_by_voice(self):
        self.assertEqual(pi.rule_based("tell me when claude is done", TABS), {"action": "watch", "target": "work/claude"})
        self.assertEqual(pi.rule_based("watch nowhere", TABS)["action"], "unknown")


class UnderstandTests(unittest.IsolatedAsyncioTestCase):
    async def run_with_model(self, model_out, text="x"):
        async def fake(app, system, user):
            return model_out
        orig = pi.llm_json
        pi.llm_json = fake
        try:
            return await pi.understand(None, text, TABS)
        finally:
            pi.llm_json = orig

    async def test_model_fan_out_accepted(self):
        out = await self.run_with_model({"action": "relay", "from": "main/gemini", "to": ["work/claude", "work/perplexity"]})
        self.assertEqual((out["action"], out["to"]), ("relay", ["work/claude", "work/perplexity"]))

    async def test_model_single_string_destination_becomes_a_list(self):
        out = await self.run_with_model({"action": "relay", "from": "main/gemini", "to": "work/claude"})
        self.assertEqual(out["to"], ["work/claude"])

    async def test_model_invented_destination_refused(self):
        out = await self.run_with_model({"action": "relay", "from": "main/gemini", "to": ["work/claude", "work/chatgpt"]})
        self.assertEqual(out["action"], "unknown")

    async def test_model_source_as_destination_refused(self):
        out = await self.run_with_model({"action": "relay", "from": "main/gemini", "to": ["main/gemini"]})
        self.assertEqual(out["action"], "unknown")

    async def test_model_watch_needs_a_real_tab(self):
        self.assertEqual((await self.run_with_model({"action": "watch", "target": "work/claude"}))["action"], "watch")
        self.assertEqual((await self.run_with_model({"action": "watch", "target": "work/x"}))["action"], "unknown")

    async def test_model_down_falls_back_to_rules(self):
        out = await self.run_with_model(None, "send gemini to claude and perplexity")
        self.assertEqual((out["source"], out["to"]), ("rules", ["work/claude", "work/perplexity"]))


class EndToEnd(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pi.DB_FILE = Path(self.tmp.name) / "memory.db"
        pi.CFG.update(brain_dir=str(Path(self.tmp.name) / "brain"), backup_dir=str(Path(self.tmp.name) / "backups"), warm_up=False)
        hub.LOG_FILE = Path(self.tmp.name) / "relays.jsonl"
        hub.profiles.clear(); hub.pending.clear(); hub.watches.clear(); hub.waiting.clear()
        self.hub_server = TestServer(hub.make_app())
        await self.hub_server.start_server()
        hub_base = str(self.hub_server.make_url("")).rstrip("/")
        pi.CFG.update(hub_url=hub_base, hub_token="test-token", llm_url="http://127.0.0.1:9")  # nothing listens on 9: model is "down"
        self.pi_server = TestServer(pi.make_app())
        await self.pi_server.start_server()
        self.pi_base = str(self.pi_server.make_url("")).rstrip("/")
        self.http = ClientSession()
        self.a = FakeProfile("main", {"gemini": {"replies": ["Gemini findings"], "busy": False}})
        self.b = FakeProfile("work", {"claude": {"replies": ["old"], "busy": False}, "perplexity": {"replies": [], "busy": False}})
        await self.a.connect(self.http, hub_base)
        await self.b.connect(self.http, hub_base)
        while len(hub.profiles) < 2 or not all(p["tabs"] for p in hub.profiles.values()):
            await asyncio.sleep(0.02)

    async def asyncTearDown(self):
        for p in (self.a, self.b):
            await p.ws.close()
        await self.http.close()
        await self.pi_server.close()
        await self.hub_server.close()
        self.tmp.cleanup()

    async def call(self, method, path, body=None):
        async with self.http.request(method, self.pi_base + path, json=body) as r:
            return r.status, await r.json()

    async def test_voice_fan_out_then_both_replies_land_in_memory_once(self):
        _, a = await self.call("POST", "/api/command", {"text": "send gemini to claude and perplexity"})
        self.assertEqual(a["action"], "relay")
        _, item = await self.call("POST", "/api/relay", {"from": a["from"], "to": a["to"], "prefix": "Audit:", "project": "Science fair"})
        self.assertEqual(item["status"], "pending")
        status, sent = await self.call("POST", f"/api/relay/{item['id']}/confirm", {"project": "Science fair"})
        self.assertEqual(status, 200)
        for _ in range(150):
            _, st = await self.call("GET", "/api/hub/state")
            if len(st["watches"]) == 2 and all(w["status"] == "done" for w in st["watches"]):
                break
            await asyncio.sleep(0.02)
        _, st = await self.call("GET", "/api/hub/state")   # one more poll after done must not file twice
        _, st2 = await self.call("GET", "/api/hub/state")
        self.assertEqual(st2["newly_filed"], [])
        _, notes = await self.call("GET", "/api/notes?project=Science%20fair")
        kinds = sorted(n["kind"] for n in notes["notes"])
        self.assertEqual(kinds, ["relay", "reply", "reply"])
        relay_note = next(n for n in notes["notes"] if n["kind"] == "relay")
        self.assertIn("work/claude, work/perplexity", relay_note["text"])
        self.assertTrue(all("answer to: Audit:" in n["text"] for n in notes["notes"] if n["kind"] == "reply"))

    async def test_watch_through_the_pi(self):
        status, w = await self.call("POST", "/api/watch", {"target": "work/claude", "project": "TARS"})
        self.assertEqual((status, w["status"]), (200, "waiting"))
        await self.call("POST", f"/api/watches/{w['id']}/dismiss", {})
        _, st = await self.call("GET", "/api/hub/state")
        self.assertEqual(st["watches"], [])


if __name__ == "__main__":
    unittest.main()
