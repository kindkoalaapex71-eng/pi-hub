# Playing lessons hands-on: each kind of question is cleaned and graded on the Pi, the screen never gets answers
# before a try, misses go in the mistakes notebook, and XP / streak / mastery / practice come from your own tries.

import sqlite3
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pi"))

import lessonplay as lp  # noqa: E402
import lessons  # noqa: E402
import study  # noqa: E402

DAY = 86400
T0 = time.mktime((2026, 11, 2, 12, 0, 0, 0, 0, -1))     # a Monday, noon


def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, project TEXT, kind TEXT, text TEXT, created REAL)")
    lessons.init(c)
    study.init(c)
    return c


ASKS = {
    "choice": {"kind": "choice", "ask": "Which is a metal?", "choices": ["Oxygen", "Iron", "Neon"], "answer": 1,
               "wrong": {"0": "Oxygen is a gas you breathe, not a metal.", "1": "should be dropped"}, "why": "Iron is a metal."},
    "multi": {"kind": "multi", "ask": "Pick the primes", "choices": ["2", "4", "5", "9"], "answer": [0, "2"]},
    "number": {"kind": "number", "ask": "7 x 8?", "answer": 56},
    "blank": {"kind": "blank", "text": "Water boils at ___ C", "answers": ["100"]},
    "order": {"kind": "order", "ask": "Order mitosis", "items": ["prophase", "metaphase", "anaphase", "telophase"]},
    "sort": {"kind": "sort", "ask": "Sort", "buckets": ["Metal", "Nonmetal"], "items": [{"t": "Fe", "b": 0}, {"t": "O", "b": 1}, {"t": "Cu", "b": "Metal"}]},
    "slider": {"kind": "slider", "ask": "Set k so the line goes through (2,6)", "var": {"name": "k", "min": 0, "max": 5, "step": 0.5, "start": 1},
               "plot": "k*x", "points": [[2, 6]], "goal": {"answer": 3, "tol": 0}},
}


def lesson_with(c, asks, project="Science"):
    steps = [{"role": "hook", "say": "Try this first.", "ask": asks[0]}] + [{"role": "build", "say": f"Step {i}.", "ask": a} for i, a in enumerate(asks[1:])]
    steps.append({"role": "recap", "say": "That's it.", "show": {"kind": "recap", "items": ["one", "two"]}})
    clean, _ = lessons.clean_lesson({"title": "Mixed", "steps": steps})
    return lessons.save_lesson(c, project, "mixed", clean, "test")


class CleanTests(unittest.TestCase):
    def test_every_kind_survives_cleaning(self):
        for k, a in ASKS.items():
            got = lp.clean_ask(a)
            self.assertIsNotNone(got, k)
            self.assertEqual(got["kind"], k)
        self.assertEqual(lp.clean_ask(ASKS["choice"])["wrong"], {"0": "Oxygen is a gas you breathe, not a metal."})    # no "wrong" for the right one
        self.assertEqual(lp.clean_ask(ASKS["multi"])["answer"], [0, 2])
        self.assertEqual(lp.clean_ask(ASKS["sort"])["items"][2]["b"], 0)

    def test_broken_questions_are_dropped(self):
        bad = [{"kind": "choice", "ask": "Q", "choices": ["a"], "answer": 0}, {"kind": "number", "ask": "Q", "answer": "lots"},
               {"kind": "blank", "text": "no gap here", "answers": ["x"]}, {"kind": "order", "ask": "Q", "items": ["a", "b"]},
               {"kind": "slider", "ask": "Q", "var": {"name": "x", "min": 0, "max": 1}},
               {"kind": "slider", "ask": "Q", "var": {"name": "k", "min": 0, "max": 5}, "plot": "__import__('os')"},
               {"kind": "slider", "ask": "Q", "var": {"name": "k", "min": 0, "max": 5}, "goal": {"answer": 9}},
               {"kind": "dance", "ask": "Q"}, "junk", None]
        for a in bad:
            self.assertIsNone(lp.clean_ask(a), a)

    def test_formulas_only_allow_maths(self):
        self.assertEqual(lp.clean_expr("2*x^2 + sin(x)"), "2*x^2 + sin(x)")
        self.assertEqual(lp.clean_expr("x**2"), "x^2")
        for bad in ("x; rm", "import(x)", "(x", "x)", "y*x", "a" * 90):
            self.assertIsNone(lp.clean_expr(bad), bad)
        self.assertEqual(lp.clean_expr("k*x", ("x", "k")), "k*x")

    def test_lessons_keep_roles_asks_and_new_shows(self):
        clean, dropped = lessons.clean_lesson({"title": "T", "steps": [
            {"role": "hook", "say": "a", "ask": ASKS["number"]},
            {"say": "b", "show": {"kind": "graph", "fns": ["x^2", "evil()"], "x": [-3, 3]}},
            {"role": "nonsense", "say": "c", "ask": {"kind": "choice", "ask": "broken"}},
            {"role": "recap", "say": "d", "show": {"kind": "recap", "items": ["x", "y", "z", "w"]}}]})
        s = clean["steps"]
        self.assertEqual((s[0]["role"], s[0]["ask"]["kind"]), ("hook", "number"))
        self.assertEqual(s[1]["show"], {"kind": "graph", "fns": ["x^2"], "points": [], "x": [-3.0, 3.0]})
        self.assertNotIn("role", s[2]); self.assertNotIn("ask", s[2])
        self.assertEqual(dropped, 1)
        self.assertEqual(len(s[3]["show"]["items"]), 3)


class GradeTests(unittest.TestCase):
    def g(self, k, r):
        return lp.grade(lp.clean_ask(ASKS[k]), r)

    def test_grading_each_kind(self):
        self.assertEqual(self.g("choice", 1), (True, ""))
        self.assertEqual(self.g("choice", 0), (False, "Oxygen is a gas you breathe, not a metal."))
        self.assertTrue(self.g("multi", [2, 0])[0])
        self.assertEqual(self.g("multi", [0, 1]), (False, "1 missing and 1 that don't fit."))
        self.assertTrue(self.g("number", "56")[0])
        self.assertEqual(self.g("number", "60"), (False, "Too high."))
        self.assertEqual(self.g("number", "abc"), (False, "That isn't a number."))
        self.assertTrue(lp.grade(lp.clean_ask({"kind": "number", "ask": "half", "answer": 0.5}), "1/2")[0])
        self.assertTrue(self.g("blank", " 100 ")[0])
        self.assertFalse(self.g("blank", "90")[0])
        self.assertTrue(self.g("order", [0, 1, 2, 3])[0])
        self.assertEqual(self.g("order", [1, 0, 2, 3]), (False, "2 of 4 are in the right place."))
        self.assertTrue(self.g("sort", [0, 1, 0])[0])
        self.assertFalse(self.g("sort", [1, 1, 0])[0])
        self.assertTrue(self.g("slider", 3)[0])
        self.assertEqual(self.g("slider", 2.5), (False, "Too low."))
        self.assertFalse(self.g("choice", "garbage")[0])            # never raises

    def test_the_screen_gets_no_answers(self):
        for k, a in ASKS.items():
            p = lp.play_ask(lp.clean_ask(a), seed=3)
            for key in ("answer", "answers", "wrong", "why"):
                self.assertNotIn(key, p, k)
        o = lp.play_ask(lp.clean_ask(ASKS["order"]), seed=3)
        self.assertNotEqual([x["i"] for x in o["items"]], [0, 1, 2, 3])                      # mixed up
        self.assertNotIn("b", lp.play_ask(lp.clean_ask(ASKS["sort"]))["items"][0])
        self.assertIs(lp.play_ask(lp.clean_ask(ASKS["slider"]))["goal"], True)


class PlayTests(unittest.TestCase):
    def setUp(self):
        self.c = db()
        self.lid = lesson_with(self.c, [ASKS["choice"], ASKS["number"], ASKS["order"]])

    def test_retry_then_show_and_misses_go_to_the_notebook(self):
        out = lp.check(self.c, self.lid, 0, 0, now=T0)
        self.assertEqual((out["right"], out["done"], out["left"]), (False, False, 1))
        self.assertIn("Oxygen", out["note"])
        self.assertNotIn("answer", out)                                                      # not yet
        out = lp.check(self.c, self.lid, 0, 1, now=T0)
        self.assertEqual((out["right"], out["done"], out["xp"], out["words"]), (True, True, lp.XP_RETRY, "Iron"))
        again = lp.check(self.c, self.lid, 0, 0, now=T0)
        self.assertEqual((again["right"], again["xp"]), (True, 0))                          # settled: no more tries, no more XP
        out = lp.check(self.c, self.lid, 1, show=True, now=T0)
        self.assertEqual((out["done"], out["right"], out["words"]), (True, False, "56"))
        notebook = study.mistakes(self.c, "Science", now=T0 + 2 * DAY, everything=True)["mistakes"]
        self.assertEqual(sorted(m["question"] for m in notebook), ["7 x 8?", "Which is a metal?"])
        self.assertEqual({m["kind"] for m in notebook}, {"lesson"})
        self.assertTrue(all(m["count"] == 1 for m in notebook))                              # filed once each

    def test_two_choices_get_one_try(self):
        lid = lesson_with(self.c, [{"kind": "choice", "ask": "Bigger?", "choices": ["2", "3"], "answer": 1}, ASKS["number"]])
        out = lp.check(self.c, lid, 0, 0, now=T0)
        self.assertEqual((out["done"], out["words"]), (True, "3"))

    def test_finish_scores_first_tries_and_xp_once_a_day(self):
        lp.check(self.c, self.lid, 0, 1, now=T0)
        lp.check(self.c, self.lid, 1, "50", now=T0); lp.check(self.c, self.lid, 1, "56", now=T0)
        lp.check(self.c, self.lid, 2, [0, 1, 2, 3], now=T0)
        out = lp.finish_play(self.c, self.lid, now=T0)
        self.assertEqual((out["right"], out["total"]), (2, 3))
        self.assertEqual(out["xp"], lp.XP_FIRST * 2 + lp.XP_RETRY + lp.XP_LESSON)
        lp.check(self.c, self.lid, 0, 1, now=T0 + 60)                                          # replay the same day
        self.assertEqual(lp.finish_play(self.c, self.lid, now=T0 + 60)["xp"], 0)
        self.assertEqual(lp.check(self.c, self.lid, 0, 1, now=T0 + DAY)["xp"], lp.XP_FIRST)  # tomorrow it counts again
        row = lessons.get_lesson(self.c, self.lid)
        self.assertEqual((row["plays"], row["score"], row["total"]), (2, 1, 3))

    def test_mastery_needs_more_than_one_lucky_answer(self):
        self.assertEqual(lp.mastery_of([1]), 0.5)
        self.assertEqual(lp.mastery_of([1, 1]), 0.8)
        self.assertEqual(lp.mastery_of([1, 1, 1, 1, 1, 1]), 1.0)
        self.assertLess(lp.mastery_of([1, 1, 1, 1, 0]), lp.mastery_of([0, 1, 1, 1, 1]))   # the newest counts most
        self.assertIsNone(lp.mastery_of([]))

    def test_path_marks_where_you_are(self):
        a = lessons.path_add(self.c, "Science", "Metals")[0]
        lessons.link_node(self.c, a["id"], self.lid)
        lessons.path_add(self.c, "Science", "Gases")
        p = lessons.path(self.c, "Science")
        self.assertTrue(p[0].get("current"))
        for i, r in ((0, 1), (1, "56"), (2, [0, 1, 2, 3])):
            lp.check(self.c, self.lid, i, r, now=T0)
        p = lessons.path(self.c, "Science")
        self.assertGreaterEqual(p[0]["mastery"], 0.8)
        self.assertTrue(p[1].get("current"))


class StreakTests(unittest.TestCase):
    def test_streak_with_freezes(self):
        days = {f"2026-11-{d:02d}" for d in range(1, 8)}                                     # 7 days: earns a freeze
        self.assertEqual(lp.streak_of(days, "2026-11-07"), (7, 1, 7))
        self.assertEqual(lp.streak_of(days | {"2026-11-09"}, "2026-11-09"), (8, 0, 8))        # the 8th was covered
        self.assertEqual(lp.streak_of(days | {"2026-11-11"}, "2026-11-11"), (1, 0, 7))        # two missed: gone
        self.assertEqual(lp.streak_of(days, "2026-11-08")[0], 7)                              # today isn't over yet
        self.assertEqual(lp.streak_of(set(), "2026-11-08"), (0, 0, 0))

    def test_levels(self):
        self.assertEqual(lp.level_of(0)["level"], 1)
        self.assertEqual(lp.level_of(99)["level"], 1)
        self.assertEqual(lp.level_of(100)["level"], 2)
        self.assertEqual(lp.level_of(300)["level"], 3)
        self.assertEqual(lp.level_of(350)["into"], 50)

    def test_stats_goal_and_badges(self):
        c = db()
        lid = lesson_with(c, [ASKS["choice"], ASKS["number"]])
        lp.check(c, lid, 0, 1, now=T0)
        s = lp.stats(c, now=T0)
        self.assertEqual((s["goal"]["problems"], s["goal"]["met"]), (1, False))
        lp.check(c, lid, 1, "56", now=T0)
        lp.finish_play(c, lid, now=T0)
        s = lp.stats(c, now=T0)
        self.assertTrue(s["goal"]["met"])
        self.assertEqual(s["streak"]["days"], 1)
        self.assertEqual(s["week"], s["xp"])
        self.assertTrue(next(b for b in s["badges"] if b["key"] == "first")["have"])
        self.assertEqual(lp.stats(c, now=T0 + 7 * DAY)["last_week"], s["xp"])


class PracticeTests(unittest.TestCase):
    def test_missed_ones_come_first_and_lessons_mix(self):
        c = db()
        a = lesson_with(c, [ASKS["choice"], ASKS["number"], ASKS["blank"]])
        b = lesson_with(c, [ASKS["order"], ASKS["sort"], ASKS["multi"]])
        lp.check(c, a, 1, "1", now=T0); lp.check(c, a, 1, "56", now=T0)                     # missed 7x8 first time
        for i, r in ((0, 1), (2, "100")):
            lp.check(c, a, i, r, now=T0)
        for i, r in ((0, [0, 1, 2, 3]), (1, [0, 1, 0]), (2, [0, 2])):
            lp.check(c, b, i, r, now=T0)
        p = lp.practice(c, "Science", now=T0 + DAY)
        self.assertEqual(len(p["items"]), 5)
        self.assertEqual((p["items"][0]["lesson"], p["items"][0]["step"]), (a, 1))
        self.assertEqual(len({x["lesson"] for x in p["items"]}), 2)
        for it in p["items"]:
            self.assertNotIn("answer", it["ask"])
        it = p["items"][0]
        out = lp.check(c, it["lesson"], it["step"], "56", mode="practice", run=p["id"], now=T0 + DAY)
        self.assertEqual((out["right"], out["xp"]), (True, lp.XP_PRACTICE))
        self.assertEqual(lp.practice_finish(c, p["id"], now=T0 + DAY)["right"], 1)
        self.assertEqual(len(study.mistakes(c, "Science", now=T0 + 9 * DAY, everything=True)["mistakes"]), 1)   # practice doesn't file more

    def test_nothing_to_practise(self):
        with self.assertRaises(lp.PlayError):
            lp.practice(db(), "Empty")


if __name__ == "__main__":
    unittest.main()
