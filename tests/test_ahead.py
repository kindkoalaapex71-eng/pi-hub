# Ready for you (pi/ahead.py): the plain-rule planner, dedupe, the budget, the PC-off wait, backoff, "never this
# kind", the grounding check, Use it / Undo, the usage floor, and that nothing is ever sent. Runs against a temp
# database and a stand-in brain; nothing real is called.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_ahead -v

import asyncio
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import ahead  # noqa: E402
import brainhealth  # noqa: E402
import heartbeat  # noqa: E402
import planner  # noqa: E402
import pulses  # noqa: E402
import study  # noqa: E402
import submits  # noqa: E402
import watcher  # noqa: E402

DAY = 86400
ALLOWED_HUB = {"/api/state", "/api/brains/ask"}
NOTE = "Photosynthesis happens in the chloroplast. The light reactions make ATP and NADPH from water and sunlight."


def make_db(folder):
    path = str(Path(folder) / "memory.db")

    @contextmanager
    def db():
        conn = sqlite3.connect(path, timeout=2)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    with db() as c:
        c.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, kind TEXT DEFAULT 'general')")
        c.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, text TEXT, created REAL)")
        c.execute("CREATE TABLE docs (project TEXT, kind TEXT, text TEXT, updated REAL, PRIMARY KEY (project, kind))")
        c.execute("CREATE TABLE mystuff (id INTEGER PRIMARY KEY, project TEXT, place TEXT)")
        c.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, key TEXT)")
        c.execute("CREATE TABLE assistant_log (ts REAL, brain TEXT, tokens_in INTEGER, tokens_out INTEGER)")
        c.execute("CREATE TABLE next_answers (key TEXT PRIMARY KEY, answer TEXT, value TEXT, at REAL, until REAL)")
        c.execute("CREATE TABLE flows (id TEXT PRIMARY KEY, project TEXT, question TEXT, status TEXT, updated REAL)")
        c.execute("CREATE TABLE factory_tickets (id INTEGER PRIMARY KEY, repo TEXT, title TEXT, state TEXT, why TEXT, archived REAL, updated REAL)")
        for m in (planner, study, watcher, submits, brainhealth, ahead, pulses, heartbeat):
            m.init(c)
    return db


class FakeHub:
    """The PC: /api/state answers when it's on; /api/brains/ask answers with the next scripted reply (or raises)."""

    def __init__(self, replies=(), on=True, during=None):
        self.replies, self.on, self.calls, self.during = list(replies), on, [], during

    async def __call__(self, app, method, path, body=None, timeout=45):
        self.calls.append(path)
        if path not in ALLOWED_HUB:
            raise AssertionError(f"Unexpected hub call: {method} {path}")
        if not self.on:
            raise ConnectionError("Can't reach the hub")
        if path == "/api/state":
            return {"profiles": {}, "versions": {"p": "0.4.1"}}
        if self.during:
            self.during()
        r = self.replies.pop(0) if self.replies else "x"
        if isinstance(r, Exception):
            raise r
        return {"text": r}

    def brain_calls(self):
        return sum(1 for p in self.calls if p == "/api/brains/ask")


def good_reply(fact="The light reactions make ATP and NADPH from water and sunlight."):
    claims = {"claims": [{"claim": "Light reactions make ATP", "verdict": "supported", "quote": fact, "source": "S1"}]}
    return "## Study guide\n\nPhotosynthesis happens in the chloroplast [S1]. Practice: where do light reactions happen?\n\nCLAIMS_JSON: " + json.dumps(claims)


def run(coro):
    return asyncio.run(coro)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = make_db(self.tmp.name)
        self.hub = FakeHub()
        self.app = {"db": self.db, "cfg": {}, "hub_call": self.hub}
        self.now = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def sql(self, q, *a):
        with self.db() as c:
            cur = c.execute(q, a)
            return cur.fetchall()

    def note(self, project, text=NOTE, kind="note", created=None):
        with self.db() as c:
            c.execute("INSERT INTO notes (project, kind, text, created) VALUES (?,?,?,?)", (project, kind, text, created or self.now - 3600))

    def deadline(self, project, title, days, kind="assignment"):
        with self.db() as c:
            c.execute("INSERT OR IGNORE INTO projects (name, kind) VALUES (?, 'school')", (project,))
            return c.execute("INSERT INTO deadlines (project, title, kind, due, created) VALUES (?,?,?,?,?)", (project, title, kind, self.now + days * DAY, self.now)).lastrowid

    def setting(self, **kw):
        with self.db() as c:
            ahead.save_settings(c, kw)

    def items(self):
        return [dict(r) for r in self.sql("SELECT * FROM ahead_items ORDER BY id")]


class Planner(Base):
    def cands(self, now=None):
        with self.db() as c:
            return ahead.candidates(c, ahead.settings(c), now or self.now)

    def test_quiz_tomorrow_with_notes_and_no_guide_gets_a_study_guide(self):
        self.deadline("Biology", "Unit 6 quiz", 1)
        self.note("Biology")
        got = [x for x in self.cands() if x["kind"] == "study_guide"]
        self.assertEqual(len(got), 1)
        self.assertIn("Unit 6 quiz is tomorrow and you had no study guide", got[0]["why"])

    def test_no_study_guide_without_notes_or_with_a_guide_already(self):
        self.deadline("Biology", "Unit 6 quiz", 1)
        self.assertFalse([x for x in self.cands() if x["kind"] == "study_guide"])       # nothing to build from
        self.note("Biology")
        with self.db() as c:
            study.save_item(c, "Biology", "guide", "old guide", "me")
        self.assertFalse([x for x in self.cands() if x["kind"] == "study_guide"])       # one made this week

    def test_test_too_far_away_is_left_alone(self):
        self.deadline("Biology", "Unit 7 test", 5)
        self.note("Biology")
        self.assertFalse([x for x in self.cands() if x["kind"] == "study_guide"])

    def test_essay_within_three_days_gets_an_outline_but_a_quiz_does_not(self):
        self.deadline("English", "Gatsby essay", 2.5)
        self.deadline("English", "Vocab quiz", 1)
        self.note("English", "Gatsby symbols: the green light stands for longing and the American dream in chapter one.")
        got = [x for x in self.cands() if x["kind"] == "outline"]
        self.assertEqual([x["title"] for x in got], ["Outline: Gatsby essay"])

    def test_research_project_with_notes_and_no_brief(self):
        with self.db() as c:
            c.execute("INSERT INTO projects (name, kind) VALUES ('RespSense', 'research')")
        self.note("RespSense")
        self.assertFalse([x for x in self.cands() if x["kind"] == "brief"])             # one note isn't enough
        self.note("RespSense", "Breathing rate from chest movement, measured with an IMU at 50 Hz on the strap.")
        self.assertEqual(len([x for x in self.cands() if x["kind"] == "brief"]), 1)
        with self.db() as c:
            c.execute("INSERT INTO docs VALUES ('RespSense', 'brief', ?, ?)", ("A brief that is long enough to count as a real brief.", self.now))
        self.assertFalse([x for x in self.cands() if x["kind"] == "brief"])

    def test_mistakes_review_set_when_three_are_due(self):
        with self.db() as c:
            for i in range(3):
                c.execute("INSERT INTO study_mistakes (project, item_id, idx, kind, question, right_answer, what_went_wrong, due, created) VALUES ('Chem', 1, ?, 'card', 'q', 'a', 'w', ?, ?)",
                          (i, self.now - 60, self.now))
        got = [x for x in self.cands() if x["kind"] == "mistakes"]
        self.assertEqual(len(got), 1)
        self.assertFalse(ahead.KINDS["mistakes"]["brain"])

    def test_morning_page_only_at_night(self):
        noon = self.now - (self.now % DAY) + 12 * 3600 + time.timezone        # roughly local noon is fine either way
        day = [x for x in self.cands(time.mktime(time.localtime(noon)[:3] + (13, 0, 0, 0, 0, -1))) if x["kind"] == "morning"]
        night = [x for x in self.cands(time.mktime(time.localtime(noon)[:3] + (23, 0, 0, 0, 0, -1))) if x["kind"] == "morning"]
        self.assertEqual(day, [])
        self.assertEqual(len(night), 1)

    def test_office_projects_stay_off_an_online_brain(self):
        self.deadline("Kind Koalas", "Grant report", 2, "project")
        self.note("Kind Koalas", "Office: the clinic agreed to see two cases next month, details in the MOU draft.")
        with self.db() as c:
            c.execute("INSERT INTO mystuff (project, place) VALUES ('Kind Koalas', 'office')")
        self.assertFalse([x for x in self.cands() if x["project"] == "Kind Koalas"])
        self.setting(brain="local")                                                     # the Pi's own model may see them
        self.assertTrue([x for x in self.cands() if x["project"] == "Kind Koalas"])

    def test_switched_off_kind_is_not_planned(self):
        self.deadline("Biology", "Unit 6 quiz", 1)
        self.note("Biology")
        self.setting(kinds={"study_guide": False})
        self.assertFalse([x for x in self.cands() if x["kind"] == "study_guide"])


class Worker(Base):
    def setUp(self):
        super().setUp()
        self.deadline("Biology", "Unit 6 quiz", 1)
        self.note("Biology")
        self.setting(idle_min=5, kinds={"morning": False, "week": False})     # clock-based kinds would make results depend on when tests run

    def tick(self, now=None, force=True):
        return run(ahead.tick(self.app, now=now or self.now, force=force))

    def test_end_to_end_study_guide_with_a_stand_in_brain(self):
        self.hub.replies = [good_reply()]
        r = self.tick()
        it = self.items()[0]
        self.assertEqual((r["ran"], it["status"]), (it["id"], "ready"))
        self.assertIn("Photosynthesis happens", json.loads(it["content"])["text"])
        self.assertNotIn("CLAIMS_JSON", json.loads(it["content"])["text"])
        audit = json.loads(it["audit"])
        self.assertEqual(audit["state"], "checked")
        self.assertFalse(audit["flag"])
        used = json.loads(it["used"])
        self.assertTrue(any("Unit 6 quiz" in u for u in used) and any("saved note" in u for u in used))
        self.assertEqual(self.hub.brain_calls(), 1)

    def test_dedupe_never_queues_the_same_thing_twice(self):
        with self.db() as c:
            s = ahead.settings(c)
            self.assertEqual(ahead.plan(c, s, self.now), 1)
            self.assertEqual(ahead.plan(c, s, self.now), 0)
            iid = c.execute("SELECT id FROM ahead_items").fetchone()[0]
            ahead.dismiss(c, iid)
            self.assertEqual(ahead.plan(c, s, self.now + 60), 0)                         # dismissed: never redone
        self.assertEqual(len(self.items()), 1)

    def test_waits_while_hari_is_using_the_hub(self):
        with self.db() as c:
            c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'tap', 'home')", (self.now - 60,))
        self.setting(night_start=23, night_end=0)                                       # a one-hour night, so it's (almost) never night
        with mock.patch.object(ahead, "at_night", return_value=False):
            r = self.tick(force=False)
        self.assertIsNone(r["ran"])
        self.assertIn("using the hub", r["why"])
        self.assertEqual(self.hub.brain_calls(), 0)

    def test_pc_off_brain_jobs_wait_but_pi_jobs_run(self):
        self.hub.on = False
        with self.db() as c:
            for i in range(3):
                c.execute("INSERT INTO study_mistakes (project, item_id, idx, kind, question, right_answer, what_went_wrong, due, created) VALUES ('Chem', 1, ?, 'card', 'q?', 'a', 'w', ?, ?)",
                          (i, self.now - 60, self.now))
        self.tick()
        self.tick()
        st = {r["kind"]: r["status"] for r in self.items()}
        self.assertEqual(st["study_guide"], "queued")                                   # waits for the PC
        self.assertEqual(st["mistakes"], "ready")                                       # runs on the Pi
        self.assertEqual(self.hub.brain_calls(), 0)

    def test_budget_per_day_and_brain_calls(self):
        self.setting(brain_calls_day=0)
        r = self.tick()
        self.assertIsNone(r["ran"])
        self.assertIn("brain calls", r["why"])
        self.setting(brain_calls_day=3, max_day=1)
        self.hub.replies = [good_reply()]
        self.assertIsNotNone(self.tick()["ran"])
        self.deadline("Biology", "Unit 7 quiz", 1.5)
        r = self.tick(self.now + 5)
        self.assertIsNone(r["ran"])
        self.assertIn("Today's limit", r["why"])
        self.assertEqual(self.hub.brain_calls(), 1)

    def test_brain_failure_backs_off_and_gives_up_after_three_tries(self):
        self.hub.replies = [RuntimeError("boom 1"), RuntimeError("boom 2"), RuntimeError("boom 3")]
        self.tick()
        it = self.items()[0]
        self.assertEqual((it["status"], it["tries"]), ("failed", 1))
        self.assertAlmostEqual(it["next_try"], self.now + 15 * 60, delta=30)
        self.assertIsNone(self.tick(self.now + 60)["ran"])                              # not before its time
        self.tick(self.now + 16 * 60)
        it = self.items()[0]
        self.assertEqual((it["status"], it["tries"]), ("failed", 2))
        self.assertGreater(it["next_try"], self.now + 16 * 60 + 59 * 60)
        self.tick(self.now + 3 * 3600)
        it = self.items()[0]
        self.assertEqual((it["status"], it["tries"]), ("gave_up", 3))
        self.assertIn("boom 3", it["error"])
        self.assertIsNone(self.tick(self.now + 9 * 3600)["ran"])                 # a given-up job is never run again
        self.assertEqual(self.items()[0]["status"], "gave_up")
        self.assertEqual(self.hub.brain_calls(), 3)

    def test_never_do_this_kind_sticks(self):
        self.hub.replies = [good_reply()]
        self.tick()
        with self.db() as c:
            ahead.dismiss(c, self.items()[0]["id"], forever=True)
        self.deadline("Biology", "Unit 8 quiz", 1.2)
        self.tick(self.now + 10)
        self.assertEqual([r["kind"] for r in self.items()], ["study_guide"])           # the new quiz wasn't queued
        with self.db() as c:
            self.assertIn("study_guide", ahead.never(c))
            ahead.allow_kind(c, "study_guide")
            self.assertEqual(ahead.plan(c, ahead.settings(c), self.now + 20), 1)

    def test_usage_floor_rests_a_kind_hari_ignores(self):
        with self.db() as c:
            for _ in range(6):
                ahead.count_answer(c, "study_guide", False)
            s = ahead.settings(c)
            self.assertIn("study_guide", ahead.resting(c, s))
            self.assertEqual(ahead.plan(c, s, self.now), 0)
            ahead.count_answer(c, "outline", True)
            self.assertNotIn("outline", ahead.resting(c, s))                            # too few answers to judge

    def test_unsupported_claims_are_flagged_not_hidden(self):
        bad = {"claims": [{"claim": "Light reactions make ATP", "verdict": "supported", "quote": "The light reactions make ATP and NADPH from water and sunlight.", "source": "S1"},
                          {"claim": "It happens in the nucleus", "verdict": "supported", "quote": "photosynthesis happens in the nucleus of every cell", "source": "S1"}]}
        self.hub.replies = ["## Guide\n\nPhotosynthesis happens in the nucleus [S1] and see [S4].\n\nCLAIMS_JSON: " + json.dumps(bad)]
        self.tick()
        it = self.items()[0]
        self.assertEqual(it["status"], "ready")                                         # shown, not hidden
        audit = json.loads(it["audit"])
        self.assertTrue(audit["flag"])
        self.assertEqual(audit["counts"]["unsupported"], 1)
        self.assertIn("S4", audit["words"])

    def test_draft_without_a_claims_list_is_marked_unchecked(self):
        self.hub.replies = ["## Guide\n\nA long enough guide about photosynthesis in the chloroplast and the light reactions."]
        self.tick()
        audit = json.loads(self.items()[0]["audit"])
        self.assertEqual(audit["state"], "not_checked")
        self.assertTrue(audit["flag"])

    def test_no_connection_is_held_while_the_brain_answers(self):
        wrote = []

        def during():                                      # another part of the hub writes while the brain is busy
            with self.db() as c:
                c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'x', 'y')", (self.now - 9999,))
            wrote.append(True)

        self.hub.during = during
        self.hub.replies = [good_reply()]
        self.tick()
        self.assertEqual(wrote, [True])
        self.assertEqual(self.items()[0]["status"], "ready")

    def test_use_it_files_the_guide_and_undo_takes_it_back(self):
        self.hub.replies = [good_reply()]
        self.tick()
        iid = self.items()[0]["id"]
        with self.db() as c:
            it, said = ahead.use(c, iid)
            self.assertIn("Study page", said)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM study_items WHERE project = 'Biology' AND kind = 'guide'").fetchone()[0], 1)
            self.assertTrue(it["can_undo"])
            self.assertEqual(ahead.stats(c)["study_guide"]["used"], 1)
            ahead.undo_use(c, iid)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM study_items").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT status FROM ahead_items WHERE id = ?", (iid,)).fetchone()[0], "ready")
            self.assertEqual(ahead.stats(c)["study_guide"]["used"], 0)

    def test_outcomes_reach_welcome_learning(self):
        self.hub.replies = [good_reply()]
        self.tick()
        iid = self.items()[0]["id"]
        with self.db() as c:
            ahead.open_item(c, iid)
            ahead.use(c, iid)
            rows = [tuple(r) for r in c.execute("SELECT kind, outcome FROM welcome_events")]
        self.assertEqual(rows, [("tray.study_guide", "acted")])

    def test_use_it_on_a_brief_keeps_the_old_one_for_undo(self):
        with self.db() as c:
            c.execute("INSERT INTO projects (name, kind) VALUES ('RespSense', 'research')")
            c.execute("INSERT INTO docs VALUES ('RespSense', 'brief', 'short', ?)", (self.now,))    # too short to count
            iid = c.execute("INSERT INTO ahead_items (kind, key, title, project, status, content, created) VALUES ('brief', 'brief:RespSense', 'Brief: RespSense', 'RespSense', 'ready', ?, ?)",
                            (json.dumps({"text": "New brief text that is long enough."}), self.now)).lastrowid
            ahead.use(c, iid)
            self.assertEqual(c.execute("SELECT text FROM docs WHERE project = 'RespSense'").fetchone()[0], "New brief text that is long enough.")
            ahead.undo_use(c, iid)
            self.assertEqual(c.execute("SELECT text FROM docs WHERE project = 'RespSense'").fetchone()[0], "short")

    def test_morning_page_is_worked_out_without_a_brain(self):
        self.setting(kinds={"study_guide": False, "morning": True})
        page ={"late": [], "today": [{"title": "Unit 6 quiz"}], "tomorrow": []}
        with mock.patch.object(ahead, "at_night", return_value=True), mock.patch("daily.morning", return_value=page):
            self.tick()
        it = [r for r in self.items() if r["kind"] == "morning"][0]
        self.assertEqual(it["status"], "ready")
        self.assertEqual(json.loads(it["content"])["page"], page)
        self.assertEqual(self.hub.brain_calls(), 0)

    def test_stuck_working_job_is_tried_again(self):
        with self.db() as c:
            ahead.plan(c, ahead.settings(c), self.now)
            c.execute("UPDATE ahead_items SET status = 'working', tries = 1, started = ?", (self.now - 3600,))
            ahead.unstick(c, self.now)
            r = c.execute("SELECT status, error FROM ahead_items").fetchone()
        self.assertEqual(r["status"], "failed")
        self.assertIn("cut off", r["error"])


class NoSend(unittest.TestCase):
    """Nothing proactive ever sends, posts, submits or emails anything."""

    FILES = [ROOT / "pi" / n for n in ("ahead.py", "pulses.py", "heartbeat.py")]
    BANNED = ("submits.create", "submits.finish", "/api/submit", "/api/relay", "send_step", "mailer", "gmail", "smtplib", "/api/office", "turn_in(", "send_message")

    def test_hub_calls_are_only_state_and_brain_questions(self):
        import re
        for f in self.FILES:
            text = f.read_text(encoding="utf-8")
            for path in re.findall(r'hub_call"\]\(app, "[A-Z]+", "([^"]+)"', text):
                self.assertIn(path, ALLOWED_HUB, f"{f.name} calls {path}")
            for word in self.BANNED:
                self.assertNotIn(word, text, f"{f.name} mentions {word}")

    def test_the_tray_screen_only_talks_to_its_own_routes(self):
        import re
        text = (ROOT / "pi" / "ui" / "hub-ahead.js").read_text(encoding="utf-8")
        paths = re.findall(r'api\(\s*[`"](/api/[^`"?]*)', text)
        self.assertTrue(paths)
        for p in paths:
            self.assertTrue(p.startswith(("/api/ahead", "/api/pulses", "/api/heartbeat")), p)

    def test_a_full_proactive_cycle_makes_no_other_hub_call(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = make_db(tmp.name)
        hub = FakeHub([good_reply(), '{"notes": []}'])
        app = {"db": db, "cfg": {}, "hub_call": hub}
        now = time.time()
        with db() as c:
            c.execute("INSERT INTO deadlines (project, title, kind, due, created) VALUES ('Biology', 'Unit 6 quiz', 'exam', ?, ?)", (now + DAY, now))
            c.execute("INSERT INTO notes (project, kind, text, created) VALUES ('Biology', 'note', ?, ?)", (NOTE, now))
            c.execute("INSERT INTO submits (item_id, course, title, api, kind, body, status, created) VALUES (1, 'Bio', 'Lab 3', 'x', 'text', 'b', 'failed', ?)", (now,))
            heartbeat.save_list(c, heartbeat.DEFAULT + "\nAnything odd about my week")
        run(ahead.tick(app, now=now, force=True))
        pulses.tick(app, now + 3 * DAY)
        run(heartbeat.beat(app, now=now))
        self.assertTrue(set(hub.calls) <= ALLOWED_HUB, hub.calls)


if __name__ == "__main__":
    unittest.main()
