# Lookout: the checks, the alert list, details picked out of notes, rules that run by themselves, the brain's second
# look, the goal coach, the night shift and the activity log. The brain here is a stand-in that returns canned text.
# Everything is made up.

import datetime
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import planner  # noqa: E402
import quick  # noqa: E402
import watcher  # noqa: E402

DAY = 86400


def noon(now, days):
    d = datetime.datetime.fromtimestamp(now).date() + datetime.timedelta(days=days)
    return datetime.datetime(d.year, d.month, d.day, 12, 0).timestamp()


class LookoutTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k) for k in ("lookout_on", "lookout_brain", "assistant_url", "assistant_model", "bedtime", "pc_mac")}
        pi.CFG.update(lookout_on=True, lookout_brain=True, assistant_url="", bedtime="22:00")
        self.replies, self.asked = [], []

        async def fake(app, cfg, messages, **k):
            self.asked.append(messages)
            if not self.replies:
                raise assistant.AssistantError("no brain in this test")
            return {"content": self.replies.pop(0)}, {"prompt_tokens": 10, "completion_tokens": 5}
        assistant.chat = fake
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        self.now = time.time()
        self.buzzed = []
        self.env = pi.lookout_env(self.pi_server.app)
        self.env["buzz"] = self.buzzed.append

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        for k, v in self.keep.items():
            if v is None:
                pi.CFG.pop(k, None)
            else:
                pi.CFG[k] = v
        await super().asyncTearDown()

    def kinds(self, rows):
        return sorted({a["kind"] for a in rows})

    async def test_checks_flag_and_clear(self):
        with pi.db() as c:
            soon = planner.add_deadline(c, "Calculus", "Problem set 7", self.now + 2 * 3600)
            for t in ("Essay draft", "Lab write-up", "Reading log"):
                planner.add_deadline(c, "Calculus", t, noon(self.now, 4))
            planner.add_deadline(c, "Calculus", "Unit 4 test", noon(self.now, 1), "exam")
            found = watcher.scan(c, pi.CFG, self.now)
            by = {a["kind"]: a for a in found}
            self.assertEqual((by["soon"]["level"], by["pile"]["level"], by["test"]["level"]), ("urgent", "heads", "heads"))
            self.assertIn("Problem set 7", by["soon"]["title"])
            self.assertIn("3 things due", by["pile"]["title"])
            new = watcher.sync(c, found, self.now)
            self.assertEqual(len(new), len(found))
            self.assertEqual(watcher.sync(c, watcher.scan(c, pi.CFG, self.now), self.now), [])               # nothing is flagged twice
            self.assertEqual(watcher.alerts(c, self.now)[0]["level"], "urgent")                              # urgent sorts first
            c.execute("UPDATE deadlines SET done = ? WHERE id = ?", (self.now, soon))                         # he did it: the alert goes away by itself
            watcher.sync(c, watcher.scan(c, pi.CFG, self.now), self.now)
            self.assertNotIn("soon", self.kinds(watcher.alerts(c, self.now)))
            c.execute("INSERT INTO focus_log (at, mins, title) VALUES (?, 30, 'Unit 4 test')", (self.now - 3600,))   # and studying clears the test warning
            self.assertNotIn("test", self.kinds(watcher.scan(c, pi.CFG, self.now)))
            self.assertTrue(any("Flagged" in r["what"] for r in watcher.activity(c)))

    async def test_later_stop_and_quiet_hours(self):
        with pi.db() as c:
            planner.add_deadline(c, "Calculus", "Problem set 7", self.now + 2 * 3600)
            watcher.sync(c, watcher.scan(c, pi.CFG, self.now), self.now)
            for x in watcher.alerts(c, self.now):                           # run on a Saturday or Sunday, the "set for a weekend, is that right?" check joins it
                if x["kind"] == "wkend":
                    watcher.answer(c, x["id"], "done", now=self.now)
            a = watcher.alerts(c, self.now)[0]
        st, now = await self.call("GET", "/api/lookout/now")
        self.assertEqual((st, now["on"], now["count"]), (200, True, 1))
        await self.call("POST", "/api/lookout/alert", {"id": a["id"], "answer": "later", "mins": 30})
        with pi.db() as c:
            self.assertEqual(watcher.alerts(c, self.now), [])
            self.assertEqual(len(watcher.alerts(c, self.now + 31 * 60)), 1)                                   # back after the snooze
        st, full = await self.call("POST", "/api/lookout/alert", {"id": a["id"], "answer": "stop", "full": True})
        self.assertEqual([m["kind"] for m in full["muted"]], ["soon"])
        with pi.db() as c:
            self.assertNotIn("soon", self.kinds(watcher.sync(c, watcher.scan(c, pi.CFG, self.now), self.now)))   # that kind stays off
        night = datetime.datetime(2026, 11, 25, 23, 30).timestamp()
        day = datetime.datetime(2026, 11, 25, 16, 0).timestamp()
        self.assertEqual((watcher.quiet(pi.CFG, night), watcher.quiet(pi.CFG, day), watcher.quiet(pi.CFG, day - 12 * 3600)), (True, False, True))

    async def test_details_in_a_note_become_an_offer(self):
        got = watcher.details_from("We went over limits today.\nCalc test on Friday covers chapter 4. Nothing else.", "Calculus", self.now)
        self.assertEqual((len(got), got[0]["kind"], got[0]["project"]), (1, "exam", "Calculus"))
        with pi.db() as c:
            new = watcher.detail_alerts(c, "The lab report is due next tuesday at 5pm.", "Calculus", now=self.now)
            self.assertEqual((len(new), new[0]["kind"], new[0]["act"]["label"]), (1, "detail", "Add the deadline"))
            self.assertEqual(watcher.detail_alerts(c, "The lab report is due next tuesday at 5pm.", "Calculus", now=self.now), [])
            self.assertEqual(planner.deadlines(c), [])                                                       # nothing is added until he taps
        st, r = await self.call("POST", "/api/lookout/act", {"id": new[0]["id"]})
        self.assertEqual((st, r["said"]), (200, "Added to your deadlines."))
        with pi.db() as c:
            self.assertEqual(len(planner.deadlines(c)), 1)
            self.assertEqual(watcher.detail_alerts(c, "Lab report due next tuesday", "Calculus", now=self.now), [])   # already a deadline: not offered again
        row = next(x for x in r["activity"] if x["can_undo"])
        st, r = await self.call("POST", "/api/lookout/undo", {"id": row["id"]})
        with pi.db() as c:
            self.assertEqual(planner.deadlines(c), [])

    async def test_rules_run_by_themselves_once(self):
        hhmm = datetime.datetime.fromtimestamp(self.now - 60).strftime("%H:%M")
        st, bad = await self.call("POST", "/api/lookout/rules", {"name": "Bad", "when_kind": "time", "when_arg": hhmm, "steps": "email my teacher"})
        self.assertEqual(st, 502)
        st, d = await self.call("POST", "/api/lookout/rules", {"name": "Evening check", "when_kind": "time", "when_arg": hhmm, "steps": "show: Time to start, {title}\ntasks\nsend turn-in"})
        self.assertEqual((st, d["rules"][0]["when_words"]), (200, f"At {hhmm}, daily"))
        if datetime.datetime.fromtimestamp(self.now).strftime("%H:%M") < "00:02":
            self.skipTest("the rule's time would be yesterday")
        new = await watcher.tick(self.pi_server.app, self.env, self.now)
        with pi.db() as c:
            notes = [a for a in watcher.alerts(c, self.now) if a["kind"] == "note"]
            self.assertEqual([a["title"] for a in notes], ["Time to start, Evening check"])
            log = next(r for r in watcher.activity(c) if r["what"].startswith("Ran your rule"))
            self.assertIn("Turn-in: none is waiting", log["detail"])                                          # the send step ran, and said there was nothing to send
            self.assertEqual(watcher.rules(c)[0]["runs"], 1)
        await watcher.tick(self.pi_server.app, self.env, self.now + 120)
        with pi.db() as c:
            self.assertEqual(watcher.rules(c)[0]["runs"], 1)                                                  # once per day, not once per look

    async def test_rule_set_off_by_a_new_deadline_and_ask_first(self):
        await watcher.tick(self.pi_server.app, self.env, self.now)                                            # the first look only sets the marks
        await self.call("POST", "/api/lookout/rules", {"name": "New work", "when_kind": "deadline", "steps": "phone: New: {title} for {class}, {when}"})
        await self.call("POST", "/api/lookout/rules", {"name": "Careful", "when_kind": "deadline", "steps": "wake pc", "ask_first": True})
        with pi.db() as c:
            planner.add_deadline(c, "Calculus", "Worksheet 9", noon(self.now, 5))
        await watcher.tick(self.pi_server.app, self.env, self.now + 60)
        st, feed = await self.call("GET", "/api/lookout/phone?after=0")
        titles = [a["title"] for a in feed["alerts"]]
        self.assertTrue(any(t.startswith("New: Worksheet 9 for Calculus") for t in titles), titles)
        self.assertIn("Run your rule Careful?", titles)                                                       # this one waits for a tap
        self.assertEqual(self.buzzed, ["heads"])
        with pi.db() as c:
            ask = next(a for a in watcher.alerts(c, self.now + 60) if a["kind"] == "rule")
        st, r = await self.call("POST", "/api/lookout/act", {"id": ask["id"]})
        self.assertIn("wake pc: didn't work", r["said"])                                                      # no PC address in this test, and it says so

    async def test_rule_from_a_sentence(self):
        r = watcher.rule_from_words("Every day at 7pm, plan tonight")
        self.assertEqual((r["when_kind"], r["when_arg"], r["steps"]), ("time", "19:00 daily", ["plan tonight"]))
        self.assertEqual(watcher.rule_from_words("when a grade posts, show: A grade came in")["when_kind"], "grade")
        self.assertEqual(watcher.rule_from_words("2 hours before something is due, send turn-in {title}")["when_arg"], "2")
        self.assertIsNone(watcher.rule_from_words("do my homework for me"))
        self.replies = ['Sure! {"name": "Friday wrap", "when_kind": "time", "when_arg": "16:00 weekdays", "steps": ["week", "show: Week done"]}']
        st, d = await self.call("POST", "/api/lookout/rules/draft", {"text": "on school days at four show me my week and say week done"})
        self.assertEqual((st, d["rule"]["when_arg"], d["rule"]["steps"]), (200, "16:00 weekdays", ["week", "show: Week done"]))
        self.replies = ['{"name": "x", "when_kind": "time", "when_arg": "16:00 daily", "steps": ["delete everything"]}']
        st, d = await self.call("POST", "/api/lookout/rules/draft", {"text": "at four wipe it all"})
        self.assertEqual(st, 502)                                                                             # a step the hub doesn't know is refused

    async def test_the_brain_adds_what_rules_cannot_see(self):
        with pi.db() as c:
            planner.add_deadline(c, "Calculus", "Essay draft", noon(self.now, 2))
            planner.add_deadline(c, "Koala grant", "Budget table", noon(self.now, 3))
            c.execute("INSERT INTO mystuff (key, project, place) VALUES ('k', 'Koala grant', 'office')")
            home, online = watcher.picture(c, pi.CFG, self.now), watcher.picture(c, pi.CFG, self.now, online=True)
            self.assertIn("Budget table", home)
            self.assertNotIn("Budget table", online)                                                          # office work never goes to an online brain
            self.replies = [json.dumps([{"title": "Start the essay draft today", "why": "It is due in two days and nothing is logged.", "level": "heads", "command": "focus on Essay draft"},
                                        {"title": "Bad command one", "why": "x", "level": "info", "command": "rm -rf"}, "junk"])]
        new = await watcher.tick(self.pi_server.app, self.env, self.now, force_brain=True)
        brain = [a for a in new if a["kind"] == "brain"]
        self.assertEqual([(a["level"], a["act"].get("cmd")) for a in brain], [("heads", "focus on Essay draft"), ("info", None)])
        with pi.db() as c:
            self.assertEqual(assistant.today_use(c)["questions"], 1)                                          # it counts toward today's use
        self.replies = ["not json at all"]
        self.assertEqual([a for a in await watcher.tick(self.pi_server.app, self.env, self.now + 60, force_brain=True) if a["kind"] == "brain"], [])

    async def test_goal_coach(self):
        st, d = await self.call("POST", "/api/lookout/goals", {"goal": "Raise Calculus to an A", "when": "in 4 weeks", "steps": "Redo quiz 3\nDo ten practice problems\nAsk about the retake"})
        self.assertEqual(st, 200, d)
        g = d["goals"][0]
        self.assertEqual((len(g["steps"]), g["pace"], g["done"]), (3, "on pace", 0))
        st, d = await self.call("POST", f"/api/lookout/goals/{g['id']}/step", {"i": 0, "done": True})
        self.assertEqual(d["goals"][0]["done"], 1)
        with pi.db() as c:
            later = g["steps"][1]["by"] + DAY
            self.assertEqual(watcher.goals(c, later)[0]["pace"], "1 step behind")
            self.assertTrue(any(a["kind"] == "goal" and a["level"] == "heads" for a in watcher.scan(c, pi.CFG, later)))
        st, bad = await self.call("POST", "/api/lookout/goals", {"goal": "", "when": "dec 30"})
        self.assertEqual(st, 502)
        self.replies = ['["Read chapter 1", "Outline the project", "Build it", "Write it up"]']
        st, d = await self.call("POST", "/api/lookout/goals", {"goal": "Finish the science fair project", "when": "in 8 weeks"})
        self.assertEqual([s["text"] for s in d["goals"][-1]["steps"]][:2], ["Read chapter 1", "Outline the project"])   # with no steps given, the brain splits it

    async def test_night_shift(self):
        pi.add_note("Calculus", "note", "Mr. Lee said late work loses 10% a day. The unit 5 quiz is on Friday.")
        self.replies = [json.dumps([{"text": "Mr. Lee takes 10% off per day for late work.", "class": "Calculus"}]), "Start with the unit 5 quiz review."]
        res = await watcher.night(self.pi_server.app, self.env, self.now)
        self.assertIn("wrote your morning brief", res["did"])
        with pi.db() as c:
            rows = watcher.alerts(c, self.now)
            fact = next(a for a in rows if a["act"].get("remember"))
            self.assertTrue(any(a["act"].get("deadline") for a in rows))                                      # the quiz date was found by rule
            self.assertEqual(watcher.overview(c, pi.CFG, self.now)["brief"]["text"], "Start with the unit 5 quiz review.")
            self.assertEqual(assistant.memory(c), [])
        st, r = await self.call("POST", "/api/lookout/act", {"id": fact["id"]})
        with pi.db() as c:
            self.assertEqual([m["text"] for m in assistant.memory(c)], ["Mr. Lee takes 10% off per day for late work."])
        res = await watcher.night(self.pi_server.app, self.env, self.now)                                    # brain down: the night still finishes and says what it skipped
        self.assertTrue(res["missed"])

    async def test_switched_off_does_nothing(self):
        with pi.db() as c:
            planner.add_deadline(c, "Calculus", "Problem set 7", self.now + 2 * 3600)
        st, d = await self.call("POST", "/api/lookout/settings", {"on": False})
        self.assertEqual((st, d["on"]), (200, False))
        self.assertEqual(await watcher.tick(self.pi_server.app, self.env, self.now), [])
        st, now = await self.call("GET", "/api/lookout/now")
        self.assertEqual((now["on"], now["alerts"]), (False, []))
        st, d = await self.call("POST", "/api/lookout/settings", {"night_at": "9:00"})
        self.assertEqual(st, 502)


if __name__ == "__main__":
    unittest.main()
