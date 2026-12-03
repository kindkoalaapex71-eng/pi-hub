# The touchscreen files: Home and the four realms are served by the Pi app, the classic screen moved to /classic,
# and nothing outside the ui folder can be fetched through the file route.

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession, web  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402

SCREENS = ["pi-hub-home-v6.html", "pi-hub-realm-school.html", "pi-hub-realm-research.html", "pi-hub-realm-office.html", "pi-hub-realm-coding.html"]


class UiFiles(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url="http://127.0.0.1:9", hub_token="test-token", llm_url="http://127.0.0.1:9", brain_dir=str(t / "brain"),
                      backup_dir=str(t / "backups"), warm_up=False, worker_idle=0.05, connector_tick=3600, pi_token="")
        self.server = TestServer(pi.make_app()); await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        await self.http.close(); await self.server.close(); self.tmp.cleanup()

    async def get(self, path):
        async with self.http.get(self.base + path) as r:
            return r.status, await r.text()

    async def test_home_is_the_new_screen_and_classic_still_works(self):
        st, text = await self.get("/")
        self.assertEqual(st, 200); self.assertIn("hub-realms.js", text)                # the one-app hub: Home plus the four realms
        for name in ("hub.js", "hub-realms.js", "hub.css", "hub-plus.js", "hub-office.js", "hub-x.js", "hub-a11y.js", "hub-a11y.css", "hub-finish.css", "hub-motion.css", "hub-motion.js", "hub-hold.js", "hub-map.js", "hub-worlds.css", "hub-worlds.js", "hub-t3.js", "hub-x.css"):
            st, _ = await self.get("/" + name)
            self.assertEqual(st, 200, name)
        self.assertIn("hub-x.js", text)                                                # the cartoon layer, which also starts the app
        for name in ("art-school.webp", "art-research.webp", "art-office.webp", "art-coding.webp", "art-buddy.webp", "art-idle.jpg", "art-assistant.webp", "art-face.webp", "art-island.webp"):   # its pictures
            async with self.http.get(self.base + "/" + name) as r:
                self.assertEqual((r.status, len(await r.read()) > 5000), (200, True), name)
        self.assertLess(text.index("hub-plus.js"), text.index("hub-x.js"))             # School pages, Graph and the keyboard load before the app starts
        for name in ("simple-keyboard/index.js", "simple-keyboard/index.css", "canvas-confetti/confetti.browser.js", "jsxgraph/jsxgraphcore.js", "jsxgraph/jsxgraph.css", "perfect-freehand/index.mjs"):
            async with self.http.get(self.base + "/vendor/" + name) as r:              # the libraries they use, served from this Pi
                self.assertEqual(r.status, 200, name)
                if name.endswith("js"):
                    self.assertIn("javascript", r.headers["Content-Type"], name)
        async with self.http.get(self.base + "/vendor/jsxgraph/../../app.py") as r:
            self.assertEqual(r.status, 404)
        st, text = await self.get("/v6")
        self.assertEqual(st, 200); self.assertIn("pihub-live.js", text)                # the earlier five-file screens are still reachable
        st, text = await self.get("/classic")
        self.assertEqual(st, 200); self.assertIn("Idea Lab", text)

    async def test_every_screen_loads_the_live_layer(self):
        for name in SCREENS:
            st, text = await self.get("/" + name)
            self.assertEqual(st, 200, name)
            self.assertIn('<script src="pihub-live.js"></script>', text, name)
        for name in ("pihub-live.js", "pihub-live.css"):
            st, _ = await self.get("/" + name)
            self.assertEqual(st, 200, name)

    async def test_only_ui_files_can_be_fetched(self):
        for path in ("/app.py", "/config.json", "/memory.db", "/pi-hub-nope.html", "/..%2Fapp.py", "/index.html"):
            st, _ = await self.get(path)
            self.assertEqual(st, 404, path)

    async def test_screens_talk_to_the_app_that_served_them(self):
        for name in ("pi-hub-realm-research.html", "pi-hub-realm-office.html"):
            text = (ROOT / "pi" / "ui" / name).read_text(encoding="utf-8")
            self.assertIn("location.protocol.indexOf('http') === 0) ? ''", text, name)
            self.assertNotIn("const PI_BASE = 'http://127.0.0.1:8800';", text, name)


class LearnHarnessLink(unittest.IsolatedAsyncioTestCase):
    """School > Study and Apps open LearnHarness (the AI tutor on the PC) through /api/learn."""
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url="http://127.0.0.1:9", hub_token="test-token", llm_url="http://127.0.0.1:9", brain_dir=str(t / "brain"),
                      backup_dir=str(t / "backups"), warm_up=False, worker_idle=0.05, connector_tick=3600, pi_token="", learn_url="")
        self.tutor = web.Application(); self.tutor.router.add_get("/", lambda r: web.Response(text="<title>Learning Harness</title>"))
        self.tutor_server = TestServer(self.tutor); await self.tutor_server.start_server()
        self.server = TestServer(pi.make_app()); await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        pi.CFG["learn_url"] = ""
        await self.http.close(); await self.server.close(); await self.tutor_server.close(); self.tmp.cleanup()

    async def learn(self):
        async with self.http.get(self.base + "/api/learn") as r:
            return r.status, await r.json()

    async def test_blank_setting_means_the_hub_pc_on_port_3000(self):
        st, d = await self.learn()
        self.assertEqual((st, d["url"]), (200, "http://127.0.0.1:3000"))

    async def test_placeholder_hub_means_not_set_up(self):
        pi.CFG["hub_url"] = "http://YOUR-PC.YOUR-TAILNET.ts.net:8794"
        _, d = await self.learn()
        self.assertEqual(d, {"url": "", "up": False})

    async def test_reports_when_the_tutor_is_up(self):
        pi.CFG["learn_url"] = str(self.tutor_server.make_url("")).rstrip("/") + "/"
        _, d = await self.learn()
        self.assertTrue(d["up"]); self.assertFalse(d["url"].endswith("/"))

    async def test_screen_has_the_way_in(self):
        async with self.http.get(self.base + "/hub.js") as r:
            js = await r.text()
        self.assertIn("function openLearn(realm, about)", js); self.assertIn('"/api/learn?realm="', js)
        async with self.http.get(self.base + "/hub-realms.js") as r:
            self.assertIn("Learn it with LearnHarness", await r.text())


if __name__ == "__main__":
    unittest.main()
