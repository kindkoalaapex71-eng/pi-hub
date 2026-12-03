# The real Claude plan allowance (#4), the "runs out at" forecast (#5) and night jobs holding while the PC is busy (#9).
# The status line script gets made-up status line JSON; the snapshot lives in a temp folder; CPU readings, sleeps and
# the clock in nightjobs are swapped for fakes. Nothing real is read from ~/.claude, nothing is contacted, nothing waits.

import asyncio
import contextlib
import datetime
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import ccusage_pc  # noqa: E402
import claude_limits  # noqa: E402
import claude_statusline  # noqa: E402
import codex_limits  # noqa: E402
import hub  # noqa: E402
import nightjobs  # noqa: E402

NOW = 1_800_000_000
STATUS = {
    "session_id": "secret-session", "transcript_path": "C:/Users/x/.claude/projects/p/t.jsonl", "cwd": "C:/work",
    "model": {"id": "claude-opus-5-5", "display_name": "Opus"},
    "context_window": {"used_percentage": 34.4, "current_usage": {"input_tokens": 1234}},
    "cost": {"total_cost_usd": 1.5},
    "rate_limits": {"five_hour": {"used_percentage": 23.5, "resets_at": NOW + 3600, "extra": "x"},
                    "seven_day": {"used_percentage": 41.2, "resets_at": NOW + 86400}},
}


class StatusLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "hub" / "claude_limits.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_keeps_only_the_rate_limit_numbers(self):
        w = claude_statusline.limits_of(STATUS)
        self.assertEqual(w, {"five_hour": {"used_percentage": 23.5, "resets_at": NOW + 3600},
                             "seven_day": {"used_percentage": 41.2, "resets_at": NOW + 86400}})
        self.assertTrue(claude_statusline.save(w, self.file, now=NOW))
        text = self.file.read_text()
        for leak in ("secret-session", "transcript", "1234", "Opus", "C:/work", "extra"):
            self.assertNotIn(leak, text)
        self.assertEqual(json.loads(text)["written"], NOW)
        self.assertEqual(list(self.file.parent.glob(".claude_limits.*")), [])           # no temp file left behind

    def test_prints_one_line(self):
        out = io.StringIO()
        old = os.environ.get("PIHUB_CLAUDE_LIMITS")
        os.environ["PIHUB_CLAUDE_LIMITS"] = str(self.file)
        try:
            claude_statusline.main(io.StringIO(json.dumps(STATUS)), out)
        finally:
            os.environ.pop("PIHUB_CLAUDE_LIMITS") if old is None else os.environ.__setitem__("PIHUB_CLAUDE_LIMITS", old)
        line = out.getvalue()
        self.assertEqual(line.count("\n"), 1)
        for bit in ("Opus", "ctx 34%", "5h 24%", "7d 41%", "resets "):
            self.assertIn(bit, line)
        self.assertTrue(self.file.exists())

    def test_no_rate_limits_leaves_the_snapshot_alone(self):
        claude_statusline.save(claude_statusline.limits_of(STATUS), self.file, now=NOW)
        before = self.file.read_text()
        no_limits = {k: v for k, v in STATUS.items() if k != "rate_limits"}       # an API key login, or before the first reply
        self.assertFalse(claude_statusline.save(claude_statusline.limits_of(no_limits), self.file, now=NOW + 999))
        self.assertEqual(self.file.read_text(), before)

    def test_unchanged_numbers_are_not_rewritten_every_redraw(self):
        w = claude_statusline.limits_of(STATUS)
        self.assertTrue(claude_statusline.save(w, self.file, now=NOW))
        self.assertFalse(claude_statusline.save(w, self.file, now=NOW + 10))
        self.assertTrue(claude_statusline.save(w, self.file, now=NOW + 120))
        w["five_hour"]["used_percentage"] = 30
        self.assertTrue(claude_statusline.save(w, self.file, now=NOW + 121))

    def test_bad_input_still_prints_and_the_real_script_runs(self):
        out = io.StringIO()
        claude_statusline.main(io.StringIO("not json"), out)
        self.assertEqual(out.getvalue().strip(), "Claude")
        env = dict(os.environ, PIHUB_CLAUDE_LIMITS=str(self.file))
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "claude_statusline.py")], input=json.dumps(STATUS),
                           capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("5h 24%", r.stdout)
        self.assertEqual(set(json.loads(self.file.read_text())), {"written", "five_hour", "seven_day"})


class Snapshot(unittest.TestCase):
    def test_only_current_windows_count(self):
        snap = {"written": NOW, "five_hour": {"used_percentage": 50, "resets_at": NOW + 3600},
                "seven_day": {"used_percentage": 10, "resets_at": NOW + 3 * 86400}}
        self.assertEqual(set(claude_limits.current(snap, NOW + 60)), {"five_hour", "seven_day"})
        self.assertEqual(set(claude_limits.current(snap, NOW + 3601)), {"seven_day"})        # the 5 hours reset since
        self.assertEqual(claude_limits.current(snap, NOW + 8 * 86400), {})                    # a week old: nothing
        self.assertEqual(claude_limits.current({"written": NOW, "five_hour": {"used_percentage": "x", "resets_at": NOW + 60}}, NOW), {})
        self.assertEqual(claude_limits.current(None, NOW), {})

    def test_status_without_a_snapshot_says_how_to_set_it_up(self):
        with tempfile.TemporaryDirectory() as t:
            st = claude_limits.status(Path(t) / "none.json")
            self.assertFalse(st["ok"]); self.assertIn("status line", st["error"])
            p = Path(t) / "bad.json"; p.write_text("{half")
            self.assertFalse(claude_limits.status(p)["ok"])


BLOCKS = {"blocks": [
    {"id": "a", "startTime": "2026-11-29T16:00:00.000Z", "endTime": "2026-11-29T21:00:00.000Z", "isActive": False, "isGap": False, "costUSD": 80.0, "totalTokens": 9},
    {"id": "g", "startTime": "2026-11-30T13:30:00.000Z", "isActive": False, "isGap": True, "costUSD": 0, "totalTokens": 0},
    {"id": "b", "startTime": "2026-11-30T22:00:00.000Z", "endTime": "2026-12-01T03:00:00.000Z", "isActive": True, "isGap": False,
     "costUSD": 20.0, "totalTokens": 1000, "burnRate": {"costPerHour": 10.0, "tokensPerMinute": 500.0}},
]}


class Forecast(unittest.TestCase):
    def setUp(self):
        self.b = ccusage_pc.blocks_of(BLOCKS)
        self.now = self.b["active"]["start"] + 3600

    def test_reads_ccusage_blocks(self):
        self.assertEqual(self.b["peak_cost"], 80.0)                       # the gap isn't a block
        self.assertEqual(self.b["active"]["cost_per_hour"], 10.0)
        self.assertEqual(self.b["active"]["end"] - self.b["active"]["start"], 5 * 3600)

    def test_with_the_real_allowance(self):
        five = {"used": 40.0, "resets_at": self.now + 2 * 3600}
        f = ccusage_pc.forecast(self.b, {"five_hour": five}, self.now)
        # $20 spent = 40%, so 2% a dollar; $10 an hour = 20% an hour; 60% left = 3 hours, after the reset in 2
        self.assertEqual((f["basis"], f["pct_per_hour"]), ("plan", 20.0))
        self.assertEqual(f["runs_out"], self.now + 3 * 3600)
        self.assertTrue(f["lasts"])
        five["used"] = 80.0                                               # 4% a dollar: 40% an hour, 20% left = 30 min
        f = ccusage_pc.forecast(self.b, {"five_hour": five}, self.now)
        self.assertEqual(f["runs_out"], self.now + 1800); self.assertFalse(f["lasts"])
        five["used"] = 100.0
        f = ccusage_pc.forecast(self.b, {"five_hour": five}, self.now)
        self.assertEqual(f["runs_out"], self.now); self.assertFalse(f["lasts"])

    def test_without_a_snapshot_it_guesses_from_the_busiest_block(self):
        f = ccusage_pc.forecast(self.b, {}, self.now)
        # $20 of a $80 peak = 25%; $10/h = 12.5%/h; 75% left = 6 h, after the block ends
        self.assertEqual((f["basis"], f["used"], f["pct_per_hour"]), ("busiest block", 25.0, 12.5))
        self.assertTrue(f["lasts"])

    def test_nothing_to_go_on(self):
        self.assertEqual(ccusage_pc.forecast(None, {}, self.now), {"active": False})
        self.assertEqual(ccusage_pc.forecast(self.b, {}, self.b["active"]["end"] + 1), {"active": False})
        f = ccusage_pc.forecast({"active": self.b["active"], "peak_cost": 0}, {}, self.now)
        self.assertTrue(f["active"]); self.assertIsNone(f["runs_out"]); self.assertEqual(f["cost_per_hour"], 10.0)


class HubRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = claude_limits.FILE
        claude_limits.FILE = Path(self.tmp.name) / "claude_limits.json"
        self.server = TestServer(hub.make_app()); await self.server.start_server()
        self.http = ClientSession()

    async def asyncTearDown(self):
        claude_limits.FILE = self.old
        await self.http.close(); await self.server.close(); self.tmp.cleanup()

    async def get(self, path, auth=True):
        async with self.http.get(str(self.server.make_url(path)), headers={"Authorization": "Bearer test-token"} if auth else {}) as r:
            return r.status, await r.json()

    async def test_claude_limits_route(self):
        st, _ = await self.get("/api/claude-limits", auth=False)
        self.assertEqual(st, 401)
        st, d = await self.get("/api/claude-limits")
        self.assertEqual(st, 200); self.assertFalse(d["ok"])
        now = time.time()
        claude_statusline.save({"five_hour": {"used_percentage": 12.0, "resets_at": int(now + 600)}}, claude_limits.FILE, now=now)
        st, d = await self.get("/api/claude-limits")
        self.assertTrue(d["ok"]); self.assertEqual(d["windows"]["five_hour"]["used"], 12.0)


class NightHolds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        self.saved = (nightjobs.JOBS_FILE, nightjobs.DATA, nightjobs._cpu, nightjobs._sleep, nightjobs._clock, claude_limits.FILE)
        nightjobs.JOBS_FILE, nightjobs.DATA = t / "nightjobs.json", t / "night_runs"
        claude_limits.FILE = t / "claude_limits.json"
        self.clock = [float(NOW)]
        self.slept = []
        nightjobs._clock = lambda: self.clock[0]

        def sleep(s):
            self.slept.append(s); self.clock[0] += s
        nightjobs._sleep = sleep
        self.cpu = []
        nightjobs._cpu = lambda: self.cpu.pop(0) if self.cpu else 5.0
        self.marker = t / "ran.txt"
        job = lambda i: {"id": i, "name": i, "command": [sys.executable, "-c", f"open(r'{self.marker}', 'a').write('{i} ')"], "cwd": str(t), "timeout": 60}
        nightjobs.JOBS_FILE.write_text(json.dumps([job("one"), job("two")]))

    def tearDown(self):
        nightjobs.JOBS_FILE, nightjobs.DATA, nightjobs._cpu, nightjobs._sleep, nightjobs._clock, claude_limits.FILE = self.saved
        self.tmp.cleanup()

    def ran(self):
        return self.marker.read_text().split() if self.marker.exists() else []

    def allowance(self, used, resets_in):
        claude_statusline.save({"five_hour": {"used_percentage": used, "resets_at": int(self.clock[0] + resets_in)}},
                               claude_limits.FILE, now=self.clock[0])

    def test_a_quiet_pc_runs_straight_away(self):
        run = nightjobs.run_all()
        self.assertEqual([j["status"] for j in run["jobs"]], ["passed", "passed"])
        self.assertEqual(self.slept, []); self.assertEqual(self.ran(), ["one", "two"])

    def test_waits_while_busy_then_runs(self):
        self.cpu = [95.0, 91.0, 40.0]
        said = []
        run = nightjobs.run_all(say=said.append)
        self.assertEqual([j["status"] for j in run["jobs"]], ["passed", "passed"])
        self.assertEqual(self.slept, [nightjobs.CHECK_EVERY] * 2)
        self.assertEqual(run["jobs"][0]["waited"], 2 * nightjobs.CHECK_EVERY)
        self.assertTrue(any("busy" in s for s in said))
        self.assertEqual(sum("busy" in s for s in said), 1)                 # said once, not every minute

    def test_gives_up_after_the_max_wait_and_holds_the_rest(self):
        self.cpu = [99.0] * 1000
        run = nightjobs.run_all()
        self.assertEqual([j["status"] for j in run["jobs"]], ["held", "held"])
        self.assertEqual(self.ran(), [])                                      # nothing started
        self.assertLessEqual(sum(self.slept), nightjobs.CPU_MAX_WAIT + nightjobs.CHECK_EVERY)
        self.assertIn("held", run["jobs"][0]["output"]); self.assertIn("Nothing was stopped", run["jobs"][0]["output"])
        self.assertFalse(run["ok"])
        self.assertEqual(nightjobs.runs(1)[0]["jobs"][1]["status"], "held")   # logged
        self.assertFalse(nightjobs.running())                                 # the lock is gone

    def test_unreadable_cpu_doesnt_block(self):
        nightjobs._cpu = lambda: None
        self.assertEqual([j["status"] for j in nightjobs.run_all()["jobs"]], ["passed", "passed"])

    def test_waits_for_a_close_allowance_reset(self):
        self.allowance(90, 600)
        run = nightjobs.run_all()
        self.assertEqual([j["status"] for j in run["jobs"]], ["passed", "passed"])
        self.assertGreaterEqual(sum(self.slept), 600)
        self.assertLess(sum(self.slept), 700)

    def test_holds_when_the_allowance_is_high_and_the_reset_is_far(self):
        self.allowance(90, 4 * 3600)
        run = nightjobs.run_all()
        self.assertEqual([j["status"] for j in run["jobs"]], ["held", "held"])
        self.assertIn("5-hour allowance is at 90%", run["jobs"][0]["output"])
        self.assertEqual(self.slept, [])

    def test_below_the_threshold_or_opted_out_it_runs(self):
        self.allowance(60, 4 * 3600)
        self.assertTrue(nightjobs.run_all()["ok"])
        self.allowance(99, 4 * 3600)
        jobs = json.loads(nightjobs.JOBS_FILE.read_text())
        for j in jobs:
            j["hold_for_allowance"] = False
        nightjobs.JOBS_FILE.write_text(json.dumps(jobs))
        self.assertTrue(nightjobs.run_all()["ok"])

    def test_cpu_reading_is_a_percent(self):
        v = nightjobs.cpu_percent(0.2)
        self.assertTrue(v is None or 0 <= v <= 100, v)


SECRET = "PLANTED-SECRET-zebra-4417"


def codex_line(kind, at, **payload):
    return json.dumps({"timestamp": datetime.datetime.fromtimestamp(at, datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
                       "type": kind, "payload": payload})


def token_count(at, primary=None, secondary=None, limit_id="codex"):
    return codex_line("event_msg", at, type="token_count",
                      info={"total_token_usage": {"input_tokens": 1}, "note": SECRET},
                      rate_limits={"limit_id": limit_id, "limit_name": SECRET, "plan_type": SECRET, "credits": {"balance": SECRET},
                                   "primary": primary, "secondary": secondary})


class Codex(unittest.TestCase):
    """Codex's allowance from its session logs. Every other kind of line carries a planted secret word, and so do the
    non-number fields of the rate-limit lines; none of it may come out anywhere."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "sessions"
        self.now = time.time()
        self.old = codex_limits.SESSIONS
        codex_limits.SESSIONS = self.root
        codex_limits._cache.update(at=0.0, key=None, data=None)

    def tearDown(self):
        codex_limits.SESSIONS = self.old
        codex_limits._cache.update(at=0.0, key=None, data=None)
        self.tmp.cleanup()

    def rollout(self, name, lines, age=0, days_ago=0):
        day = datetime.date.fromtimestamp(self.now) - datetime.timedelta(days=days_ago)
        folder = self.root / f"{day:%Y}" / f"{day:%m}" / f"{day:%d}"
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / f"rollout-{name}-{SECRET}.jsonl"
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.utime(f, (self.now - age, self.now - age))
        return f

    def chatter(self, at):
        return [codex_line("session_meta", at, id=SECRET, cwd=f"C:/{SECRET}", instructions=SECRET),
                codex_line("response_item", at, type="message", role="user", content=[{"type": "input_text", "text": f"{SECRET} rate_limits token_count"}]),
                codex_line("response_item", at, type="function_call", name="shell", arguments=json.dumps({"cmd": SECRET})),
                codex_line("response_item", at, type="function_call_output", output=SECRET),
                codex_line("event_msg", at, type="agent_message", message=SECRET)]

    def test_reads_only_the_numbers_and_nothing_secret_comes_out(self):
        t = self.now - 600
        self.rollout("a", self.chatter(t - 60) + [
            token_count(t - 30, {"used_percent": 10, "window_minutes": 300, "resets_at": self.now + 3000}),
            token_count(t, {"used_percent": 42.5, "window_minutes": 300, "resets_at": self.now + 3600},
                        {"used_percent": 61, "window_minutes": 10080, "resets_at": self.now + 3 * 86400}),
            token_count(t + 1, {"used_percent": 99, "window_minutes": 300, "resets_at": self.now + 99}, limit_id="premium"),
        ] + self.chatter(t + 2), age=600)
        self.rollout("b", self.chatter(self.now - 5), age=5)          # the newest session has no rate limits at all
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            st = codex_limits.status()
        self.assertTrue(st["ok"], st)
        self.assertEqual(st["windows"]["five_hour"], {"used": 42.5, "resets_at": int(self.now + 3600), "minutes": 300, "stale": False})
        self.assertEqual(st["windows"]["seven_day"]["used"], 61.0)
        self.assertEqual(set(st), {"ok", "at", "age", "windows"})
        for place in (json.dumps(st), repr(codex_limits._cache), out.getvalue(), err.getvalue()):
            self.assertNotIn(SECRET, place)
            self.assertNotIn("zebra", place)
        self.assertEqual(codex_limits.current(st, self.now), {"five_hour": {"used": 42.5, "resets_at": int(self.now + 3600)},
                                                              "seven_day": {"used": 61.0, "resets_at": int(self.now + 3 * 86400)}})

    def test_lines_without_the_marker_words_are_never_parsed(self):
        calls = []
        real = codex_limits.json.loads
        codex_limits.json.loads = lambda s, *a, **k: calls.append(s) or real(s, *a, **k)
        try:
            for line in self.chatter(self.now)[:1] + [codex_line("response_item", self.now, type="message", content=SECRET)]:
                self.assertIsNone(codex_limits.event_of(line))
        finally:
            codex_limits.json.loads = real
        self.assertEqual(calls, [])

    def test_only_the_tail_of_a_file_is_read(self):
        early = token_count(self.now - 100, {"used_percent": 77, "window_minutes": 300, "resets_at": self.now + 3600})
        filler = [codex_line("response_item", self.now, type="message", content="x" * 1000)] * (codex_limits.TAIL_BYTES // 1000 + 50)
        self.rollout("big", [early] + filler, age=1)
        st = codex_limits.status()
        self.assertFalse(st["ok"])                                     # the event before the last 1 MB is never seen

    def test_old_readings_are_marked_stale_and_not_used(self):
        at = self.now - 6 * 3600                                       # older than a 5-hour window
        self.rollout("old", [token_count(at, {"used_percent": 50, "window_minutes": 300, "resets_at": self.now + 600},
                                         {"used_percent": 100, "window_minutes": 43200, "resets_at": self.now + 20 * 86400})], age=6 * 3600)
        st = codex_limits.status()
        self.assertTrue(st["windows"]["five_hour"]["stale"])
        self.assertFalse(st["windows"]["window_43200"]["stale"])       # a 30-day window, still current
        self.assertEqual(set(codex_limits.current(st, self.now)), {"window_43200"})
        self.rollout("reset", [token_count(self.now - 60, {"used_percent": 50, "window_minutes": 300, "resets_at": self.now - 1})], age=0)
        codex_limits._cache.update(at=0.0, key=None, data=None)
        self.assertTrue(codex_limits.status()["windows"]["five_hour"]["stale"])   # its reset has passed

    def test_no_codex_or_no_sessions_says_so(self):
        st = codex_limits.status()
        self.assertFalse(st["ok"]); self.assertIn("no session logs", st["error"])
        self.rollout("x", self.chatter(self.now), days_ago=30)          # too old to look at
        st = codex_limits.status()
        self.assertFalse(st["ok"]); self.assertIn("last week", st["error"])
        self.assertNotIn(SECRET, json.dumps(st))

    def test_the_hub_route_carries_both_and_no_secret(self):
        self.rollout("a", self.chatter(self.now) + [token_count(self.now - 10, {"used_percent": 12, "window_minutes": 300, "resets_at": self.now + 3600})])

        async def go():
            old = claude_limits.FILE
            claude_limits.FILE = Path(self.tmp.name) / "claude_limits.json"
            server = TestServer(hub.make_app())
            await server.start_server()
            try:
                async with ClientSession() as http:
                    async with http.get(str(server.make_url("/api/ai-limits")), headers={"Authorization": "Bearer test-token"}) as r:
                        return r.status, await r.text()
            finally:
                claude_limits.FILE = old
                await server.close()
        st, text = asyncio.run(go())
        self.assertEqual(st, 200)
        self.assertNotIn(SECRET, text)
        d = json.loads(text)
        self.assertFalse(d["claude"]["ok"]); self.assertEqual(d["codex"]["windows"]["five_hour"]["used"], 12.0)


if __name__ == "__main__":
    unittest.main()
