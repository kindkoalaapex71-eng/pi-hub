# Welcome (pi/welcome.py): Coco learns when help is welcome by counting what happened to what it showed.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_welcome -v

import sqlite3
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import welcome  # noqa: E402

DAY = 86400
NOW = time.mktime((2026, 11, 20, 20, 0, 0, 0, 0, -1))       # a Friday, 8 pm


def make_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    @contextmanager
    def db():
        yield conn
        conn.commit()
    with db() as c:
        welcome.init(c)
    return conn, db


def at(hour, days_ago=1):
    return time.mktime((2026, 11, 20 - days_ago, hour, 0, 0, 0, 0, -1))


class Scoring(unittest.TestCase):
    def setUp(self):
        self.c, self.db = make_db()
        self.addCleanup(self.c.close)

    def test_two_samples_decide_nothing(self):
        for i in range(2):
            welcome.record(self.c, "pattern", f"p{i}", "dismissed", {"shown_at": at(20), "focus": False}, NOW)
        ans, why = welcome.should_show(self.c, "pattern", {"hour": 20, "focus": False}, NOW)
        self.assertEqual(ans, "yes")
        self.assertIn("learning", why.lower())
        s, n, raw = welcome.score(self.c, "pattern", NOW)
        self.assertGreater(s, 0.2)                     # the prior keeps it near the middle
        self.assertEqual(raw, 2)

    def test_many_evening_dismissals_are_held(self):
        for i in range(8):
            welcome.record(self.c, "lookout.grade", f"g{i}", "dismissed", {"shown_at": at(20, i + 1), "focus": False}, NOW)
        for i in range(6):
            welcome.record(self.c, "lookout.grade", f"m{i}", "acted", {"shown_at": at(9, i + 1), "focus": False}, NOW)
        ans, why = welcome.should_show(self.c, "lookout.grade", {"hour": 20, "focus": False}, NOW)
        self.assertEqual(ans, "later")
        self.assertIn("evening", why)
        self.assertEqual(welcome.should_show(self.c, "lookout.grade", {"hour": 9, "focus": False}, NOW)[0], "yes")
        self.assertEqual(welcome.best_time(self.c, "lookout.grade", NOW), "morning")

    def test_old_outcomes_count_less(self):
        for i in range(6):
            welcome.record(self.c, "tray", f"old{i}", "dismissed", {"shown_at": at(20, 60), "focus": False}, NOW - 60 * DAY)
        for i in range(3):
            welcome.record(self.c, "tray", f"new{i}", "acted", {"shown_at": at(20), "focus": False}, NOW)
        self.assertGreater(welcome.score(self.c, "tray", NOW)[0], 0.5)

    def test_urgent_never_held(self):
        for i in range(10):
            welcome.record(self.c, "lookout.soon", f"s{i}", "dismissed", {"shown_at": at(20, i + 1), "focus": False}, NOW)
            welcome.record(self.c, "tray", f"t{i}", "dismissed", {"shown_at": at(20, i + 1), "focus": False}, NOW)
        welcome.set_override(self.c, "tray", "never")
        self.assertEqual(welcome.should_show(self.c, "lookout.soon", {"hour": 20}, NOW)[0], "yes")
        self.assertEqual(welcome.should_show(self.c, "tray", {"hour": 20, "due_in_hours": 5}, NOW)[0], "yes")
        self.assertEqual(welcome.should_show(self.c, "tray", {"hour": 20, "urgent": True}, NOW)[0], "yes")
        self.assertEqual(welcome.should_show(self.c, "tray", {"hour": 20, "due_in_hours": 50}, NOW)[0], "later")

    def test_overrides_and_reset(self):
        for i in range(10):
            welcome.record(self.c, "whatnext", f"w{i}", "dismissed", {"shown_at": at(20, i + 1), "focus": False}, NOW)
        self.assertEqual(welcome.should_show(self.c, "whatnext", {"hour": 20, "focus": False}, NOW)[0], "later")
        welcome.set_override(self.c, "whatnext", "always")
        self.assertEqual(welcome.should_show(self.c, "whatnext", {"hour": 20}, NOW)[0], "yes")
        welcome.reset(self.c, "whatnext")
        self.assertEqual(welcome.should_show(self.c, "whatnext", {"hour": 20, "focus": False}, NOW)[0], "yes")
        self.assertEqual(welcome.overview(self.c, NOW)["kinds"], [])

    def test_focus_bucket(self):
        for i in range(5):
            welcome.record(self.c, "pattern", f"f{i}", "dismissed", {"shown_at": at(15, i + 1), "focus": True}, NOW)
            welcome.record(self.c, "pattern", f"n{i}", "acted", {"shown_at": at(15, i + 1), "focus": False}, NOW)
        self.assertEqual(welcome.should_show(self.c, "pattern", {"hour": 15, "focus": True}, NOW)[0], "later")
        self.assertEqual(welcome.should_show(self.c, "pattern", {"hour": 15, "focus": False}, NOW)[0], "yes")

    def test_acted_is_final_and_bad_input_refused(self):
        self.assertTrue(welcome.record(self.c, "tray", "x", "acted", {}, NOW))
        self.assertFalse(welcome.record(self.c, "tray", "x", "dismissed", {}, NOW))
        self.assertFalse(welcome.record(self.c, "tray", "y", "loved it", {}, NOW))
        self.assertFalse(welcome.record(self.c, "", "y", "acted", {}, NOW))

    def test_focus_from_timer_log(self):
        self.c.execute("CREATE TABLE focus_log (id INTEGER PRIMARY KEY, at REAL, mins REAL)")
        self.c.execute("INSERT INTO focus_log (at, mins) VALUES (?, 25)", (NOW,))
        self.assertTrue(welcome.in_focus(self.c, NOW - 10 * 60))
        self.assertFalse(welcome.in_focus(self.c, NOW - 40 * 60))
        welcome.set_focus(self.c, 30, now=NOW + 3600)
        self.assertTrue(welcome.in_focus(self.c, NOW + 3600 + 60))


class LookoutHook(unittest.TestCase):
    def setUp(self):
        self.c, self.db = make_db()
        self.addCleanup(self.c.close)
        self.alerts = [{"id": 1, "key": "a", "kind": "grade", "level": "heads", "title": "Grade changed"},
                       {"id": 2, "key": "b", "kind": "soon", "level": "urgent", "title": "Essay due in 2 h"}]

    def test_low_scorer_held_for_digest_urgent_kept(self):
        for i in range(10):
            welcome.record(self.c, "lookout.grade", f"g{i}", "dismissed", {"shown_at": at(20, i + 1), "focus": False}, NOW)
        orig = welcome.in_focus
        welcome.in_focus = lambda c, ts=None: False
        try:
            keep = welcome.gate_alerts(self.db, self.alerts, NOW)
        finally:
            welcome.in_focus = orig
        self.assertEqual([a["id"] for a in keep], [2])
        held = welcome.digest(self.c, NOW)
        self.assertEqual([h["title"] for h in held], ["Grade changed"])

    def test_fails_open_when_the_db_breaks(self):
        @contextmanager
        def broken():
            raise sqlite3.OperationalError("disk I/O error")
            yield
        self.assertEqual(welcome.gate_alerts(broken, self.alerts, NOW), self.alerts)

    def test_fails_open_when_scoring_breaks(self):
        orig = welcome.should_show
        welcome.should_show = lambda *a, **k: 1 / 0
        try:
            self.assertEqual(welcome.gate_alerts(self.db, self.alerts, NOW), self.alerts)
        finally:
            welcome.should_show = orig

    def test_watcher_calls_the_hook_fail_open(self):
        """The real hook line in watcher.tick passes `loud` through welcome.gate_alerts."""
        src = (ROOT / "pi" / "watcher.py").read_text(encoding="utf-8")
        self.assertIn("welcome.gate_alerts(db, loud, now)", src)


class Harvest(unittest.TestCase):
    def test_reads_outcomes_from_existing_tables(self):
        c, _ = make_db()
        self.addCleanup(c.close)
        c.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY, key TEXT UNIQUE, kind TEXT, level TEXT, title TEXT, body TEXT, act TEXT, src TEXT,"
                  " created REAL, state TEXT DEFAULT 'new', snooze REAL DEFAULT 0, popped INTEGER DEFAULT 0)")
        c.execute("CREATE TABLE alert_mutes (kind TEXT PRIMARY KEY, at REAL)")
        c.execute("CREATE TABLE pattern_feedback (pid TEXT PRIMARY KEY, answer TEXT, ts REAL)")
        c.execute("CREATE TABLE next_answers (key TEXT PRIMARY KEY, answer TEXT, value TEXT, at REAL, until REAL)")
        rows = [("k1", "grade", "done", 0, 0, NOW - DAY), ("k2", "cards", "done", 0, 0, NOW - DAY), ("k3", "habit", "new", NOW, 1, NOW - DAY),
                ("k4", "stale", "new", 0, 0, NOW - 3 * DAY), ("k5", "page", "gone", 0, 0, NOW - DAY)]
        for key, kind, state, snooze, popped, created in rows:
            c.execute("INSERT INTO alerts (key, kind, level, title, created, state, snooze, popped) VALUES (?,?, 'heads', 't', ?,?,?,?)", (key, kind, created, state, snooze, popped))
        c.execute("INSERT INTO alert_mutes VALUES ('cards', ?)", (NOW - DAY + 60,))
        c.execute("INSERT INTO pattern_feedback VALUES ('time|cmd|due|wd', 'never', ?)", (NOW - DAY,))
        c.execute("INSERT INTO next_answers VALUES ('site:canvas', 'done', '', ?, NULL)", (NOW - DAY,))
        self.assertEqual(welcome.harvest(c, NOW), 6)
        got = {(r["kind"], r["key"]): r["outcome"] for r in c.execute("SELECT * FROM welcome_events")}
        self.assertEqual(got[("lookout.grade", "k1")], "acted")
        self.assertEqual(got[("lookout.cards", "k2")], "dismissed")
        self.assertEqual(got[("lookout.habit", "k3")], "opened")
        self.assertEqual(got[("lookout.stale", "k4")], "ignored")
        self.assertNotIn(("lookout.page", "k5"), got)
        self.assertEqual(got[("pattern", "time|cmd|due|wd")], "dismissed")
        self.assertEqual(got[("whatnext", "site:canvas")], "acted")
        self.assertEqual(welcome.harvest(c, NOW), 0)               # nothing new the second time


if __name__ == "__main__":
    unittest.main()
