# Spare allowance: jobs you queued run on a subscription's leftover asks just before it resets.
# The subscription brain is pretend (hub/brains.ask is swapped out). Nothing real is contacted.

import datetime
import json
import sys
import tempfile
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
import claude_limits  # noqa: E402
import codex_limits  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import claude_statusline  # noqa: E402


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
        sparequota._limits.update(at=float("inf"), data=None)        # no allowance snapshot: the hand-entered times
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


class RealAllowanceTests(Base):
    """Claude's reset time and holds from the status line snapshot the hub serves (GET /api/claude-limits)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.tmp2 = tempfile.TemporaryDirectory()
        self.old_file, self.old_codex = claude_limits.FILE, codex_limits.SESSIONS
        self.codex_dir = Path(self.tmp2.name) / "codex"
        codex_limits.SESSIONS = self.codex_dir
        claude_limits.FILE = Path(self.tmp2.name) / "claude_limits.json"
        sparequota._limits.update(at=0.0, data=None)
        with pi.db() as c:
            sparequota.save(c, "cli:claude", on=True, resets="05:00", asks=2)

    async def asyncTearDown(self):
        claude_limits.FILE, codex_limits.SESSIONS = self.old_file, self.old_codex
        sparequota._limits.update(at=0.0, data=None)
        self.tmp2.cleanup()
        await super().asyncTearDown()

    def snapshot(self, five=None, week=None, now=None):
        now = now or time.time()
        w = {}
        if five:
            w["five_hour"] = {"used_percentage": five[0], "resets_at": int(now + five[1])}
        if week:
            w["seven_day"] = {"used_percentage": week[0], "resets_at": int(now + week[1])}
        claude_statusline.save(w, claude_limits.FILE, now=now)

    def claude(self, now=None):
        with pi.db() as c:
            return next(s for s in sparequota.settings(c, now) if s["engine"] == "cli:claude")

    async def test_no_snapshot_keeps_the_hand_entered_time(self):
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        s = self.claude()
        self.assertEqual(s["source"], "hand")
        self.assertEqual(s["next_reset"], sparequota.next_reset("05:00"))
        self.assertEqual((s["hold"], s["plan"]), ("", None))

    async def test_the_real_reset_time_replaces_it(self):
        self.snapshot(five=(30, 3600), week=(20, 3 * 86400))
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        s = self.claude()
        self.assertEqual(s["source"], "plan")
        self.assertAlmostEqual(s["next_reset"], time.time() + 3600, delta=5)
        self.assertEqual(s["plan"]["five_hour"]["used"], 30.0)
        self.assertEqual(s["hold"], "")
        with pi.db() as c:                                       # inside the last 90 minutes of the real window: due
            self.assertEqual([x["engine"] for x in sparequota.due(c)], ["cli:claude"])
        other = next(x for x in self.settings_all() if x["engine"] == "cli:codex")
        self.assertEqual(other["source"], "hand")                # only Claude's allowance is known

    def settings_all(self):
        with pi.db() as c:
            return sparequota.settings(c)

    async def test_holds_when_nothing_is_spare_or_the_week_is_nearly_gone(self):
        self.snapshot(five=(85, 3600))
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        self.assertIn("Nothing spare", self.claude()["hold"])
        with pi.db() as c:
            self.assertEqual(sparequota.due(c), [])
        self.snapshot(five=(10, 3600), week=(95, 86400))
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        self.assertIn("rest of the week", self.claude()["hold"])
        self.snapshot(week=(95, 86400))                          # only the week known: hand time, still held
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        s = self.claude()
        self.assertEqual(s["source"], "hand"); self.assertIn("week", s["hold"])

    async def test_once_a_night_even_with_five_hour_resets(self):
        self.snapshot(five=(10, 3600))
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        reset = self.claude()["next_reset"]
        with pi.db() as c:
            c.execute("UPDATE spare_set SET ran_for = ? WHERE engine = 'cli:claude'", (reset - 5 * 3600,))
        self.assertIn("tonight", self.claude()["hold"])

    async def test_a_window_that_has_reset_falls_back(self):
        self.snapshot(five=(10, 600))
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        self.assertEqual(self.claude(time.time() + 700)["source"], "hand")

    async def test_codex_from_its_session_logs(self):
        now = time.time()
        day = datetime.date.fromtimestamp(now)
        folder = self.codex_dir / f"{day:%Y}" / f"{day:%m}" / f"{day:%d}"
        folder.mkdir(parents=True)

        def write(primary, secondary=None):
            line = {"timestamp": datetime.datetime.fromtimestamp(now - 60, datetime.timezone.utc).isoformat(), "type": "event_msg",
                    "payload": {"type": "token_count", "rate_limits": {"limit_id": "codex", "primary": primary, "secondary": secondary}}}
            (folder / "rollout-x.jsonl").write_text(json.dumps(line) + "\n")
            codex_limits._cache.update(at=0.0, key=None, data=None)

        with pi.db() as c:
            sparequota.save(c, "cli:codex", on=True, resets="05:00", asks=2)
        write({"used_percent": 20, "window_minutes": 300, "resets_at": now + 3600},
              {"used_percent": 30, "window_minutes": 10080, "resets_at": now + 86400})
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        with pi.db() as c:
            cx = next(s for s in sparequota.settings(c) if s["engine"] == "cli:codex")
        self.assertEqual((cx["source"], cx["hold"], cx["plan"]["seven_day"]["used"]), ("plan", "", 30.0))
        self.assertEqual(self.claude()["source"], "hand")                 # Claude has no snapshot here
        write({"used_percent": 100, "window_minutes": 43200, "resets_at": now + 20 * 86400})   # a used-up 30-day window
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        with pi.db() as c:
            cx = next(s for s in sparequota.settings(c) if s["engine"] == "cli:codex")
            self.assertEqual(cx["source"], "hand")
            self.assertIn("plan limit", cx["hold"]); self.assertIn("30-day", cx["hold"])
            self.assertNotIn("cli:codex", [s["engine"] for s in sparequota.due(c, cx["starts"] + 60)])

    async def test_view_shows_it_and_the_pc_being_off_keeps_the_last_answer(self):
        self.snapshot(five=(42, 3600))
        st, v = await self.call("GET", "/api/spare")
        self.assertEqual(st, 200)
        b = next(x for x in v["brains"] if x["engine"] == "cli:claude")
        self.assertEqual((b["source"], b["plan"]["five_hour"]["used"]), ("plan", 42.0))
        await self.hub_server.close()
        await sparequota.refresh_limits(self.pi_server.app, force=True)
        self.assertEqual(self.claude()["source"], "plan")


if __name__ == "__main__":
    unittest.main()
