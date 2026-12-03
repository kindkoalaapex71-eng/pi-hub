# LearnHarness started by the hub (hub/learn_pc.py) and opened from the Pi (/api/learn?realm=).
# The tutor here is a ten-line stand-in web server; the real app, Node.js and Tailscale are never started.

import asyncio
import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import hub  # noqa: E402
import learn_pc as lp  # noqa: E402

STAND_IN = """
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"<title>LearnHarness</title>")
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[-1])), H).serve_forever()
"""


def free_ports(n):
    socks = [socket.socket() for _ in range(n)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        script = t / "tutor.py"
        script.write_text(STAND_IN, encoding="utf-8")
        self.old = (lp.DATA, lp.PORTS, lp.NODE, lp.SHARE, lp.MAX_RUNNING)
        lp.DATA, lp.NODE, lp.SHARE, lp.MAX_RUNNING = t / "data", [sys.executable, "-I", str(script)], False, 2
        lp.PORTS = dict(zip(("school", "research", "coding", "office"), free_ports(4)))
        lp._names.update(at=1e18, hosts=["test-pc"])         # no tailscale lookup

    async def asyncTearDown(self):
        for realm in list(lp.running):
            lp._stop(realm)
        lp.DATA, lp.PORTS, lp.NODE, lp.SHARE, lp.MAX_RUNNING = self.old
        lp._names.update(at=0.0, hosts=[])
        self.tmp.cleanup()

    async def until_up(self, realm):
        for _ in range(100):
            d = await lp.open_realm(realm)
            if d["up"]:
                return d
            await asyncio.sleep(0.1)
        self.fail(f"{realm} never came up")


class Seed(Base):
    def settings(self, realm):
        return json.loads((lp.DATA / realm / "settings.json").read_text(encoding="utf-8"))

    def test_each_realm_gets_its_own_look_and_locked_file_reading(self):
        for realm in lp.PORTS:
            lp.seed(realm)
            s = self.settings(realm)
            self.assertEqual(s["appearance"]["theme"], f"pi-hub-{realm}")
            self.assertEqual(s["agent"]["fileAccess"], {"restricted": True, "folders": []})
            theme = json.loads((lp.DATA / realm / "themes" / f"pi-hub-{realm}.json").read_text(encoding="utf-8"))
            self.assertEqual(len(theme["colors"]), 12)
            self.assertIn(theme["mode"], ("dark", "light"))

    def test_what_hari_changed_in_the_app_is_kept(self):
        lp.seed("school")
        p = lp.DATA / "school" / "settings.json"
        p.write_text(json.dumps({"appearance": {"theme": "ivory"}, "agent": {"fileAccess": {"restricted": False, "folders": []}}}), encoding="utf-8")
        lp.seed("school")
        s = self.settings("school")
        self.assertEqual(s["appearance"]["theme"], "ivory")
        self.assertFalse(s["agent"]["fileAccess"]["restricted"])

    def test_models_set_in_one_realm_reach_the_others(self):
        lp.seed("school")
        p = lp.DATA / "school" / "settings.json"
        s = self.settings("school")
        s["models"] = {"strong": {"model": "x"}}
        s["providers"] = {"claudeCode": True}
        p.write_text(json.dumps(s), encoding="utf-8")
        lp.seed("coding")
        c = self.settings("coding")
        self.assertEqual(c["models"], s["models"])
        self.assertEqual(c["providers"], s["providers"])
        self.assertEqual(c["appearance"]["theme"], "pi-hub-coding")


class Starting(Base):
    async def test_open_starts_it_and_then_says_up(self):
        first = await lp.open_realm("research")
        self.assertTrue(first["ok"])
        self.assertTrue(first["starting"] or first["up"])
        d = await self.until_up("research")
        self.assertEqual(d["port"], lp.PORTS["research"])
        self.assertEqual(len(lp.running), 1)                  # asking again didn't start a second one

    async def test_only_two_run_at_once_the_oldest_stops(self):
        await self.until_up("school")
        await self.until_up("research")
        await self.until_up("coding")
        self.assertEqual(sorted(lp.running), ["coding", "research"])
        self.assertFalse(await lp.is_up(lp.PORTS["school"]))

    async def test_not_built_says_what_to_run(self):
        lp.NODE = None
        old = lp.APP
        lp.APP = Path(self.tmp.name) / "no-app"
        try:
            d = await lp.open_realm("office")
        finally:
            lp.APP = old
        self.assertFalse(d["ok"])
        self.assertIn("build_learn.cmd", d["error"])

    async def test_unknown_realm_is_refused(self):
        with self.assertRaises(lp.LearnError):
            await lp.open_realm("moon")


class FromThePi(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        t = Path(self.tmp.name)
        self.hub_server = TestServer(hub.make_app())
        await self.hub_server.start_server()
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url=str(self.hub_server.make_url("")).rstrip("/"), hub_token="test-token", llm_url="http://127.0.0.1:9",
                      brain_dir=str(t / "brain"), backup_dir=str(t / "backups"), warm_up=False, worker_idle=0.05,
                      connector_tick=3600, pi_token="", learn_url="")
        self.server = TestServer(pi.make_app())
        await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        await self.http.close()
        await self.server.close()
        await self.hub_server.close()
        await super().asyncTearDown()

    async def learn(self, query):
        async with self.http.get(self.base + "/api/learn" + query) as r:
            return await r.json()

    async def test_a_realm_opens_its_own_tutor_with_the_topic_in_the_box(self):
        d = await self.learn("?realm=coding&topic=Help+me+understand+how+pi-hub+works")
        port = lp.PORTS["coding"]
        self.assertEqual(d["url"], f"http://127.0.0.1:{port}")
        self.assertEqual(d["open"], f"http://127.0.0.1:{port}/chat/new?topic=Help+me+understand+how+pi-hub+works")
        self.assertEqual(d["realm"], "coding")
        for _ in range(100):
            d = await self.learn("?realm=coding")
            if d["up"]:
                break
            await asyncio.sleep(0.1)
        self.assertTrue(d["up"])
        self.assertEqual(d["open"], d["url"] + "/")

    async def test_the_address_setting_still_wins(self):
        pi.CFG["learn_url"] = "http://127.0.0.1:9/"
        d = await self.learn("?realm=school")
        pi.CFG["learn_url"] = ""
        self.assertEqual(d, {"url": "http://127.0.0.1:9", "up": False})
        self.assertEqual(lp.running, {})

    async def test_an_older_hub_falls_back_to_port_3000(self):
        pi.CFG["hub_url"] = "http://127.0.0.1:9"
        d = await self.learn("?realm=school")
        self.assertEqual(d["url"], "http://127.0.0.1:3000")

    async def test_every_tab_row_has_the_way_in(self):
        async with self.http.get(self.base + "/hub.js") as r:
            js = await r.text()
        self.assertIn("function openLearn(realm, about)", js)
        self.assertIn('"tab learn"', js)
        self.assertIn('"/api/learn?realm="', js)


if __name__ == "__main__":
    unittest.main()
