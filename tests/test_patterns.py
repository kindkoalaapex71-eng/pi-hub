# Patterns: the hub learns what you usually do from a log of what you did, offers it just before, and can be told to stop.
# The history here is written straight into the log, as if these days had happened. No brain. Everything is made up.

import datetime
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import daily  # noqa: E402
import patterns  # noqa: E402


def same_kind_days(now, n):
    """The last n days that are the same kind of day as today (weekday or weekend), as seconds at this same time of day."""
    today_is_weekday = datetime.datetime.fromtimestamp(now).weekday() < 5
    out, i = [], 1
    while len(out) < n:
        t = now - i * 86400
        if (datetime.datetime.fromtimestamp(t).weekday() < 5) == today_is_weekday:
            out.append(t)
        i += 1
    return out


class PatternTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = pi.CFG.get("patterns_on", True)
        pi.CFG["patterns_on"] = True

        async def no_brain(*a, **k):
            raise AssertionError("patterns must not call the brain")
        assistant.chat = no_brain
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        self.now = time.time()
        clock = datetime.datetime.fromtimestamp(self.now)
        if (clock.hour, clock.minute) >= (23, 45) or (clock.hour, clock.minute) < (0, 15):
            self.skipTest("the made-up history sits a few minutes either side of now, which would straddle midnight")
        self.days = same_kind_days(self.now, 8)

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        pi.CFG["patterns_on"] = self.keep
        await super().asyncTearDown()

    def history(self):
        """Eight days of use. Calculus opened around now on six of them, 'due' ten minutes later on five, a timer right after on four."""
        with pi.db() as c:
            for i, t in enumerate(self.days):
                midnight = datetime.datetime.combine(datetime.datetime.fromtimestamp(t).date(), datetime.time()).timestamp()
                c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'cmd', 'tasks')", (max(midnight + 60, t - 6 * 3600),))      # every day, hours earlier: proves the hub was used
                if i < 6:
                    c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'open', 'school/Calculus')", (t - 300,))
                if i < 5:
                    c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'cmd', 'due')", (t + 300,))
                if i < 4:
                    c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'cmd', 'timer')", (t + 420,))

    async def test_nothing_is_guessed_from_too_little(self):
        st, now = await self.call("GET", "/api/patterns/now")
        self.assertEqual((now["suggestions"], [c[1] for c in now["chips"]], now["focus"]), ([], ["What first?", "What's due", "Today", "To-dos"], 25))
        with pi.db() as c:
            for t in self.days[:2]:                                                                                    # two days is not a pattern
                c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'open', 'school/Calculus')", (t,))
            self.assertEqual(patterns.learn(c, self.now), [])
            c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'open', 'school/Calculus')", (self.days[2] + 5 * 3600,))      # a third day, but at a different time of day
            self.assertEqual(patterns.learn(c, self.now), [])
        st, view = await self.call("GET", "/api/patterns")
        self.assertEqual((view["on"], view["patterns"], view["events"], view["learned"]["focus_known"]), (True, [], 3, False))

    async def test_it_learns_times_and_what_follows_what_and_offers_them(self):
        self.history()
        with pi.db() as c:
            found = {p["id"]: p for p in patterns.learn(c, self.now)}
        kind = "wd" if datetime.datetime.fromtimestamp(self.now).weekday() < 5 else "we"
        self.assertEqual({k for k in found if k.startswith("time|")}, {f"time|cmd|tasks|{kind}", f"time|open|school/Calculus|{kind}", f"time|cmd|due|{kind}", f"time|cmd|timer|{kind}"})
        cal = found[f"time|open|school/Calculus|{kind}"]
        self.assertEqual(cal["days"], 6); self.assertIn(cal["of"], (7, 8));          # 8 weekend days reach back past the four weeks it looks at
        self.assertTrue(cal["text"].startswith("You usually open Calculus around "))
        self.assertEqual(found["then|cmd|due|cmd|timer"]["text"], "After you check what's due, you usually start a focus timer.")
        self.assertEqual(found["then|cmd|due|cmd|timer"]["why"], "4 of the last 5 times.")

        st, now = await self.call("GET", "/api/patterns/now")
        ids = [s["id"] for s in now["suggestions"]]
        self.assertEqual(ids, [f"time|open|school/Calculus|{kind}", f"time|cmd|due|{kind}"])                           # the two strongest, not the 9 am one
        opens, due = now["suggestions"]
        self.assertEqual((opens["text"], opens["act"], opens["label"]), ("You usually open Calculus about now.", {"go": ["school", "Calculus"]}, "Open it"))
        self.assertEqual((due["lookup"], due["answer"], due["label"]), (True, "Nothing is due in the next 7 days.", "Show me"))      # the answer is already there
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM activity WHERE kind = 'cmd' AND key = 'due' AND ts > ?", (self.now - 60,)).fetchone()[0], 0)      # looking it up for you isn't counted as you doing it

        st, out = await self.call("POST", "/api/patterns/seen", {"kind": "open", "key": "school/Calculus"})            # you open Calculus yourself
        self.assertTrue(out["ok"])
        st, now = await self.call("GET", "/api/patterns/now")
        self.assertEqual([s["id"] for s in now["suggestions"]], ["then|open|school/Calculus|cmd|due", f"time|cmd|timer|{kind}"])      # "due" is offered once, not twice for two reasons
        self.assertEqual(now["suggestions"][0]["text"], "You usually check what's due next.")
        await self.call("POST", "/api/assistant", {"text": "due"})                                                     # you do that too: now it expects the timer
        st, now = await self.call("GET", "/api/patterns/now")
        self.assertEqual([(s["text"], s["act"]) for s in now["suggestions"]][0], ("You usually start a focus timer next.", {"cmd": "timer 25"}))
        self.assertNotIn(f"time|cmd|due|{kind}", [s["id"] for s in now["suggestions"]])                                # done today, so not offered again

    async def test_you_can_stop_one_pattern_switch_it_off_or_make_it_forget(self):
        self.history()
        kind = "wd" if datetime.datetime.fromtimestamp(self.now).weekday() < 5 else "we"
        cal, due = f"time|open|school/Calculus|{kind}", f"time|cmd|due|{kind}"
        st, view = await self.call("POST", "/api/patterns/feedback", {"id": cal, "answer": "never"})
        self.assertTrue(next(p for p in view["patterns"] if p["id"] == cal)["stopped"])
        st, view = await self.call("POST", "/api/patterns/feedback", {"id": due, "answer": "later"})
        st, now = await self.call("GET", "/api/patterns/now")
        self.assertEqual([s["id"] for s in now["suggestions"]], [f"time|cmd|timer|{kind}"])
        with pi.db() as c:                                                                                             # "not now" is only for today; "stop" is for good
            tomorrow = same_kind_days(self.now + 9 * 86400, 1)[0] if False else self.now
            c.execute("UPDATE pattern_feedback SET ts = ts - 86400 WHERE answer = 'later'")
            self.assertEqual([s["id"] for s in patterns.suggest(c, tomorrow)], [due, f"time|cmd|timer|{kind}"])
        st, view = await self.call("POST", "/api/patterns/feedback", {"id": cal, "answer": "ok"})
        self.assertFalse(next(p for p in view["patterns"] if p["id"] == cal)["stopped"])
        with pi.db() as c:                                                                                             # stopping one reason for a thing stops the thing
            c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'cmd', 'due')", (self.now - 30,))
            patterns.feedback(c, "then|cmd|due|cmd|timer", "never", self.now)
            self.assertEqual({r["pid"] for r in c.execute("SELECT pid FROM pattern_feedback WHERE answer = 'never'")}, {"then|cmd|due|cmd|timer", f"time|cmd|timer|{kind}"})
            self.assertNotIn({"cmd": "timer 25"}, [s["act"] for s in patterns.suggest(c, self.now)])
            patterns.feedback(c, f"time|cmd|timer|{kind}", "ok", self.now)
            c.execute("DELETE FROM activity WHERE ts > ?", (self.now - 60,))
        st, bad = await self.call("POST", "/api/patterns/feedback", {"id": cal, "answer": "explode"})
        self.assertEqual(st, 502)

        st, view = await self.call("POST", "/api/patterns/on", {"on": False})
        self.assertFalse(view["on"])
        before = view["events"]
        await self.call("POST", "/api/assistant", {"text": "grades"}); await self.call("POST", "/api/patterns/seen", {"kind": "open", "key": "school/Calculus"})
        st, now = await self.call("GET", "/api/patterns/now")
        st, view = await self.call("GET", "/api/patterns")
        self.assertEqual((now["suggestions"], view["events"]), ([], before))                                           # off: nothing offered, nothing logged
        await self.call("POST", "/api/patterns/on", {"on": True})
        for bad in ({"kind": "open", "key": "school/No Such Class"}, {"kind": "open", "key": "mars"}, {"kind": "cmd", "key": "due"}):      # only real places, and only the screen's own "open"
            st, out = await self.call("POST", "/api/patterns/seen", bad)
            self.assertFalse(out["ok"], bad)
        st, view = await self.call("POST", "/api/patterns/forget", {})
        self.assertEqual((view["patterns"], view["events"]), ([], 0))

    async def test_it_learns_your_defaults_and_uses_them(self):
        now = self.now
        with pi.db() as c:
            for i, (mins, title) in enumerate(((40, "Problem set 7"), (50, "Problem set 8"), (45, "Essay one"), (20, "Problem set 7"), (15, "Essay one (part 2 of 2)"), (30, "Problem set 6"), (35, "Problem set 6"))):
                c.execute("INSERT INTO focus_log (at, mins, title) VALUES (?,?,?)", (now - (i + 1) * 7200, mins, title))
            for title in ("Problem set 6", "Problem set 7", "Essay one", "Never worked on"):
                c.execute("INSERT INTO deadlines (project, title, kind, due, done, created) VALUES ('Calculus', ?, 'assignment', ?, ?, 1)", (title, now - 86400, now - 3600))
            self.assertEqual(patterns.focus_default(c), 35)                                                            # the middle of your sessions, to the nearest 5
            self.assertEqual(patterns.learned_estimates(c), {"assignment": 60})                                        # 65, 60 and 60 minutes on three handed-in assignments
            c.execute("INSERT INTO deadlines (project, title, kind, due, created) VALUES ('Calculus', 'Problem set 9', 'assignment', ?, 1)", (now + 20 * 3600,))
            t = daily.tonight(c, {"bedtime": "22:00"}, datetime.datetime.now().replace(hour=15, minute=2).timestamp())
            self.assertEqual((t["learned"], [(b["mins"], b["title"]) for b in t["blocks"]]), ({"assignment": 60}, [(45, "Problem set 9 (part 1 of 2)"), (15, "Problem set 9 (part 2 of 2)")]))
            off = daily.tonight(c, {"bedtime": "22:00", "patterns_on": False}, datetime.datetime.now().replace(hour=15, minute=2).timestamp())
            self.assertEqual([(b["mins"], b["title"]) for b in off["blocks"]], [(40, "Problem set 9")])                 # switched off: back to the standard guess
        st, out = await self.call("POST", "/api/assistant", {"text": "timer"})
        self.assertEqual(out["timer"], 35)                                                                             # "timer" with no number is your usual length
        st, out = await self.call("POST", "/api/assistant", {"text": "timer 10"})
        self.assertEqual(out["timer"], 10)
        st, view = await self.call("GET", "/api/patterns")
        self.assertEqual((view["learned"]["focus"], view["learned"]["focus_known"], view["learned"]["estimates"]), (35, True, {"assignment": 60}))
        with pi.db() as c:                                                                                             # the things you look up most become the quick buttons
            for i in range(3):
                c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'cmd', 'grades')", (now - i * 86400 - 50,))
            self.assertEqual([x[1] for x in patterns.chips(c, now)][0], "Grades")
        st, p = await self.call("POST", "/api/focus", {"mins": 30, "title": "Problem set 9"})
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT title FROM focus_log ORDER BY id DESC LIMIT 1").fetchone()[0], "Problem set 9")

    async def test_usual_start_moves_the_evening_plan(self):
        base = datetime.datetime.now().replace(hour=15, minute=0, second=0, microsecond=0)
        if base.weekday() >= 5:
            base -= datetime.timedelta(days=base.weekday() - 4)                                                        # the rule is about school days
        with pi.db() as c:
            n, d = 0, base
            while n < 3:                                                                                               # three school days, first session each started at 7:10 pm
                d -= datetime.timedelta(days=1)
                if d.weekday() < 5:
                    c.execute("INSERT INTO focus_log (at, mins, title) VALUES (?, 30, '')", (d.replace(hour=19, minute=40).timestamp(),)); n += 1
            self.assertEqual(patterns.clock_words(patterns.usual_start(c, base.timestamp())), "7:10 pm")
            c.execute("INSERT INTO deadlines (project, title, kind, due, created) VALUES ('Calculus', 'Vocab', 'reading', ?, 1)", (base.timestamp() + 20 * 3600,))
            t = daily.tonight(c, {"bedtime": "22:00"}, base.timestamp())
            self.assertEqual((t["usually"], t["blocks"][0]["time"]), ("7:10 pm", "7:10 pm"))
            late = daily.tonight(c, {"bedtime": "22:00"}, base.replace(hour=20).timestamp())                            # already past your usual time: start now
            self.assertEqual((late["usually"], late["blocks"][0]["time"]), ("", "8:05 pm"))

    async def test_an_app_you_usually_open_is_offered_by_name(self):
        st, r = await self.call("POST", "/api/patterns/seen", {"kind": "open", "key": "app/Flashcards"})
        self.assertEqual(r, {"ok": True})
        st, r = await self.call("POST", "/api/patterns/seen", {"kind": "open", "key": "app/<script>"})
        self.assertEqual(r, {"ok": False})                                                                          # only plain names are logged
        with pi.db() as c:
            c.execute("DELETE FROM activity")
            for i, t in enumerate(self.days):
                midnight = datetime.datetime.combine(datetime.datetime.fromtimestamp(t).date(), datetime.time()).timestamp()
                c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'cmd', 'tasks')", (max(midnight + 60, t - 6 * 3600),))
                if i < 6:
                    c.execute("INSERT INTO activity (ts, kind, key) VALUES (?, 'open', 'app/Flashcards')", (t - 300,))
            got = patterns.suggest(c, self.now)
        self.assertEqual([(s["act"], "open Flashcards" in s["text"]) for s in got], [({"app": "Flashcards"}, True)])

if __name__ == "__main__":
    unittest.main()
