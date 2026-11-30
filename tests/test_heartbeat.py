# Heartbeat (pi/heartbeat.py): an editable checklist checked by plain rules; free-text lines go to the brain only when
# what it would see has changed, inside a daily budget. The OpenClaw bug (the same question re-asked all day) is the
# reason for test_unchanged_state_makes_zero_brain_calls. Temp database and a counting stand-in brain.
# Run from pi-hub/:  hub\.venv\Scripts\python -m unittest tests.test_heartbeat -v

import asyncio
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ahead import Base  # noqa: E402

import heartbeat  # noqa: E402

DAY = 86400


class Brain:
    def __init__(self, reply='{"notes": []}'):
        self.prompts, self.reply = [], reply

    async def __call__(self, prompt):
        self.prompts.append(prompt)
        return self.reply


class Beat(Base):
    def setUp(self):
        super().setUp()
        self.brain = Brain()

    def beat(self, now=None, ask="default"):
        return asyncio.run(heartbeat.beat(self.app, now=now or self.now, ask=self.brain if ask == "default" else ask))

    def set_list(self, text):
        with self.db() as c:
            heartbeat.save_list(c, text)

    def test_unchanged_state_makes_zero_brain_calls(self):
        self.set_list("Deadlines in the next day\nAnything that looks off about my week")
        self.deadline("Biology", "Unit 6 quiz", 4)
        first = self.beat()
        self.assertEqual(first["brain_calls"], 1)
        for i in range(1, 6):                                       # five more beats, 30 minutes apart, nothing changed
            r = self.beat(self.now + i * 1800)
            self.assertEqual(r["brain_calls"], 0)
            self.assertIn("Nothing changed", r["note"])
        self.assertEqual(len(self.brain.prompts), 1)
        logged = [r["brain_calls"] for r in self.sql("SELECT brain_calls FROM heartbeat_log ORDER BY id")]
        self.assertEqual(logged, [1, 0, 0, 0, 0, 0])

    def test_a_change_asks_once_more(self):
        self.set_list("Anything that looks off about my week")
        self.beat()
        self.deadline("Biology", "Unit 7 test", 3)
        self.assertEqual(self.beat(self.now + 1800)["brain_calls"], 1)
        self.assertEqual(self.beat(self.now + 3600)["brain_calls"], 0)
        self.assertEqual(len(self.brain.prompts), 2)

    def test_rule_lines_never_call_the_brain_and_stay_silent_when_fine(self):
        self.set_list(heartbeat.DEFAULT)
        r = self.beat(ask=None)                                     # the real PC path: it must not be taken at all
        self.assertEqual(r["brain_calls"], 0)
        self.assertEqual(r["found"], [])
        self.assertFalse(r["alert"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM alerts")[0][0], 0)
        self.assertEqual(self.hub.brain_calls(), 0)
        self.assertEqual({x["by"] for x in r["checked"]}, {"deadlines", "turn-ins", "brains", "extension", "pi", "waiting"})

    def test_several_findings_make_one_combined_alert(self):
        self.set_list(heartbeat.DEFAULT)
        self.deadline("Biology", "Unit 6 quiz", 0.5)
        with self.db() as c:
            c.execute("INSERT INTO submits (item_id, course, title, api, kind, body, status, created) VALUES (7, 'Bio', 'Lab 3', 'x', 'text', 'b', 'failed', ?)", (self.now,))
            c.execute("INSERT INTO factory_tickets (id, repo, title, state, updated) VALUES (3, 'tars', 'Fix wake word', 'needs_you', ?)", (self.now - DAY,))
        r = self.beat()
        self.assertEqual(len(r["found"]), 3)
        a = self.sql("SELECT * FROM alerts")
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]["kind"], "beat")
        self.assertIn("Lab 3", a[0]["body"])
        self.beat(self.now + 1800)                                  # the same findings again: no second alert
        self.assertEqual(self.sql("SELECT COUNT(*) FROM alerts")[0][0], 1)

    def test_deadlines_lookout_already_flagged_are_not_repeated(self):
        self.set_list("Deadlines in the next day")
        self.deadline("Biology", "Unit 6 quiz", 0.5)
        with self.db() as c:
            c.execute("INSERT INTO alerts (key, kind, level, title, created) VALUES ('soon:1', 'soon', 'urgent', 'Unit 6 quiz is due in 12 hours', ?)", (self.now,))
        self.assertEqual(self.beat()["found"], [])

    def test_daily_brain_budget(self):
        self.app["cfg"]["heartbeat_brain_calls"] = 2
        self.set_list("Anything odd")
        for i in range(4):
            self.deadline("Biology", f"Quiz {i}", 3 + i)                # a change every time
            self.beat(self.now + i * 60)
        self.assertEqual(len(self.brain.prompts), 2)

    def test_pc_off_means_no_brain_call_and_the_hash_is_not_kept(self):
        self.set_list("Anything odd")
        self.hub.on = False
        r = self.beat(ask=None)
        self.assertEqual(r["brain_calls"], 0)
        self.assertIn("PC is off", r["note"])
        with self.db() as c:
            self.assertEqual(heartbeat._get(c, "brain_hash", ""), "")

    def test_brain_notes_become_findings(self):
        self.brain.reply = '{"notes": ["Three things are due Thursday and none are started."]}'
        self.set_list("Anything odd")
        r = self.beat()
        self.assertEqual(r["found"], ["Three things are due Thursday and none are started."])
        self.assertTrue(r["alert"])

    def test_office_projects_are_left_out_of_the_brain_picture(self):
        self.set_list("Anything odd")
        self.deadline("Kind Koalas", "Clinic follow-up", 2)
        self.deadline("Biology", "Unit 6 quiz", 2)
        with self.db() as c:
            c.execute("INSERT INTO mystuff (project, place) VALUES ('Kind Koalas', 'office')")
        self.beat()
        self.assertIn("Unit 6 quiz", self.brain.prompts[0])
        self.assertNotIn("Clinic follow-up", self.brain.prompts[0])

    def test_list_is_editable_and_trimmed(self):
        with self.db() as c:
            got = heartbeat.save_list(c, "- Deadlines\n\n* My grades\n" + "x\n" * 40)
            self.assertEqual(got.splitlines()[:2], ["Deadlines", "My grades"])
            self.assertEqual(len(heartbeat.lines(c)), heartbeat.MAX_LINES)

    def test_due_only_every_half_hour(self):
        with self.db() as c:
            heartbeat._put(c, "last", self.now - 600)
            self.assertFalse(heartbeat.due(c, {}, self.now))
            heartbeat._put(c, "last", self.now - 3600)
            self.assertTrue(heartbeat.due(c, {}, self.now))         # nobody has used the hub in the test database


if __name__ == "__main__":
    unittest.main()
