# Factory tests (Coding > Factory): tickets go builder -> checks -> reviewer -> Hari's two-tap merge, one at a
# time per repo, each in its own git worktree. The builder is a tiny Python script standing in for Claude Code,
# the reviewers are a fake brains.ask, and the repo is a temp git repo. Nothing real is contacted.

import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

from yarl import URL

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402  (a fake PC hub + the Pi app, both real servers on localhost)

import app as pi  # noqa: E402
import brains  # noqa: E402
import coding  # noqa: E402
import factory  # noqa: E402
import factory_pc  # noqa: E402
import pctasks  # noqa: E402

# The fake builder: saves the prompt it got (so tests can read it), then does what MODE.txt says.
BUILDER = r"""
import pathlib, sys
prompt = sys.stdin.read()
box = pathlib.Path(sys.argv[1])
n = len(list(box.glob('prompt-*.txt'))) + 1
(box / f'prompt-{n}.txt').write_text(prompt)
mode = (box / 'MODE.txt').read_text().strip() if (box / 'MODE.txt').exists() else 'good'
if mode == 'good' or (mode == 'second' and n >= 2):
    pathlib.Path('feature.txt').write_text('made in round %d' % n)
elif mode in ('wrong', 'second'):
    pathlib.Path('other.txt').write_text('not what was asked')
print('Done: I built it and all tests pass.')
"""
CHECK = "import pathlib, sys; ok = pathlib.Path('feature.txt').exists(); print('feature ok' if ok else 'feature.txt missing'); sys.exit(0 if ok else 1)"


class FactoryBase(Base):
    async def asyncSetUp(self):
        pi.CFG["factory_tick"] = 0.05
        pi.CFG["factory_skip_until"] = {"codex": "2999-01-01"}       # Codex is out of usage: the reviewer must skip it
        await super().asyncSetUp()
        tmp = Path(self.tmp.name)
        self.repo, self.box = tmp / "site", tmp / "box"
        self.repo.mkdir(); self.box.mkdir()
        self.git("init", "-q"); self.git("config", "user.email", "t@example.com"); self.git("config", "user.name", "T")
        self.git("checkout", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("one"); self.git("add", "."); self.git("commit", "-qm", "first commit")
        self._saved = (coding.CONFIG, coding.AGENTS, coding.LOG, factory_pc.LOG, pctasks.TASKS_FILE, brains.ask)
        coding.CONFIG, coding.LOG, factory_pc.LOG = tmp / "repos.json", tmp / "code_runs.jsonl", tmp / "factory.jsonl"
        coding.CONFIG.write_text(json.dumps({"roots": [], "repos": [{"name": "site", "path": str(self.repo)}], "factory_worktrees": str(tmp / "wt"),
                                             "commands": {"site": {"Feature check": [sys.executable, "-c", CHECK]}}}))
        pctasks.TASKS_FILE = tmp / "tasks.json"
        pctasks.TASKS_FILE.write_text(json.dumps([
            {"id": "site_lint", "name": "Lint", "type": "command", "command": [sys.executable, "-c", "print('lint ok')"], "repos": ["site"], "default_test": True},
            {"id": "risky", "name": "Risky", "type": "command", "command": [sys.executable, "-c", "print(1)"], "repos": ["site"], "confirm": True},
            {"id": "other", "name": "Other repo", "type": "command", "command": [sys.executable, "-c", "print(1)"], "repos": ["elsewhere"]}]))
        coding.AGENTS = {"claude": {"name": "Fake Claude Code", "exe": sys.executable, "args": ["-c", BUILDER, str(self.box)]}}
        coding.runs.clear()
        self.verdicts, self.asked, self.gemini_down = [], [], False

        async def fake_ask(key, prompt, timeout=420):
            self.asked.append((key, prompt))
            if key == "gemini" and not self.gemini_down:
                return self.verdicts.pop(0) if self.verdicts else json.dumps({"verdict": "pass", "notes": []})
            if key == "claude":
                return json.dumps({"verdict": "pass", "notes": ["Claude looked hard and it holds up"]})
            raise brains.BrainError("Gemini has hit its usage limit on your plan.")
        brains.ask = fake_ask

    async def asyncTearDown(self):
        coding.CONFIG, coding.AGENTS, coding.LOG, factory_pc.LOG, pctasks.TASKS_FILE, brains.ask = self._saved
        await super().asyncTearDown()

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.repo, capture_output=True, text=True).stdout.strip()

    def mode(self, m):
        (self.box / "MODE.txt").write_text(m)

    async def ticket(self, title="Add the feature file", check="cmd:Feature check", done="A feature.txt file exists at the top of the repo."):
        st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": title, "done_looks": done, "check": check})
        self.assertEqual(st, 200, out)
        return out["ticket"]["id"]

    async def get(self, tid):
        return (await self.call("GET", f"/api/factory/tickets/{tid}"))[1]["ticket"]

    async def settle(self, tid, states=("ready", "needs_you", "failed", "merged")):
        async def check():
            t = await self.get(tid)
            return t if t["state"] in states else None
        return await self.until(check, tries=1500)


class FactoryTests(FactoryBase):
    async def test_ticket_builds_in_its_own_worktree_is_checked_by_the_hub_reviewed_and_merged_on_two_taps(self):
        _, checks = await self.call("GET", "/api/factory/checks?repo=site")
        self.assertEqual([(c["id"], c["default"]) for c in checks["checks"]], [("cmd:Feature check", False), ("task:site_lint", True)])   # not git built-ins, not confirm tasks, not other repos
        tid = await self.ticket()
        t = await self.settle(tid)
        self.assertEqual(t["state"], "ready", t)
        self.assertEqual(t["branch"], f"factory/{tid}-add-the-feature-file")
        self.assertEqual((t["base_branch"], t["round"]), ("main", 1))
        self.assertEqual([(c["label"], c["ok"]) for c in t["checks"]], [("Feature check", True), ("Lint", True)])   # the picked check + the default test
        self.assertIn("feature ok", t["checks"][0]["tail"])
        self.assertEqual(t["reviewer"], "Gemini")                                           # Codex skipped (out of usage), Gemini reviewed
        self.assertNotIn("codex", [k for k, _ in self.asked])
        self.assertFalse((self.repo / "feature.txt").exists())                              # the main checkout was never touched
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), "main")
        prompt = (self.box / "prompt-1.txt").read_text()
        self.assertIn("A feature.txt file exists", prompt); self.assertIn("Do not push", prompt)
        review = self.asked[-1][1]
        self.assertIn("A feature.txt file exists", review); self.assertIn("+made in round 1", review); self.assertIn("Feature check: passed", review)
        kinds = [e["kind"] for e in t["events"]]
        self.assertEqual(kinds[:3], ["queued", "started", "building"]); self.assertIn("built", kinds); self.assertEqual(kinds[-1], "ready")
        _, now = await self.call("GET", "/api/now")
        self.assertEqual([(f["id"], f["state"]) for f in now["factory"]], [(tid, "ready")])    # Home's "needs you now"
        _, d = await self.call("GET", f"/api/factory/tickets/{tid}/diff")
        self.assertIn("+++ b/feature.txt", d["diff"])

        _, first = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {})             # tap one: nothing merges yet
        self.assertIn("confirm", first)
        self.assertFalse((self.repo / "feature.txt").exists())
        st, bad = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {"confirm": "made-up"})
        self.assertEqual(st, 400); self.assertIn("two taps", bad["error"])
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {"confirm": first["confirm"]})
        self.assertEqual(st, 200, out)
        self.assertEqual((out["into"], out["fast_forward"]), ("main", True))
        self.assertEqual((self.repo / "feature.txt").read_text(), "made in round 1")
        self.assertEqual(self.git("branch", "--list", "factory/*"), "")                        # branch and worktree cleaned up
        self.assertFalse(any((Path(self.tmp.name) / "wt").rglob("feature.txt")))
        self.assertEqual((await self.get(tid))["state"], "merged")
        st, again = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {"confirm": first["confirm"]})
        self.assertEqual(st, 400)                                                           # a token works once
        _, f = await self.call("GET", "/api/factory?repo=site")
        cap = f["captain"][0]
        self.assertEqual(([c["id"] for c in cap["close"]], cap["next"]), ([tid], "Close 1 finished ticket"))
        _, out = await self.call("POST", "/api/factory/close", {"repo": "site"})
        self.assertEqual(out["closed"], 1)
        _, f = await self.call("GET", "/api/factory?repo=site")
        self.assertEqual((f["tickets"], [x["id"] for x in f["closed"]]), ([], [tid]))

    async def test_reviewer_notes_go_back_to_the_builder_once(self):
        self.verdicts = [json.dumps({"verdict": "changes", "notes": ["Say what the file is for"]}), "Sure! " + json.dumps({"verdict": "pass", "notes": []})]
        tid = await self.ticket(check="")
        t = await self.settle(tid)
        self.assertEqual((t["state"], t["round"], t["reviewer"]), ("ready", 2, "Gemini"))
        second = (self.box / "prompt-2.txt").read_text()
        self.assertIn("round 2", second); self.assertIn("Say what the file is for", second)
        self.assertIn("sent_back", [e["kind"] for e in t["events"]])
        self.assertEqual([c["label"] for c in t["checks"]], ["Lint"])                   # no check picked: the default test still runs

    async def test_a_reviewer_that_keeps_asking_for_changes_stops_after_two_rounds(self):
        self.verdicts = [json.dumps({"verdict": "changes", "notes": ["Not good enough"]})] * 2
        tid = await self.ticket()
        t = await self.settle(tid)
        self.assertEqual((t["state"], t["round"]), ("needs_you", 2))
        self.assertIn("still wants changes", t["why"])
        self.assertFalse((self.box / "prompt-3.txt").exists())                          # never a third build
        _, now = await self.call("GET", "/api/now")
        self.assertEqual(now["factory"][0]["state"], "needs_you")

    async def test_the_hub_reruns_the_check_itself_and_a_failure_goes_back_once(self):
        self.mode("second")                                                             # round 1 does the wrong thing, round 2 fixes it
        tid = await self.ticket()
        t = await self.settle(tid)
        self.assertEqual((t["state"], t["round"]), ("ready", 2))
        self.assertIn("feature.txt missing", (self.box / "prompt-2.txt").read_text())   # the hub's own check output went back to the builder
        self.mode("wrong")                                                              # the builder says "all tests pass" but never does it
        tid2 = await self.ticket(title="Another one")
        t2 = await self.settle(tid2)
        self.assertEqual((t2["state"], t2["round"]), ("needs_you", 2))
        self.assertIn("Feature check fails", t2["why"])
        self.assertEqual(t2["reviewer"], "")                                            # a failing ticket never reaches review

    async def test_a_builder_that_changes_nothing_needs_you_and_can_be_thrown_away(self):
        self.mode("nothing")
        tid = await self.ticket()
        t = await self.settle(tid)
        self.assertEqual(t["state"], "needs_you"); self.assertIn("changed nothing", t["why"])
        self.assertTrue(self.git("branch", "--list", t["branch"]))
        _, first = await self.call("POST", f"/api/factory/tickets/{tid}/discard", {})
        self.assertIn("confirm", first)
        self.assertTrue(self.git("branch", "--list", t["branch"]))                      # one tap does nothing
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/discard", {"confirm": first["confirm"]})
        self.assertEqual(st, 200, out)
        self.assertEqual(self.git("branch", "--list", t["branch"]), "")
        self.assertEqual((await self.get(tid))["state"], "thrown")

    async def test_one_ticket_at_a_time_per_repo(self):
        a = await self.ticket(title="First")
        b = await self.ticket(title="Second")
        seen = set()
        async def check():
            _, f = await self.call("GET", "/api/factory?repo=site")
            moving = [t["id"] for t in f["tickets"] if t["state"] in factory.ACTIVE]
            seen.add(len(moving))
            return all(t["state"] == "ready" for t in f["tickets"]) and f
        f = await self.until(check, tries=1500)
        self.assertEqual(seen - {0, 1}, set())                                          # never two moving at once
        ta, tb = (next(t for t in f["tickets"] if t["id"] == x) for x in (a, b))
        ready_a = next(e["at"] for e in ta["events"] if e["kind"] == "ready")
        start_b = next(e["at"] for e in tb["events"] if e["kind"] == "started")
        self.assertLessEqual(ready_a, start_b)
        cap = f["captain"][0]
        self.assertEqual(cap["ready"], [a, b]); self.assertTrue(cap["next"].startswith(f"Merge #{a}"))

    async def test_rerun_checks_and_bad_requests(self):
        st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": "No criteria", "done_looks": "  "})
        self.assertEqual(st, 400); self.assertIn("done", out["error"])
        for bad in ("cmd:Status", "task:risky", "task:other", "rm -rf /"):                # only the repo's allowed checks
            st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": "x", "done_looks": "y", "check": bad})
            self.assertEqual(st, 400, bad)
        tid = await self.ticket()
        await self.settle(tid)
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/recheck", {})
        self.assertEqual(st, 200, out)
        t = await self.settle(tid, ("ready", "needs_you"))
        self.assertEqual(t["state"], "ready")
        self.assertEqual(sum(1 for e in t["events"] if e["kind"] == "check"), 5)          # 2 checks + "running again" + 2 checks
        st, _ = await self.call("POST", f"/api/factory/tickets/{tid}/retry", {})
        self.assertEqual(st, 400)                                                       # a ready ticket isn't retried

    async def test_when_gemini_is_out_a_fresh_claude_reviews_adversarially(self):
        self.gemini_down = True
        tid = await self.ticket()
        t = await self.settle(tid)
        self.assertEqual((t["state"], t["reviewer"], t["notes"]), ("ready", "Claude (fresh session)", ["Claude looked hard and it holds up"]))
        self.assertEqual([k for k, _ in self.asked], ["gemini", "claude"])
        self.assertIn("Assume it cut corners", self.asked[-1][1])
        self.assertIn("usage limit", t["events"][-1]["text"])                            # the trail says why Gemini didn't review

    async def test_the_pc_refuses_to_merge_without_the_tap_and_isnt_reachable_through_the_code_passthrough(self):
        hub_base = str(self.hub_server.make_url("")).rstrip("/")
        headers = {"Authorization": "Bearer test-token"}
        async with self.http.post(hub_base + "/api/factory/repos/site/merge", json={"id": 1, "slug": "x"}, headers=headers) as r:
            self.assertEqual(r.status, 400); self.assertIn("two taps", (await r.json())["error"])
        async with self.http.post(hub_base + "/api/factory/repos/site/prepare", json={"id": 1, "slug": "../../evil"}, headers=headers) as r:
            self.assertEqual(r.status, 400)
        for sneaky in ("/api/code/..%2Ffactory/repos/site/merge", "/api/code/%2E%2E/factory/repos/site/merge"):   # the Pi's /api/code pass-through can't step out
            async with self.http.post(URL(self.base + sneaky, encoded=True), json={"id": 1, "slug": "x", "confirmed": True}) as r:
                self.assertNotEqual(r.status, 200, sneaky)
                self.assertNotIn("two taps", await r.text())                          # it never reached the PC's merge


    async def test_the_factory_screen_is_served_after_t3_code(self):
        async with self.http.get(self.base + "/") as r:
            page = await r.text()
        self.assertLess(page.index("hub-t3.js"), page.index("hub-factory.js"))           # it wraps the Coding view T3 Code set up
        async with self.http.get(self.base + "/hub-factory.js") as r:
            self.assertEqual(r.status, 200); self.assertIn("twoTap", await r.text())


class FactoryRuleTests(unittest.TestCase):
    def test_reviewer_order_skips_the_builder_and_brains_out_of_usage(self):
        self.assertEqual(factory.reviewers({}, "claude", today="2026-11-25"), ["gemini", "claude"])
        self.assertEqual(factory.reviewers({}, "claude", today="2026-12-20"), ["codex", "gemini", "claude"])
        self.assertEqual(factory.reviewers({}, "codex", today="2027-01-01"), ["gemini", "claude"])

    def test_claude_reviews_as_an_adversary_and_verdicts_are_parsed_strictly(self):
        t = {"id": 3, "title": "T", "done_looks": "It works", "repo": "r"}
        self.assertIn("Assume it cut corners", factory.review_prompt(t, "diff", [], "claude"))
        self.assertNotIn("Assume it cut corners", factory.review_prompt(t, "diff", [], "gemini"))
        self.assertEqual(factory.parse_verdict('Here: {"verdict": "PASS", "notes": "fine"}'), {"verdict": "pass", "notes": ["fine"]})
        self.assertIsNone(factory.parse_verdict('{"verdict": "maybe"}'))
        self.assertIsNone(factory.parse_verdict("looks good to me"))
        self.assertEqual(factory.slugify("Fix: the Login page!!"), "fix-the-login-page")


if __name__ == "__main__":
    unittest.main()
