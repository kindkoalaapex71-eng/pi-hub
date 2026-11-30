# Coco's own check-ins (pi/pulses.py): made by themselves from what happens, a plain check before anything is said,
# closing quietly when the thing already happened, one Lookout alert when it didn't, repeats, quiet hours, cancel and
# snooze, and the assistant's schedule_checkin tool. Temp database; nothing real is called.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_pulses -v

import datetime
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ahead import Base  # noqa: E402

import pulses  # noqa: E402

DAY = 86400


class Pulses(Base):
    def scan(self, now=None):
        with self.db() as c:
            return pulses.scan(c, now or self.now)

    def fire(self, now, quiet=False):
        with self.db() as c:
            return pulses.fire(c, now, quiet=quiet)

    def alerts(self):
        return [dict(r) for r in self.sql("SELECT * FROM alerts")]

    def pulse(self, key):
        return dict(self.sql("SELECT * FROM pulses WHERE key = ?", key)[0])

    def test_a_deadline_gets_a_check_in_three_days_before_once(self):
        did = self.deadline("History", "DBQ essay", 5)
        self.assertEqual(self.scan(), 1)
        self.assertEqual(self.scan(), 0)                                     # one pulse per thing
        p = self.pulse(f"deadline:{did}")
        self.assertAlmostEqual(p["at"], self.now + 2 * DAY, delta=5)
        self.assertEqual((p["made_by"], p["status"], p["check_kind"]), ("coco", "waiting", "deadline"))

    def test_started_work_closes_the_check_in_quietly_and_logs_it(self):
        did = self.deadline("History", "DBQ essay", 5)
        self.scan()
        self.note("History", "DBQ thesis: the New Deal changed what Americans expected of the federal government.", created=self.now + DAY)
        out = self.fire(self.now + 2 * DAY + 10)
        self.assertEqual(len(out["closed"]), 1)
        self.assertEqual(self.alerts(), [])                                  # silent
        self.assertEqual(self.pulse(f"deadline:{did}")["status"], "closed")
        log = [r["what"] for r in self.sql("SELECT what FROM hub_log")]
        self.assertTrue(any("closed by itself" in w for w in log))

    def test_not_started_raises_one_lookout_alert_with_the_reason(self):
        did = self.deadline("History", "DBQ essay", 5)
        self.scan()
        out = self.fire(self.now + 2 * DAY + 10)
        self.assertEqual(len(out["raised"]), 1)
        a = self.alerts()
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]["kind"], "pulse")
        self.assertIn("nothing new has been saved for History", a[0]["body"])
        self.assertEqual(self.pulse(f"deadline:{did}")["status"], "raised")
        self.fire(self.now + 2 * DAY + 600)
        self.assertEqual(len(self.alerts()), 1)                              # not raised twice

    def test_failed_turn_in_closes_once_it_was_sent_again(self):
        with self.db() as c:
            sid = c.execute("INSERT INTO submits (item_id, course, title, api, kind, body, status, created) VALUES (7, 'Bio', 'Lab 3', 'x', 'text', 'b', 'failed', ?)", (self.now,)).lastrowid
        self.scan()
        with self.db() as c:
            c.execute("INSERT INTO submits (item_id, course, title, api, kind, body, status, created) VALUES (7, 'Bio', 'Lab 3', 'x', 'text', 'b', 'sent', ?)", (self.now + 60,))
        out = self.fire(self.now + 2 * 3600)
        self.assertEqual(out["closed"], [self.pulse(f"submit:{sid}")["id"]])
        self.assertEqual(self.alerts(), [])

    def test_failed_turn_in_still_failed_is_flagged_and_never_resent(self):
        with self.db() as c:
            c.execute("INSERT INTO submits (item_id, course, title, api, kind, body, status, created) VALUES (7, 'Bio', 'Lab 3', 'x', 'text', 'b', 'failed', ?)", (self.now,))
        self.scan()
        self.fire(self.now + 2 * 3600)
        self.assertIn("never re-sends", self.alerts()[0]["body"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM submits")[0][0], 1)  # nothing new was sent or scheduled

    def test_prepared_but_not_opened_for_two_days(self):
        with self.db() as c:
            iid = c.execute("INSERT INTO ahead_items (kind, key, title, status, finished, created) VALUES ('brief', 'brief:X', 'Brief: X', 'ready', ?, ?)", (self.now, self.now)).lastrowid
        self.scan()
        self.assertEqual(self.fire(self.now + DAY)["raised"], [])            # not yet
        with self.db() as c:
            c.execute("UPDATE ahead_items SET opened = ? WHERE id = ?", (self.now + DAY, iid))
        self.assertEqual(len(self.fire(self.now + 2 * DAY + 5)["closed"]), 1)

    def test_flow_and_ticket_waiting_on_hari(self):
        with self.db() as c:
            c.execute("INSERT INTO flows (id, project, question, status, updated) VALUES ('f1', 'R', 'Which dataset?', 'review', ?)", (self.now,))
            c.execute("INSERT INTO factory_tickets (id, repo, title, state, updated) VALUES (3, 'tars', 'Fix wake word', 'needs_you', ?)", (self.now,))
        self.assertEqual(self.scan(), 2)
        with self.db() as c:
            c.execute("UPDATE flows SET status = 'done'")
        out = self.fire(self.now + DAY + 5)
        self.assertEqual((len(out["closed"]), len(out["raised"])), (1, 1))
        self.assertIn("Fix wake word", self.alerts()[0]["body"])

    def test_quiet_hours_hold_everything(self):
        with self.db() as c:
            pulses.add(c, self.now - 10, "note", "Check the poster", "You asked.", made_by="hari")
        self.assertEqual(self.fire(self.now, quiet=True), {"closed": [], "raised": []})
        self.assertEqual(self.sql("SELECT status FROM pulses")[0][0], "waiting")

    def test_a_daily_check_in_comes_back(self):
        with self.db() as c:
            pid = pulses.add(c, self.now - 10, "note", "Practice violin", "", made_by="hari", repeat="daily")
        self.fire(self.now)
        r = self.sql("SELECT status, at FROM pulses WHERE id = ?", pid)[0]
        self.assertEqual(r["status"], "waiting")
        self.assertAlmostEqual(r["at"], self.now - 10 + DAY, delta=2)

    def test_cancel_and_snooze(self):
        with self.db() as c:
            a = pulses.add(c, self.now + 100, "note", "One", made_by="hari")
            b = pulses.add(c, self.now + 100, "note", "Two", made_by="hari")
            pulses.cancel(c, a)
            pulses.snooze(c, b, 48, now=self.now)
            with self.assertRaises(pulses.PulseError):
                pulses.cancel(c, a)
            rows = {r["id"]: dict(r) for r in c.execute("SELECT * FROM pulses")}
        self.assertEqual(rows[a]["status"], "cancelled")
        self.assertAlmostEqual(rows[b]["at"], self.now + 48 * 3600, delta=2)

    def test_the_assistant_tool_really_schedules_it(self):
        state = {"did": []}
        with self.db() as c:
            out = pulses.from_assistant(c, {"when": "thursday", "what": "Has the robotics budget been sent to the coach?", "why": "Hari said he'd do it this week."}, state, now=self.now)
            p = dict(c.execute("SELECT * FROM pulses WHERE id = ?", (out["id"],)).fetchone())
        self.assertEqual(datetime.datetime.fromtimestamp(p["at"]).weekday(), 3)
        self.assertEqual((p["status"], p["made_by"], p["check_kind"]), ("waiting", "coco", "note"))
        self.assertIn("check-in", state["did"][0])

    def test_the_assistant_tool_ties_a_named_deadline_to_its_check(self):
        did = self.deadline("History", "DBQ essay", 6)
        with self.db() as c:
            out = pulses.from_assistant(c, {"when": "in 2 days", "what": "Check the DBQ essay is started"}, now=self.now)
            p = dict(c.execute("SELECT * FROM pulses WHERE id = ?", (out["id"],)).fetchone())
        self.assertEqual((p["check_kind"], p["ref"]), ("deadline", str(did)))

    def test_bad_when_is_refused_in_plain_words(self):
        with self.db() as c:
            with self.assertRaises(pulses.PulseError):
                pulses.from_assistant(c, {"when": "whenever", "what": "x"}, now=self.now)

    def test_tool_schema_is_valid_json_for_the_brain(self):
        f = json.loads(json.dumps(pulses.TOOL))["function"]
        self.assertEqual(f["name"], "schedule_checkin")
        self.assertEqual(f["parameters"]["required"], ["when", "what"])


if __name__ == "__main__":
    unittest.main()
