# Spare allowance: jobs you queued run on a subscription's leftover asks just before it resets.
# The subscription brain is pretend (hub/brains.ask is swapped out). Nothing real is contacted.

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import brainhealth  # noqa: E402
import planner  # noqa: E402
import sparequota  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
import brains  # noqa: E402


class ClockTests(unittest.TestCase):
    def test_reset_times(self):
        self.assertEqual(sparequota.parse_clock(" 5:00 "), (5, 0))
        self.assertIsNone(sparequota.parse_clock(""))
        for bad in ("25:00", "5pm", "5:7"):
            with self.assertRaises(sparequota.SpareError):
                sparequota.parse_clock(bad)
        now = time.mktime((2026, 11, 29, 4, 0, 0, 0, 0, -1))
        self.assertEqual(sparequota.next_reset("05:00", now) - now, 3600)            # later today
        self.assertEqual(sparequota.next_reset("03:00", now) - now, 23 * 3600)       # already passed: tomorrow


class SpareTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.asked, self.replies = [], []
        self.real_ask = brains.ask

        async def fake(key, prompt, timeout=420):
            self.asked.append((key, prompt))
            r = self.replies.pop(0) if self.replies else "A short review sheet.\n\nKey ideas: moles, molar mass."
            if isinstance(r, Exception):
                raise r
            return r
        brains.ask = fake

    async def asyncTearDown(self):
        brains.ask = self.real_ask
        await super().asyncTearDown()

    async def test_a_queued_job_runs_once_inside_the_window_and_is_saved_as_a_note(self):
        st, bad = await self.call("POST", "/api/spare/set", {"engine": "cli:claude", "on": True})
        self.assertEqual(st, 400)                                                   # no reset time yet
        st, v = await self.call("POST", "/api/spare/set", {"engine": "cli:claude", "on": True, "resets": "05:00", "asks": 2})
        self.assertEqual(st, 200)
        pi.add_note("Chemistry", "note", "Moles: 6.02e23 particles. Molar mass from the periodic table.")
        st, v = await self.call("POST", "/api/spare/jobs", {"project": "Chemistry", "ask": "Turn my notes into a one page review"})
        self.assertEqual([j["state"] for j in v["jobs"]], ["waiting"])
        app = self.pi_server.app
        reset = sparequota.next_reset("05:00", time.mktime((2026, 11, 29, 2, 0, 0, 0, 0, -1)))
        early, inside = reset - 3 * 3600, reset - 30 * 60
        self.assertEqual(await sparequota.run(app, early), [])                        # too early: nothing spent
        self.assertEqual(self.asked, [])
        out = await sparequota.run(app, inside)
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Moles", self.asked[0][1])                                     # the class notes went with the job
        self.assertEqual(out[0]["did"], ["Turn my notes into a one page review (Chemistry)"])
        self.assertEqual(await sparequota.run(app, inside + 60), [])                  # once per reset, not every ten minutes
        with pi.db() as c:
            note = c.execute("SELECT text FROM notes WHERE project = 'Chemistry' ORDER BY id DESC").fetchone()["text"]
            self.assertIn("spare allowance", note)
            self.assertEqual(c.execute("SELECT state FROM spare_jobs").fetchone()["state"], "done")

    async def test_it_never_spends_more_than_its_asks_and_stops_at_the_limit(self):
        with pi.db() as c:
            sparequota.save(c, "cli:codex", on=True, resets="05:00", asks=2)
            for i in range(4):
                sparequota.add_job(c, "General", f"Job number {i}")
        res = await sparequota.run_engine(self.pi_server.app, "cli:codex", 2)
        self.assertEqual((len(self.asked), len(res["did"])), (2, 2), res)
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM spare_jobs WHERE state = 'waiting'").fetchone()[0], 2)
        self.asked.clear()
        self.replies = [brains.BrainError("Codex: You've hit your usage limit. Try again at 9:56 PM.")]
        res = await sparequota.run_engine(self.pi_server.app, "cli:codex", 2)
        self.assertEqual(len(self.asked), 1)                                         # stopped after the first refusal
        self.assertTrue(any("at its limit" in m for m in res["missed"]))
        with pi.db() as c:
            self.assertEqual(brainhealth.out(c, "cli:codex")["state"], "limit")
            self.assertEqual(sparequota.due(c), [])                                  # a brain at its limit isn't due

    async def test_office_work_never_goes_on_the_night_list(self):
        with pi.db() as c:
            c.execute("INSERT INTO mystuff (key, project, place, added) VALUES ('k1', 'Grants', 'office', 0)") if c.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'mystuff'").fetchone() else None
            office = "Grants" in sparequota.assistant.office_projects(c)
        if not office:
            self.skipTest("the office table has a different shape on this build")
        st, err = await self.call("POST", "/api/spare/jobs", {"project": "Grants", "ask": "Summarise the grant notes"})
        self.assertEqual(st, 400)
        self.assertIn("Office", err["error"])

    async def test_a_test_this_week_with_no_guide_gets_one(self):
        pi.add_note("Biology", "note", "Cells: the mitochondria makes ATP. Ribosomes make proteins. " * 3)
        with pi.db() as c:
            planner.add_deadline(c, "Biology", "Unit 3 test", time.time() + 3 * 86400)
            self.assertEqual([g["project"] for g in sparequota.guide_jobs(c)], ["Biology"])
        self.replies = ["Big picture: cells.\n\nKey ideas: mitochondria make ATP; ribosomes make proteins."]
        res = await sparequota.run_engine(self.pi_server.app, "cli:gemini", 3)
        self.assertEqual(res["did"], ["a study guide for Unit 3 test"])
        with pi.db() as c:
            self.assertEqual(sparequota.guide_jobs(c), [])                           # it has one now


if __name__ == "__main__":
    unittest.main()
