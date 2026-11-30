# Now doing: the PC activity sensor (hub/activity_pc.py) and the Pi side that reads it (pi/nowdoing.py).
# Windows is never asked here: the foreground-window and idle readers are stubbed with fake samples.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_nowdoing -v

import asyncio
import datetime
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

import activity_pc  # noqa: E402
import nowdoing  # noqa: E402

DAY = 86400
T0 = time.mktime((2026, 11, 20, 19, 0, 0, 0, 0, -1))


def pi_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    @contextmanager
    def db():
        yield conn
        conn.commit()
    conn.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, kind TEXT DEFAULT 'general')")
    conn.execute("CREATE TABLE mystuff (key TEXT PRIMARY KEY, project TEXT, note_id INTEGER, type TEXT, place TEXT, hash TEXT, added REAL)")
    conn.execute("CREATE TABLE vault_links (id INTEGER PRIMARY KEY, url TEXT, title TEXT, project TEXT)")
    conn.execute("CREATE TABLE missions (project TEXT PRIMARY KEY, goal TEXT, status TEXT DEFAULT 'active', created REAL, updated REAL)")
    for name, kind in (("TARS", "research"), ("AP Chemistry", "school"), ("Kind Koalas Office", "office"), ("General", "general")):
        conn.execute("INSERT INTO projects VALUES (?,?)", (name, kind))
    conn.execute("INSERT INTO mystuff (key, project, place) VALUES ('C:/work/respsense_model.py', 'TARS', 'pc')")
    conn.execute("INSERT INTO vault_links (url, title, project) VALUES ('https://x', 'Titration lab handout', 'AP Chemistry')")
    nowdoing.init(conn)
    return conn, db


class Privacy(unittest.TestCase):
    def test_block_list(self):
        self.assertEqual(activity_pc.clean("C:\\Windows\\notepad.exe", "diary.txt - Notepad"), ("notepad", ""))
        self.assertEqual(activity_pc.clean("C:\\Program Files\\Bitwarden\\Bitwarden.exe", "My vault"), ("bitwarden", ""))
        self.assertEqual(activity_pc.clean("chrome.exe", "New Incognito Tab - Google Chrome"), ("chrome", ""))
        self.assertEqual(activity_pc.clean("msedge.exe", "InPrivate - Microsoft Edge"), ("msedge", ""))
        self.assertEqual(activity_pc.clean("chrome.exe", "Chase Bank - Accounts"), ("chrome", ""))
        self.assertEqual(activity_pc.clean("chrome.exe", "TARS notes - Google Docs", block=["tars notes"]), ("chrome", ""))
        self.assertEqual(activity_pc.clean("Code.exe", "train.py - TARS - Visual Studio Code"), ("code", "train.py - TARS - Visual Studio Code"))

    def test_capture_stores_app_only_for_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            s = activity_pc.Sensor(Path(d) / "a.db", Path(d) / "s.json", read=lambda: ("notepad.exe", "secret plans"), idle=lambda: 1.0)
            activity_pc.save_settings({"on": True}, s.settings_path)
            s.sample(T0)
            rows = activity_pc.spans(s.db())
            self.assertEqual([(r["app"], r["title"]) for r in rows], [("notepad", "")])
            self.assertNotIn("secret", str(s.state(T0)))
            s.db().close()

    def test_off_by_default_and_pause(self):
        with tempfile.TemporaryDirectory() as d:
            s = activity_pc.Sensor(Path(d) / "a.db", Path(d) / "s.json", read=lambda: ("code.exe", "x"), idle=lambda: 0.0)
            self.assertFalse(s.settings()["on"])
            self.assertIsNone(s.sample(T0))
            self.assertEqual(activity_pc.spans(s.db()), [])
            activity_pc.save_settings({"on": True, "paused_until": T0 + 600}, s.settings_path)
            self.assertIsNone(s.sample(T0))
            self.assertFalse(s.state(T0)["watching"])
            self.assertIsNotNone(s.sample(T0 + 601))
            s.db().close()

    def test_idle_is_not_activity(self):
        with tempfile.TemporaryDirectory() as d:
            s = activity_pc.Sensor(Path(d) / "a.db", Path(d) / "s.json", read=lambda: ("code.exe", "x"), idle=lambda: 900.0)
            activity_pc.save_settings({"on": True}, s.settings_path)
            self.assertIsNone(s.sample(T0))
            self.assertTrue(s.state(T0)["idle"])
            self.assertEqual(activity_pc.spans(s.db()), [])
            s.db().close()


class Spans(unittest.TestCase):
    def setUp(self):
        self.c = activity_pc.connect(":memory:")
        self.addCleanup(self.c.close)

    def test_merging(self):
        for i in range(4):
            activity_pc.record(self.c, "code.exe", "train.py - TARS", T0 + i * 15)
        activity_pc.record(self.c, "chrome.exe", "Docs", T0 + 60)
        activity_pc.record(self.c, "code.exe", "train.py - TARS", T0 + 75)       # back again: a new span
        activity_pc.record(self.c, "code.exe", "train.py - TARS", T0 + 500)      # long gap: a new span
        rows = activity_pc.spans(self.c)
        self.assertEqual([(r["app"], r["start"] - T0, r["end"] - T0) for r in rows],
                         [("code", 0, 45), ("chrome", 60, 60), ("code", 75, 75), ("code", 500, 500)])

    def test_retention(self):
        activity_pc.record(self.c, "code.exe", "old", T0 - 15 * DAY)
        activity_pc.record(self.c, "code.exe", "new", T0)
        self.assertEqual(activity_pc.purge(self.c, T0), 1)
        self.assertEqual([r["title"] for r in activity_pc.spans(self.c)], ["new"])

    def test_today_by_app(self):
        activity_pc.record(self.c, "code.exe", "a", T0)
        activity_pc.record(self.c, "code.exe", "a", T0 + 30)
        got = activity_pc.today(self.c, T0 + 60)
        self.assertEqual(got[0]["app"], "code")


class HubRoutes(unittest.TestCase):
    def test_switch_pause_spans_forget(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        with tempfile.TemporaryDirectory() as d:
            old = activity_pc.SENSOR
            activity_pc.SENSOR = activity_pc.Sensor(Path(d) / "a.db", Path(d) / "s.json", read=lambda: ("code.exe", "train.py - TARS"), idle=lambda: 3.0)
            try:
                async def run():
                    w = web.Application()
                    w.add_routes(activity_pc.routes())
                    async with TestClient(TestServer(w)) as cl:
                        st = await (await cl.get("/api/activity/state")).json()
                        self.assertFalse(st["on"])
                        st = await (await cl.post("/api/activity/switch", json={"on": True})).json()
                        self.assertTrue(st["watching"])
                        activity_pc.SENSOR.sample()
                        sp = (await (await cl.get("/api/activity/spans?since=0")).json())["spans"]
                        self.assertEqual(sp[0]["title"], "train.py - TARS")
                        st = await (await cl.post("/api/activity/pause", json={"minutes": 30})).json()
                        self.assertFalse(st["watching"])
                        await cl.post("/api/activity/block", json={"words": ["Diary", "diary", ""]})
                        self.assertEqual(activity_pc.SENSOR.settings()["block"], ["diary"])
                        await cl.post("/api/activity/forget", json={})
                        self.assertEqual((await (await cl.get("/api/activity/spans")).json())["spans"], [])
                asyncio.run(run())
            finally:
                activity_pc.SENSOR.db().close()
                activity_pc.SENSOR = old

    def test_hub_app_has_the_routes(self):
        src = (ROOT / "hub" / "hub.py").read_text(encoding="utf-8")
        self.assertIn("activity_pc.setup(app)", src)


class PiSide(unittest.TestCase):
    def setUp(self):
        self.c, self.db = pi_db()
        self.addCleanup(self.c.close)

    def test_classifier(self):
        cat = nowdoing.catalog(self.c)
        self.assertEqual(nowdoing.classify("train.py - TARS - Visual Studio Code", "code", cat), "TARS")
        self.assertEqual(nowdoing.classify("respsense_model.py - Visual Studio Code", "code", cat), "TARS")
        self.assertEqual(nowdoing.classify("Titration lab handout - Google Docs", "chrome", cat), "AP Chemistry")
        self.assertEqual(nowdoing.classify("ap chemistry unit 4", "chrome", cat), "AP Chemistry")
        self.assertEqual(nowdoing.classify("YouTube", "chrome", cat), "")
        self.assertEqual(nowdoing.classify("starsky.txt", "code", cat), "")        # 'tars' inside a word doesn't count

    def _spans(self, project_title, minutes, end):
        out, t, i = [], end - minutes * 60, 1
        while t < end:
            out.append({"id": i, "app": "code", "title": project_title, "start": t, "end": min(t + 300, end)})
            t += 300
            i += 1
        return out

    def test_streak_facts_patterns_and_offer(self):
        now = T0 + 3600
        nowdoing.store(self.c, self._spans("train.py - TARS", 50, now), now=now)
        s = nowdoing.streak(self.c, now)
        self.assertEqual((s["project"], s["minutes"]), ("TARS", 50))
        fact = nowdoing.facts_text(self.c, now)
        self.assertIn("TARS for about 50 minutes", fact)
        self.assertNotIn("train.py", fact)                                        # never a title
        logged = []
        self.assertTrue(nowdoing.feed_patterns(self.c, now, log=lambda c, k, key, t: logged.append((k, key)) or True))
        self.assertEqual(logged, [("open", "research/TARS")])
        self.assertIsNone(nowdoing.maybe_offer(self.c, now))                    # 50 min in: too late to offer, and no mission
        self.c.execute("INSERT INTO missions (project, created, updated) VALUES ('TARS', 0, 0)")
        start = T0
        self.c.execute("DELETE FROM nowdoing_spans")
        nowdoing.store(self.c, self._spans("train.py - TARS", 5, start + 300), now=start + 300)
        o = nowdoing.maybe_offer(self.c, start + 300, ask=lambda k, ctx: ("yes", ""))
        self.assertEqual((o["project"], o["state"]), ("TARS", "new"))
        self.assertIsNone(nowdoing.maybe_offer(self.c, start + 360, ask=lambda k, ctx: ("yes", "")))   # once, not every minute
        self.assertEqual(len(nowdoing.offers(self.c, start + 360)), 1)

    def test_office_never_named(self):
        now = T0 + 3600
        nowdoing.store(self.c, self._spans("Kind Koalas Office budget", 30, now), now=now)
        self.assertEqual(nowdoing.streak(self.c, now)["project"], "Kind Koalas Office")
        self.assertEqual(nowdoing.facts_text(self.c, now), "")

    def test_retention_on_pi(self):
        nowdoing.store(self.c, [{"id": 1, "app": "code", "title": "TARS", "start": T0 - 20 * DAY, "end": T0 - 20 * DAY + 60},
                                {"id": 2, "app": "code", "title": "TARS", "start": T0, "end": T0 + 60}], now=T0)
        self.assertEqual([r["pc_id"] for r in self.c.execute("SELECT pc_id FROM nowdoing_spans")], [2])
        self.c.execute("UPDATE nowdoing_spans SET end = ?", (T0 - 15 * DAY,))
        self.assertEqual(nowdoing.purge(self.c, T0), 1)

    def test_late_nights(self):
        today = datetime.datetime(2026, 11, 20, 8, 0)
        for back, hh, mm in ((1, 0, 40), (2, 1, 10), (3, 23, 55)):
            d = today - datetime.timedelta(days=back - 1) if hh < 5 else today - datetime.timedelta(days=back)
            t = datetime.datetime(d.year, d.month, d.day, hh, mm).timestamp()
            self.c.execute("INSERT INTO nowdoing_spans (pc_id, app, title, start, end) VALUES (?, 'code', 'x', ?, ?)", (back, t - 600, t))
        sug = nowdoing.lighter_suggestion(self.c, (22, 0), today.timestamp())
        self.assertIsNotNone(sug)
        self.assertIn("12:40 am", sug["evidence"])
        self.c.execute("DELETE FROM nowdoing_spans WHERE pc_id = 2")
        self.assertIsNone(nowdoing.lighter_suggestion(self.c, (22, 0), today.timestamp()))

    def test_idle_minutes_and_poll(self):
        app = {"nowdoing_box": {}, "db": self.db}
        self.assertIsNone(nowdoing.idle_minutes(app))
        calls = []

        async def hub(app, method, path, body=None, timeout=45):
            calls.append(path)
            if path == "/api/activity/state":
                return {"on": True, "watching": True, "idle_secs": 600, "idle": True, "current": None}
            return {"spans": self._spans("train.py - TARS", 10, T0 + 600)}
        app["hub_call"] = hub
        n = asyncio.run(nowdoing.poll(app, T0 + 600))
        self.assertEqual(n, 2)
        self.assertEqual(nowdoing.idle_minutes(app, T0 + 600), 10.0)
        self.assertIsNone(nowdoing.idle_minutes(app, T0 + 600 + 400))           # stale -> unknown

        async def off(app, *a, **k):
            raise RuntimeError("PC is off")
        app["hub_call"] = off
        asyncio.run(nowdoing.poll(app, T0 + 700))
        self.assertIsNone(nowdoing.idle_minutes(app, T0 + 700))


if __name__ == "__main__":
    unittest.main()
