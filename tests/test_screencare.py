# Screen care settings (pi/screencare.py): burn-in care and the school year dates, checked before they're kept.
# The screen side is tested in node: tests/screen_test.js.

import contextlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pi"))
import screencare  # noqa: E402


def make_db(path):
    @contextlib.contextmanager
    def db():
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()
    return db


class Rules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = make_db(str(Path(self.tmp.name) / "t.db"))
        with self.db() as c:
            screencare.init(c)

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_are_sensible(self):
        with self.db() as c:
            s = screencare.settings(c)
        self.assertEqual((s["idle_after"], s["dim_after"], s["dim_level"], s["shift_on"], s["night_on"], s["night_from"], s["night_to"]), (3, 10, 40, True, True, "22:00", "06:00"))
        self.assertEqual((s["school_start"], s["school_end"]), ("", ""))          # never guessed

    def test_values_are_checked(self):
        self.assertEqual(screencare.clean("dim_after", "15"), 15)
        self.assertEqual(screencare.clean("shift_on", "off"), False)
        self.assertEqual(screencare.clean("night_from", "9:30"), "09:30")
        self.assertEqual(screencare.clean("school_start", "2026-08-25"), "2026-08-25")
        for k, v in (("dim_level", 5), ("dim_after", "soon"), ("night_to", "25:00"), ("school_end", "June 10"), ("brightness", 3), ("shift_on", "maybe")):
            self.assertRaises(screencare.ScreenError, screencare.clean, k, v)

    def test_save_is_all_or_nothing(self):
        with self.db() as c:
            s = screencare.save(c, {"school_start": "2026-08-25", "school_end": "2027-06-10", "dim_after": 20})
            self.assertEqual((s["school_start"], s["dim_after"]), ("2026-08-25", 20))
            with self.assertRaises(screencare.ScreenError):
                screencare.save(c, {"dim_after": 30, "school_end": "2026-01-01"})       # ends before it starts
            self.assertEqual(screencare.settings(c)["dim_after"], 20)
            with self.assertRaises(screencare.ScreenError):
                screencare.save(c, {"night_from": "22:00", "night_to": "22:00"})
            s = screencare.reset(c)
            self.assertEqual((s["dim_after"], s["school_start"]), (10, "2026-08-25"))   # back to defaults keeps the school year


class Routes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app = web.Application()
        screencare.setup(app, make_db(str(Path(self.tmp.name) / "t.db")))
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    async def test_get_and_set(self):
        r = await self.client.get("/api/screen")
        self.assertEqual((await r.json())["settings"]["night_from"], "22:00")
        r = await self.client.post("/api/screen/set", json={"night_from": "21:30", "shift_on": False})
        self.assertEqual(r.status, 200)
        s = (await r.json())["settings"]
        self.assertEqual((s["night_from"], s["shift_on"]), ("21:30", False))
        r = await self.client.post("/api/screen/set", json={"dim_level": 200})
        self.assertEqual(r.status, 400)
        self.assertIn("goes from 10 to 90", (await r.json())["error"])
        r = await self.client.post("/api/screen/set", json={"reset": True})
        self.assertEqual((await r.json())["settings"]["night_from"], "22:00")


if __name__ == "__main__":
    unittest.main()
