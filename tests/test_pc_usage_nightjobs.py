# Claude usage (hub/ccusage_pc.py) and night jobs (hub/nightjobs.py) on the PC, and the Pi reading both through the hub.
# ccusage is replaced by a stand-in program that prints the real JSON shape (taken from ccusage 20.1.2), so nothing
# is downloaded. Night jobs run small Python one-liners. No real jobs, no network.

import asyncio
import datetime
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["HUB_TOKEN"] = "test-token"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import ccusage_pc  # noqa: E402
import hub  # noqa: E402
import nightjobs  # noqa: E402

PY = sys.executable
TODAY = datetime.date.today()
D = lambda n: (TODAY - datetime.timedelta(days=n)).isoformat()  # noqa: E731

DAILY = {"daily": [
    {"date": D(20), "inputTokens": 5, "outputTokens": 5, "cacheCreationTokens": 0, "cacheReadTokens": 0, "totalTokens": 10, "totalCost": 9.0, "modelsUsed": ["claude-old"], "modelBreakdowns": []},
    {"date": D(1), "inputTokens": 100, "outputTokens": 50, "cacheCreationTokens": 10, "cacheReadTokens": 1000, "totalTokens": 1160, "totalCost": 1.25,
     "modelsUsed": ["claude-opus-5-5"], "modelBreakdowns": [{"modelName": "claude-opus-5-5", "cost": 1.25}]},
    {"date": D(0), "inputTokens": 200, "outputTokens": 70, "cacheCreationTokens": 20, "cacheReadTokens": 3000, "totalTokens": 3290, "totalCost": 2.5,
     "modelsUsed": ["claude-opus-5-5", "claude-sonnet-5"], "modelBreakdowns": [{"modelName": "claude-opus-5-5", "cost": 2.0}, {"modelName": "claude-sonnet-5", "cost": 0.5}]},
], "totals": {"totalCost": 12.75}}
WEEKLY = {"weekly": [
    {"week": D(9), "inputTokens": 1, "outputTokens": 1, "cacheCreationTokens": 0, "cacheReadTokens": 0, "totalTokens": 2, "totalCost": 0.5, "modelsUsed": []},
    {"week": D(2), "inputTokens": 300, "outputTokens": 120, "cacheCreationTokens": 30, "cacheReadTokens": 4000, "totalTokens": 4450, "totalCost": 3.75, "modelsUsed": ["claude-opus-5-5"]},
], "totals": {}}

FAKE = r"""
import json, sys, pathlib
log = pathlib.Path(sys.argv[1])
with log.open("a") as f: f.write(" ".join(sys.argv[4:]) + "\n")
print("npm notice run ccusage")
print(json.dumps({"blocks": []}) if "blocks" in sys.argv else json.dumps(json.loads(sys.argv[2 if "daily" in sys.argv else 3])))
"""


class Usage(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        self.calls = t / "calls.txt"
        self.script = t / "fake_ccusage.py"; self.script.write_text(FAKE)
        ccusage_pc.BASE = [PY, str(self.script), str(self.calls), json.dumps(DAILY), json.dumps(WEEKLY)]
        ccusage_pc.cache.update(at=0.0, data=None)
        self.hub_server = TestServer(hub.make_app()); await self.hub_server.start_server()
        self.hub_base = str(self.hub_server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        ccusage_pc.BASE = None; ccusage_pc.cache.update(at=0.0, data=None)
        await self.http.close(); await self.hub_server.close(); self.tmp.cleanup()

    async def h(self, path, auth=True):
        async with self.http.get(self.hub_base + path, headers={"Authorization": "Bearer test-token"} if auth else {}) as r:
            return r.status, await r.json()

    def ncalls(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    async def test_needs_the_hub_token(self):
        st, _ = await self.h("/api/claude-usage", auth=False)
        self.assertEqual(st, 401)

    async def test_fourteen_days_this_week_and_models(self):
        st, d = await self.h("/api/claude-usage")
        self.assertEqual(st, 200); self.assertTrue(d["ok"], d)
        self.assertEqual(len(d["days"]), 14)
        self.assertEqual([x["date"] for x in d["days"]][-2:], [D(1), D(0)])
        self.assertEqual(d["days"][-1]["cost"], 2.5); self.assertEqual(d["days"][-1]["tokens"], 3290)
        self.assertEqual(d["days"][0]["tokens"], 0)                                     # an unused day is still there, as 0
        self.assertEqual(d["totals"]["cost"], 3.75)                                     # the day 20 days back isn't counted
        self.assertEqual(d["week"]["start"], D(2)); self.assertEqual(d["week"]["cost"], 3.75)
        self.assertEqual(d["models"][0], {"model": "claude-opus-5-5", "cost": 3.25})
        calls = self.calls.read_text()
        self.assertIn("claude daily --json --offline --since", calls)
        self.assertIn("claude weekly --json --offline --last 2", calls)
        self.assertIn("claude blocks --json --offline --recent", calls)

    async def test_answer_is_cached_and_fresh_reads_again(self):
        await self.h("/api/claude-usage")
        self.assertEqual(self.ncalls(), 3)                                              # daily, weekly, blocks
        _, d = await self.h("/api/claude-usage")
        self.assertTrue(d["cached"]); self.assertEqual(self.ncalls(), 3)
        self.assertIn("forecast", d); self.assertIn("limits", d)                       # worked out fresh, even when cached
        _, d = await self.h("/api/claude-usage?fresh=1")
        self.assertFalse(d["cached"]); self.assertEqual(self.ncalls(), 6)

    async def test_many_askers_at_once_share_one_read(self):
        await asyncio.gather(*(self.h("/api/claude-usage") for _ in range(4)))
        self.assertEqual(self.ncalls(), 3)

    async def test_failures_are_plain_messages(self):
        ccusage_pc.BASE = [PY, "-c", "import sys; print('Error: no logs found'); sys.exit(1)"]
        st, d = await self.h("/api/claude-usage")
        self.assertEqual(st, 200); self.assertFalse(d["ok"]); self.assertIn("no logs found", d["error"])
        ccusage_pc.BASE = [PY, "-c", "print('not json at all')"]
        _, d = await self.h("/api/claude-usage")
        self.assertFalse(d["ok"]); self.assertIn("ccusage", d["error"])
        ccusage_pc.BASE = None
        with mock.patch.object(ccusage_pc.shutil, "which", return_value=None):
            _, d = await self.h("/api/claude-usage")
        self.assertFalse(d["ok"]); self.assertIn("Node.js", d["error"])
        ccusage_pc.BASE = [PY, "-c", "import time; time.sleep(5)"]
        with mock.patch.object(ccusage_pc, "TIMEOUT", 0.5):
            _, d = await self.h("/api/claude-usage")
        self.assertFalse(d["ok"]); self.assertIn("took too long", d["error"])

    def test_summary_reads_the_all_agents_shape_too(self):
        rows = [{"period": D(0), "agent": "all", "totalTokens": 7, "totalCost": 0.07}]
        s = ccusage_pc.summarise({"daily": rows}, {"weekly": [{"period": D(0), "totalTokens": 7, "totalCost": 0.07}]})
        self.assertEqual(s["days"][-1]["tokens"], 7); self.assertEqual(s["week"]["start"], D(0))
        self.assertIsNone(ccusage_pc.summarise({}, {})["week"])


class Night(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        self.old = nightjobs.JOBS_FILE, nightjobs.DATA, nightjobs._cpu, nightjobs.claude_limits.FILE
        nightjobs.JOBS_FILE, nightjobs.DATA = t / "nightjobs.json", t / "night_runs"
        nightjobs._cpu = lambda: 0.0                            # a quiet PC, whatever this machine is doing
        nightjobs.claude_limits.FILE = t / "claude_limits.json"  # no allowance snapshot
        self.t = t

    def tearDown(self):
        nightjobs.JOBS_FILE, nightjobs.DATA, nightjobs._cpu, nightjobs.claude_limits.FILE = self.old
        self.tmp.cleanup()

    def jobs(self, jobs):
        nightjobs.JOBS_FILE.write_text(json.dumps(jobs))

    def test_defaults_are_written_once_and_are_local_jobs(self):
        jobs = nightjobs.load_jobs()
        self.assertEqual([j["id"] for j in jobs], ["office_tests", "graphify_update"])
        self.assertTrue(nightjobs.JOBS_FILE.exists())
        self.assertEqual(jobs[0]["command"], ["python", "-m", "unittest", "-q"])
        self.assertTrue(jobs[0]["cwd"].replace("\\", "/").endswith("detceti/kindkoala/tests"))
        self.assertEqual(jobs[1]["command"], ["graphify", "update", "."])

    def test_runs_one_by_one_with_results_and_timeouts(self):
        self.jobs([{"id": "ok", "name": "OK", "command": [PY, "-c", "print('all good')"], "timeout": 30},
                   {"id": "bad", "command": [PY, "-c", "raise SystemExit(3)"], "timeout": 30},
                   {"id": "slow", "command": [PY, "-c", "import time; print('started', flush=True); time.sleep(30)"], "timeout": 1},
                   {"id": "off", "command": [PY, "-c", "print(1)"], "enabled": False}])
        run = nightjobs.run_all()
        got = {j["id"]: j for j in run["jobs"]}
        self.assertEqual(list(got), ["ok", "bad", "slow"])                             # switched-off jobs don't run
        self.assertEqual(got["ok"]["status"], "passed"); self.assertIn("all good", got["ok"]["output"])
        self.assertEqual((got["bad"]["status"], got["bad"]["exit_code"]), ("failed", 3))
        self.assertEqual(got["slow"]["status"], "timed_out"); self.assertLess(got["slow"]["seconds"], 20)
        self.assertIn("stopped after 1 seconds", got["slow"]["output"])
        self.assertFalse(run["ok"])
        self.assertEqual(nightjobs.runs(1)[0]["id"], run["id"])                        # logged to the data folder
        self.assertTrue((nightjobs.DATA / "runs.jsonl").exists())
        self.assertFalse(nightjobs.running())                                          # the lock is gone afterwards
        one = nightjobs.run_all(only="off")
        self.assertEqual([j["id"] for j in one["jobs"]], ["off"]); self.assertTrue(one["ok"])

    def test_outward_jobs_are_refused(self):
        self.jobs([{"id": "push", "command": ["git", "push"]},
                   {"id": "shell", "command": ["powershell.exe", "-c", "Send-MailMessage"]},
                   {"id": "word", "command": [PY, "-m", "twine", "upload"]},
                   {"id": "flag", "command": [PY, "tool.py", "--send"]},
                   {"id": "missing", "command": ["no-such-program-here"]},
                   {"id": "nofolder", "command": [PY, "-c", "1"], "cwd": str(self.t / "nope")}])
        run = nightjobs.run_all()
        self.assertTrue(all(j["status"] == "skipped" for j in run["jobs"]), run)
        why = {j["id"]: j["output"] for j in run["jobs"]}
        self.assertIn("isn't allowed", why["push"]); self.assertIn("isn't allowed", why["shell"])
        self.assertIn("'upload'", why["word"]); self.assertIn("'--send'", why["flag"])
        self.assertIn("can't find", why["missing"]); self.assertIn("doesn't exist", why["nofolder"])

    def test_one_run_at_a_time_and_history_is_trimmed(self):
        self.jobs([{"id": "ok", "command": [PY, "-c", "1"]}])
        nightjobs.DATA.mkdir(parents=True)
        (nightjobs.DATA / "running.lock").write_text("1")
        with self.assertRaises(nightjobs.JobError): nightjobs.run_all()
        (nightjobs.DATA / "running.lock").unlink()
        with mock.patch.object(nightjobs, "RUNS_KEEP", 3):
            ids = [nightjobs.run_all()["id"] for _ in range(5)]
        self.assertEqual([r["id"] for r in nightjobs.runs(10)], ids[::-1][:3])

    def test_bad_list_and_command_line(self):
        nightjobs.JOBS_FILE.write_text("[{oops")
        with self.assertRaises(nightjobs.JobError): nightjobs.load_jobs()
        self.assertEqual(nightjobs.main(["run"]), 2)
        self.jobs([{"id": "ok", "command": [PY, "-c", "1"]}])
        with mock.patch("builtins.print"):
            self.assertEqual(nightjobs.main(["run"]), 0)
            self.assertEqual(nightjobs.main(["last"]), 0)
            self.assertEqual(nightjobs.main(["list"]), 0)


class ThroughThePi(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        self.old = nightjobs.JOBS_FILE, nightjobs.DATA, nightjobs._cpu, nightjobs.claude_limits.FILE
        nightjobs.JOBS_FILE, nightjobs.DATA = t / "nightjobs.json", t / "night_runs"
        nightjobs._cpu = lambda: 0.0                            # a quiet PC, whatever this machine is doing
        nightjobs.claude_limits.FILE = t / "claude_limits.json"  # no allowance snapshot
        nightjobs.JOBS_FILE.write_text(json.dumps([{"id": "ok", "name": "OK", "command": [PY, "-c", "print('fine')"]},
                                                   {"id": "push", "command": ["git", "push"]}]))
        script = t / "fake.py"; script.write_text(FAKE)
        ccusage_pc.BASE = [PY, str(script), str(t / "calls.txt"), json.dumps(DAILY), json.dumps(WEEKLY)]
        ccusage_pc.cache.update(at=0.0, data=None)
        self.hub_server = TestServer(hub.make_app()); await self.hub_server.start_server()
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        pi.CFG.update(hub_url=str(self.hub_server.make_url("")).rstrip("/"), hub_token="test-token", llm_url="http://127.0.0.1:9",
                      brain_dir=str(t / "brain"), backup_dir=str(t / "backups"), warm_up=False, worker_idle=0.05, connector_tick=3600, pi_token="")
        self.pi_server = TestServer(pi.make_app()); await self.pi_server.start_server()
        self.base = str(self.pi_server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        nightjobs.JOBS_FILE, nightjobs.DATA, nightjobs._cpu, nightjobs.claude_limits.FILE = self.old
        ccusage_pc.BASE = None; ccusage_pc.cache.update(at=0.0, data=None)
        await self.http.close(); await self.pi_server.close(); await self.hub_server.close(); self.tmp.cleanup()

    async def get(self, path):
        async with self.http.get(self.base + path) as r:
            return r.status, await r.json()

    async def test_night_jobs_before_and_after_a_run(self):
        st, d = await self.get("/api/pc/night-jobs")
        self.assertEqual(st, 200); self.assertIsNone(d["last"]); self.assertFalse(d["running"])
        self.assertEqual([j["id"] for j in d["jobs"]], ["ok", "push"]); self.assertIn("isn't allowed", d["jobs"][1]["problem"])
        await asyncio.to_thread(nightjobs.run_all)
        _, d = await self.get("/api/pc/night-jobs")
        self.assertEqual([(j["id"], j["status"]) for j in d["last"]["jobs"]], [("ok", "passed"), ("push", "skipped")])
        self.assertIn("fine", d["last"]["jobs"][0]["output"]); self.assertEqual(len(d["history"]), 1)

    async def test_claude_usage_through_the_pi(self):
        st, d = await self.get("/api/pc/claude-usage")
        self.assertEqual(st, 200); self.assertTrue(d["ok"]); self.assertEqual(len(d["days"]), 14)

    async def test_pc_down_is_a_clear_error(self):
        pi.CFG["hub_url"] = "http://127.0.0.1:9"
        st, d = await self.get("/api/pc/night-jobs")
        self.assertEqual(st, 502); self.assertIn("Can't reach the hub", d["error"])


if __name__ == "__main__":
    unittest.main()
