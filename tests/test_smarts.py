# The glue for Coco's learning features (pi/smarts.py): routes, the minute loop and the assistant's context hook.
# The hub on the PC is a fake. Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_smarts -v

import asyncio
import sqlite3
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import dreams  # noqa: E402
import nowdoing  # noqa: E402
import smarts  # noqa: E402


def make_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    @contextmanager
    def db():
        yield conn
        conn.commit()
    conn.execute("CREATE TABLE docs (project TEXT, kind TEXT, text TEXT, updated REAL, PRIMARY KEY (project, kind))")
    conn.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, kind TEXT DEFAULT 'general')")
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, text TEXT, created REAL)")
    conn.execute("INSERT INTO projects VALUES ('TARS', 'research')")
    import ideas
    import patterns
    ideas.init(conn)
    patterns.init(conn)
    return conn, db


class Glue(unittest.TestCase):
    def setUp(self):
        self.c, self.db = make_db()
        self.addCleanup(self.c.close)
        self.hub_calls = []

    def app(self, pc_on=True):
        app = web.Application()
        app["db"], app["cfg"] = self.db, {}

        async def hub(app, method, path, body=None, timeout=45):
            self.hub_calls.append(path)
            if path == "/api/activity/state":
                return {"on": pc_on, "watching": pc_on, "idle_secs": 30, "idle": False, "current": {"app": "code", "title": "x"}, "block": []}
            if path.startswith("/api/activity/spans"):
                t = time.time()
                return {"spans": [{"id": 1, "app": "code", "title": "train.py - TARS", "start": t - 1200, "end": t - 10}]}
            if path == "/api/activity/switch":
                return {"on": body["on"], "watching": body["on"]}
            raise RuntimeError("unexpected")
        app["hub_call"] = hub
        smarts.setup(app, self.db)
        return app

    def test_routes_and_step(self):
        app = self.app()

        async def run():
            await smarts.step(app)
            async with TestClient(TestServer(app)) as cl:
                now = await (await cl.get("/api/smarts/now")).json()
                self.assertTrue(now["pc"]["watching"])
                self.assertEqual(now["streak"]["project"], "TARS")
                self.assertNotIn("train.py", str(now["pc"]))               # the pill gets the app name, never the title
                r = await cl.post("/api/smarts/welcome/record", json={"kind": "tray", "key": "k1", "outcome": "acted"})
                self.assertTrue((await r.json())["ok"])
                w = await (await cl.get("/api/smarts/welcome")).json()
                self.assertEqual(w["kinds"][0]["kind"], "tray")
                s = await (await cl.get("/api/smarts/welcome/should?kind=tray")).json()
                self.assertEqual(s["show"], "yes")
                self.assertEqual(nowdoing.idle_minutes(app), 0.5)
                m = await (await cl.get("/api/smarts/morning")).json()
                self.assertEqual(set(m), {"idea", "lighter", "held"})
                bad = await cl.post("/api/smarts/lessons/decide", json={"id": 999, "what": "approve"})
                self.assertEqual(bad.status, 400)
                off = await (await cl.post("/api/smarts/now/switch", json={"on": False})).json()
                self.assertFalse(off["pc"]["on"])
        asyncio.run(run())
        self.assertEqual(self.c.execute("SELECT key FROM activity").fetchone()[0], "research/TARS")   # fed to patterns
        self.assertIn("TARS", smarts.context_text(self.c))

    def test_step_survives_a_dead_pc(self):
        app = self.app()

        async def dead(app, *a, **k):
            raise RuntimeError("PC off")
        app["hub_call"] = dead
        asyncio.run(smarts.step(app))                                       # no exception
        self.assertIsNone(nowdoing.idle_minutes(app))
        self.assertEqual(smarts.context_text(self.c), "")

    def test_assistant_context_line_uses_the_hook(self):
        import assistant
        with self.db() as c:
            smarts.init(c)
            c.execute("INSERT INTO dream_lessons (sig, text, kind, status) VALUES ('corr:short', 'Keep answers short.', 'style', 'approved')")
            c.execute("INSERT INTO dream_lessons (sig, text, kind, status) VALUES ('corr:long', 'Ramble.', 'style', 'proposed')")
            c.execute("CREATE TABLE IF NOT EXISTS assistant_memory (id INTEGER PRIMARY KEY, text TEXT, project TEXT DEFAULT '', created REAL)")
            line = assistant.context_line(c, "", "Home")
        self.assertIn("Keep answers short.", line)
        self.assertNotIn("Ramble", line)
        self.assertEqual(dreams.lessons_text(self.c).count("- "), 1)


if __name__ == "__main__":
    unittest.main()
