# Idea tournament (pi/ideatourney.py): Elo debates, the diversity archive, near-copy checks, devil's advocate and the
# idea of the day, on top of the idea board (pi/ideas.py). The brains are fakes.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_ideatourney -v

import asyncio
import json
import random
import sqlite3
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import brainhealth  # noqa: E402
import ideas  # noqa: E402
import ideatourney as it  # noqa: E402
import welcome  # noqa: E402

NOW = time.mktime((2026, 11, 20, 7, 0, 0, 0, 0, -1))


def make_app():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    @contextmanager
    def db():
        yield conn
        conn.commit()
    conn.execute("CREATE TABLE docs (project TEXT, kind TEXT, text TEXT, updated REAL, PRIMARY KEY (project, kind))")
    conn.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, kind TEXT DEFAULT 'general')")
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, text TEXT, created REAL)")
    conn.execute("CREATE TABLE mystuff (key TEXT PRIMARY KEY, project TEXT, note_id INTEGER, type TEXT, place TEXT, hash TEXT, added REAL)")
    ideas.init(conn)
    it.init(conn)
    brainhealth.init(conn)
    welcome.init(conn)
    return {"db": db, "cfg": {}, "calls": []}, conn


def add(c, project, title, text, o=3, f=3, i=3):
    return ideas.save(c, project, {"title": title, "text": text, "originality": o, "feasibility": f, "impact": i}, "seed", [], "test")


class Pieces(unittest.TestCase):
    def test_elo(self):
        a, b = it.update(1200, 1200, 1)
        self.assertAlmostEqual(a, 1216)
        self.assertAlmostEqual(b, 1184)
        a, b = it.update(1400, 1200, 1)                 # the favourite winning gains little
        self.assertLess(a - 1400, 8)
        self.assertEqual(it.update(1200, 1200, 0.5), (1200, 1200))

    def test_features(self):
        f = it.describe("A wearable breath sensor on a Raspberry Pi that alerts clinic nurses to asthma attacks")
        self.assertEqual((f["field"], f["method"], f["helps"]), ("health", "hardware", "clinics and doctors"))
        g = it.describe("A quick survey of students about study habits")
        self.assertEqual((g["field"], g["method"], g["helps"], g["effort"]), ("education", "research", "students", "easy"))

    def test_novelty(self):
        self.assertGreater(it.similarity("dental hygiene kits for students", "hygiene kits for students dental care"), 0.6)
        self.assertLess(it.similarity("dental hygiene kits", "traffic light timing bot"), 0.1)


class Board(unittest.TestCase):
    def setUp(self):
        self.app, self.c = make_app()
        self.addCleanup(self.c.close)
        ideas.set_goal(self.c, "KK", "Help more students get dental care")
        self.ids = [add(self.c, "KK", "Hygiene kit drive", "Run a hygiene kit drive at school for students", 3, 5, 3),
                    add(self.c, "KK", "Clinic referral app", "An app that helps clinics and dentists take anonymous referrals", 4, 3, 4),
                    add(self.c, "KK", "Hygiene kits drive", "Run a hygiene kits drive at the school for students", 3, 5, 3),
                    add(self.c, "KK", "Brushing sensor", "A toothbrush sensor device that shows students how long they brush", 4, 2, 3)]

    def test_archive_spread_and_empty_cells(self):
        got = it.archive(self.c, "KK")
        self.assertEqual(got["ideas"], 4)
        cells = {(x["cell"]["method"], x["cell"]["helps"]) for x in got["cells"]}
        self.assertIn(("hardware", "students"), cells)
        self.assertTrue(any("hardware and helps clinics and doctors" in e for e in got["empty"]))

    def test_dups_flagged_and_merged(self):
        dups = it.scan_dups(self.c, "KK")
        self.assertEqual([(d["idea"], d["of"]) for d in dups], [(self.ids[2], self.ids[0])])
        self.assertEqual(it.archive(self.c, "KK")["ideas"], 3)               # the copy isn't counted twice
        it.merge(self.c, self.ids[0], self.ids[2])
        self.assertEqual(len(ideas.board(self.c, "KK")), 3)
        self.assertIn("Also:", ideas.get(self.c, self.ids[0])["text"])

    def test_tournament_updates_elo_with_reasons(self):
        async def hub(app, method, path, body=None, timeout=45):
            self.app["calls"].append(body["brain"])
            p = body["prompt"]
            a_is_app = "Idea A: Clinic referral app" in p
            b_is_app = "Idea B: Clinic referral app" in p
            w = "A" if a_is_app else "B" if b_is_app else "tie"
            return {"text": json.dumps({"for_a": "x", "for_b": "y", "winner": w, "reason": "Referrals reach care faster."})}
        self.app["hub_call"] = hub
        out = asyncio.run(it.tournament(self.app, "KK", 3, random.Random(1)))
        self.assertTrue(out)
        self.assertLessEqual(len(self.app["calls"]), 3)
        self.assertTrue(all(m["reason"] for m in out))
        self.assertTrue(all(b == "cli:gemini" for b in self.app["calls"]))     # the judge, not the writer
        app_match = [m for m in out if "Clinic referral app" in (m["a"], m["b"])]
        if app_match:
            self.assertGreater(it.elo(self.c, self.ids[1]), 1200)

    def test_devils_advocate(self):
        async def hub(app, method, path, body=None, timeout=45):
            return {"text": json.dumps({"fails": [{"how": "Clinics don't sign up", "fix": "Start with one clinic"}]})}
        self.app["hub_call"] = hub
        fails = asyncio.run(it.devil(self.app, self.ids[1]))
        self.assertEqual(fails[0]["fix"], "Start with one clinic")
        self.assertEqual(it.notes(self.c, self.ids[1])[0]["fails"], fails)

    def test_office_boards_never_sent(self):
        self.c.execute("INSERT INTO mystuff (key, project, place) VALUES ('k', 'KK', 'office')")
        with self.assertRaises(it.TourneyError):
            asyncio.run(it.tournament(self.app, "KK"))


class IdeaOfDay(unittest.TestCase):
    def setUp(self):
        self.app, self.c = make_app()
        self.addCleanup(self.c.close)
        for p, brief in (("TARS", "TARS is a voice assistant robot built on a Raspberry Pi that answers questions."),
                         ("RespSense", "RespSense measures breathing with a chest sensor to spot asthma early."),
                         ("Office", "Budget and donor list for the nonprofit, private.")):
            self.c.execute("INSERT INTO projects (name, kind) VALUES (?, 'research')", (p,))
            self.c.execute("INSERT INTO docs VALUES (?, 'brief', ?, 0)", (p, brief))
        self.c.execute("INSERT INTO mystuff (key, project, place) VALUES ('k', 'Office', 'office')")

    def hub(self, score):
        async def hub(app, method, path, body=None, timeout=45):
            self.app["calls"].append((body["brain"], body["prompt"]))
            if "strict, fair jury" in body["prompt"]:
                return {"text": json.dumps({"verdicts": [{"n": 1, "originality": score, "feasibility": score, "impact": score, "reason": "Fits both."}]})}
            return {"text": json.dumps({"title": "Talking breath coach", "text": "TARS reads RespSense data aloud and coaches slow breathing. First step: send one reading to TARS.",
                                        "risk": "The sensor is noisy."})}
        return hub

    def test_shown_only_if_it_clears_the_bar_and_buttons_feed_welcome(self):
        self.app["hub_call"] = self.hub(4)
        row = asyncio.run(it.idea_of_day(self.app, NOW, random.Random(0)))
        self.assertEqual(row["shown"], 1)
        self.assertEqual({row["project_a"], row["project_b"]}, {"TARS", "RespSense"})
        self.assertFalse(any("Budget and donor" in p for _, p in self.app["calls"]))   # office never sent
        self.assertNotEqual(self.app["calls"][0][0], self.app["calls"][1][0])          # judged by another brain
        card = it.today_card(self.c, NOW)
        self.assertEqual(card["title"], "Talking breath coach")
        self.assertEqual(asyncio.run(it.idea_of_day(self.app, NOW + 60))["day"], card["day"])   # once a day
        self.assertEqual(len(self.app["calls"]), 2)
        iid = it.answer_day(self.c, card["day"], "keep")
        self.assertEqual(ideas.get(self.c, iid)["project"], card["project_a"])
        self.assertIsNone(it.today_card(self.c, NOW))
        ev = self.c.execute("SELECT outcome FROM welcome_events WHERE kind = 'ideaday'").fetchone()
        self.assertEqual(ev[0], "acted")

    def test_weak_idea_says_nothing(self):
        self.app["hub_call"] = self.hub(2)
        row = asyncio.run(it.idea_of_day(self.app, NOW, random.Random(0)))
        self.assertEqual(row["shown"], 0)
        self.assertIsNone(it.today_card(self.c, NOW))


if __name__ == "__main__":
    unittest.main()
