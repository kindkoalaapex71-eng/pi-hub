# Tab rules first, AI only for leftovers; saved sessions; sleep; lock; spotlight (pi/tabrules.py, routes added by
# workspace.setup). The hub is a fake that records what it was asked; nothing is ever typed into a tab.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_tabrules -v

import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession, web  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import brain  # noqa: E402
import tabrules  # noqa: E402
import workspace  # noqa: E402
from workspace import WorkspaceError  # noqa: E402

TABS = [
    {"profile": "main", "id": 1, "title": "hari/tars: TARS", "url": "https://github.com/hari/tars", "host": "github.com", "group": ""},
    {"profile": "main", "id": 2, "title": "Gist", "url": "https://gist.github.com/x", "host": "gist.github.com", "group": ""},
    {"profile": "main", "id": 3, "title": "Essay draft", "url": "https://docs.google.com/document/d/abc/edit", "host": "docs.google.com", "group": ""},
    {"profile": "main", "id": 4, "title": "Budget", "url": "https://docs.google.com/spreadsheets/d/x", "host": "docs.google.com", "group": ""},
    {"profile": "main", "id": 5, "title": "Mine", "url": "https://github.com/a/b", "host": "github.com", "group": "My own group"},
    {"profile": "main", "id": 6, "title": "Pinned", "url": "https://github.com/c", "host": "github.com", "group": "", "pinned": True},
    {"profile": "main", "id": 7, "title": "Already", "url": "https://github.com/d", "host": "github.com", "group": "PiHub · Code"},
    {"profile": "main", "id": 8, "title": "Recipe blog", "url": "https://cooking.example.com/soup", "host": "cooking.example.com", "group": ""},
    {"profile": "main", "id": 9, "title": "Settings", "url": "chrome://settings", "host": "", "group": ""},
]


class Pieces(unittest.TestCase):
    def test_patterns(self):
        self.assertEqual(tabrules.clean_pattern("https://GitHub.com"), "github.com")
        self.assertEqual(tabrules.clean_pattern("*.github.com"), "github.com")
        self.assertEqual(tabrules.clean_pattern("docs.google.com/document*"), "docs.google.com/document*")
        for bad in ("", "git hub.com", "github", "<script>/x", "a" * 300):
            with self.assertRaises(WorkspaceError, msg=bad):
                tabrules.clean_pattern(bad)
        self.assertTrue(tabrules.matches("github.com", "https://gist.github.com/x"))
        self.assertFalse(tabrules.matches("github.com", "https://notgithub.com/"))
        self.assertTrue(tabrules.matches("docs.google.com/document", "https://docs.google.com/document/d/1"))
        self.assertFalse(tabrules.matches("docs.google.com/document*", "https://docs.google.com/spreadsheets/d/1"))
        self.assertFalse(tabrules.matches("github.com", "file:///github.com"))

    def test_rules_first_leftovers_after(self):
        rules = [{"pattern": "github.com", "title": "Code", "color": "orange"}, {"pattern": "docs.google.com/document*", "title": "Writing", "color": "green"}]
        groups, left = tabrules.sort_plan(rules, TABS)
        by = {g["title"]: g["tabIds"] for g in groups}
        self.assertEqual(by, {"PiHub · Code": [1, 2], "PiHub · Writing": [3]})   # not 5 (your group), 6 (pinned), 7 (already there)
        self.assertEqual([t["id"] for t in left], [4, 8])                       # chrome:// never shows up

    def test_spotlight(self):
        hits = tabrules.spotlight(TABS, "github tars")
        self.assertEqual([t["id"] for t in hits], [1])
        self.assertEqual([t["id"] for t in tabrules.spotlight(TABS, "essay")], [3])
        self.assertNotIn(9, [t["id"] for t in tabrules.spotlight(TABS, "")])
        self.assertEqual(set(tabrules.spotlight(TABS, "soup")[0]), {"profile", "id", "title", "url", "host", "group", "asleep"})

    def test_ai_suggestion_is_checked(self):
        left = [TABS[3], TABS[7]]
        got = tabrules.parse_suggestion({"groups": [{"name": "Money", "tabs": [1, 1, 9]}, {"name": "", "tabs": [2]}, {"name": "Food", "tabs": ["2"]}]}, left)
        self.assertEqual([(g["title"], [t["id"] for t in g["tabs"]]) for g in got], [("Money", [4]), ("Food", [8])])


class Routes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "t.db"

        @contextmanager
        def db():
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            try:
                with conn:
                    yield conn
            finally:
                conn.close()
        self.calls, self.tabs = [], list(TABS)
        app = web.Application()
        app["db"], app["cfg"] = db, {}

        async def hub_call(app, method, path, body=None, timeout=45):
            self.calls.append((method, path, body))
            if path.startswith("/api/tabs/list"):
                return {"tabs": self.tabs}
            if path == "/api/tabs/group":
                return {"grouped": sum(len(g["tabIds"]) for g in body["groups"]), "groups": [g["title"] for g in body["groups"]]}
            if path.startswith("/api/groups/pages"):
                return {"pages": [{"url": "https://github.com/hari/tars", "title": "TARS"}, {"url": "javascript:alert(1)", "title": "x"}]}
            if path == "/api/watches/abc123/choose":
                return {"id": "abc123", "status": "waiting", "attempt": 2}
            return {"ok": True, "echo": body}
        app["hub_call"] = hub_call
        workspace.setup(app, db)
        self.server = TestServer(app)
        await self.server.start_server()
        self.http = ClientSession()
        self._org = brain.organizer

    async def asyncTearDown(self):
        brain.organizer = self._org
        await self.http.close()
        await self.server.close()
        self.tmp.cleanup()

    async def call(self, method, path, body=None):
        async with self.http.request(method, str(self.server.make_url(path)), json=body) as r:
            return r.status, await r.json(content_type=None)

    async def test_a_saved_rule_applies_at_once_and_leftovers_are_listed(self):
        st, out = await self.call("POST", "/api/workspace/rules", {"pattern": "github.com", "title": "Code", "color": "orange"})
        self.assertEqual(st, 200, out)
        self.assertEqual(out["applied"]["groups"], ["PiHub · Code"])
        grp = next(b for m, p, b in self.calls if p == "/api/tabs/group")
        self.assertEqual(grp["groups"][0], {"title": "PiHub · Code", "color": "orange", "tabIds": [1, 2]})
        self.assertEqual([t["id"] for t in out["applied"]["leftovers"]], [3, 4, 8])
        st, bad = await self.call("POST", "/api/workspace/rules", {"pattern": "javascript:alert(1)", "title": "x"})
        self.assertEqual(st, 400)
        st, r = await self.call("GET", "/api/workspace/rules")
        self.assertEqual(len(r["rules"]), 1)
        st, r = await self.call("POST", "/api/workspace/rules/delete", {"id": r["rules"][0]["id"]})
        self.assertEqual(r["rules"], [])

    async def test_ai_only_suggests_and_nothing_moves_until_confirmed(self):
        async def fake(app, cfg, system, user, as_json=False, **kw):
            self.asked = user
            return {"groups": [{"name": "Food", "tabs": [2]}]}
        brain.organizer = fake
        st, out = await self.call("POST", "/api/workspace/suggest", {"tabs": [TABS[3], TABS[7], TABS[8]]})
        self.assertEqual(st, 200, out)
        self.assertEqual([(g["title"], [t["id"] for t in g["tabs"]]) for g in out["groups"]], [("Food", [8])])
        self.assertNotIn("chrome://", self.asked)
        self.assertFalse(any(p == "/api/tabs/group" for _, p, _ in self.calls))     # suggested, not applied
        st, done = await self.call("POST", "/api/workspace/suggest/apply", {"groups": out["groups"], "remember": True})
        self.assertEqual((st, done["groups"]), (200, ["PiHub · Food"]))
        self.assertEqual([r["pattern"] for r in done["rules"]], ["cooking.example.com"])

        async def down(*a, **kw):
            return None
        brain.organizer = down
        st, err = await self.call("POST", "/api/workspace/suggest", {"tabs": [TABS[3]]})
        self.assertEqual(st, 400)
        self.assertIn("isn't answering", err["error"])

    async def test_sessions_save_and_reopen_only_web_pages(self):
        st, saved = await self.call("POST", "/api/workspace/sessions/save", {"title": "Code", "name": "Coding night"})
        self.assertEqual((st, saved["pages"], len(saved["refused"])), (200, 1, 1))
        st, ss = await self.call("GET", "/api/workspace/sessions")
        self.assertEqual(ss["sessions"][0]["name"], "Coding night")
        st, _ = await self.call("POST", "/api/workspace/sessions/open", {"id": saved["id"]})
        opened = self.calls[-1]
        self.assertEqual((opened[1], opened[2]["title"], opened[2]["urls"]), ("/api/groups/open", "Coding night", ["https://github.com/hari/tars"]))
        st, ss = await self.call("POST", "/api/workspace/sessions/delete", {"id": saved["id"]})
        self.assertEqual(ss["sessions"], [])

    async def test_sleep_lock_spotlight_focus_and_relay_choice_pass_through(self):
        await self.call("POST", "/api/workspace/sleep", {"title": "Code"})
        self.assertEqual(self.calls[-1][1:], ("/api/groups/sleep", {"title": "PiHub · Code", "profile": ""}))
        await self.call("POST", "/api/workspace/lock", {"title": "PiHub · Code", "locked": False})
        self.assertEqual(self.calls[-1][2]["locked"], False)
        st, hits = await self.call("GET", "/api/workspace/spotlight?q=essay")
        self.assertEqual([t["id"] for t in hits["tabs"]], [3])
        await self.call("POST", "/api/workspace/focus", {"profile": "main", "id": 3})
        self.assertEqual(self.calls[-1][1:], ("/api/tabs/focus", {"profile": "main", "tabId": 3}))
        st, out = await self.call("POST", "/api/relay/watches/abc123/choose", {"choice": "retry", "sure": "yes"})
        self.assertEqual((st, out["attempt"]), (200, 2))
        self.assertEqual(self.calls[-1][2], {"choice": "retry"})             # only a real true counts as "sure"


if __name__ == "__main__":
    unittest.main()
