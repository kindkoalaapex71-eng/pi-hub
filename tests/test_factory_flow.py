# Factory flow tests (pi/factory_flow.py): "keep going until checks pass", "after #N" links, catching up with the
# latest code after a merge (and rebuilding on a clash), routing work back to the crew member who owns the files,
# part locks with a timeout, inline diff comments with reviewer comments Hari approves or rejects, and spec-first
# tickets. Builders are tiny Python scripts, reviewers and spec writers are a fake brains.ask, chat tabs are
# test_brain's fake Chrome profiles, and the repo is a temp git repo. Nothing real is contacted.

import asyncio
import contextlib
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_factory_crew as crew_tests  # noqa: E402  (module imports, so their own tests don't run twice from here)
from test_factory import FactoryBase  # noqa: E402

files = crew_tests.files

import app as pi  # noqa: E402
import brains  # noqa: E402
import coding  # noqa: E402
import factory  # noqa: E402
import factory_crew  # noqa: E402
import factory_flow  # noqa: E402

# A builder that writes what the ticket says: every line "WRITE path=content" in the prompt becomes that file.
WRITER = r"""
import pathlib, re, sys
prompt = sys.stdin.read()
box = pathlib.Path(sys.argv[1])
n = len(list(box.glob('prompt-*.txt'))) + 1
(box / f'prompt-{n}.txt').write_text(prompt)
for path, body in re.findall(r'^WRITE (\S+)=(.*)$', prompt, re.M):
    pathlib.Path(path).write_text(body.strip())
print('Done.')
"""
SLOW = "import sys, time; sys.stdin.read(); time.sleep(60)"


class FlowBase(FactoryBase):
    async def asyncTearDown(self):
        for k in ("factory_lock_minutes",):
            pi.CFG.pop(k, None)
        await super().asyncTearDown()

    def writer(self):
        coding.AGENTS = {"claude": {"name": "Fake Claude Code", "exe": sys.executable, "args": ["-c", WRITER, str(self.box)]}}

    async def add(self, **b):
        st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "check": "", **b})
        self.assertEqual(st, 200, out)
        return out["ticket"]

    async def merge(self, tid):
        st, first = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {})
        self.assertEqual(st, 200, first)
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {"confirm": first["confirm"]})
        self.assertEqual(st, 200, out)
        return out

    def text(self, t):
        return "\n".join(e["text"] for e in t["events"])


class LoopAndLinkTests(FlowBase):
    async def test_keep_going_until_checks_pass_feeds_the_output_back_and_the_loop_guard_stops_a_repeat(self):
        self.mode("wrong")                                                              # the builder never makes the check pass
        t = await self.add(title="Loop it", done_looks="feature.txt exists", check="cmd:Feature check", loop=True)
        self.assertEqual(t["max_rounds"], 3)                                            # "on" means the default 3
        t = await self.settle(t["id"])
        # the check fails with exactly the same output in rounds 1 and 2, so the loop guard stops it before a 3rd build
        self.assertEqual((t["state"], t["round"]), ("needs_you", 2))
        self.assertIn("fails the same way every round", t["why"])
        self.assertTrue((self.box / "prompt-2.txt").exists()); self.assertFalse((self.box / "prompt-3.txt").exists())
        second = (self.box / "prompt-2.txt").read_text()
        self.assertIn("round 2 of 3", second); self.assertIn("feature.txt missing", second)   # the hub's own check output went back
        text = self.text(t)
        self.assertIn("Round 1 of 3: the check failed (Feature check: feature.txt missing)", text)
        self.assertIn("Round 2 of 3: the check failed with exactly the same output as last round", text)
        self.assertIn("loop guard stopped it", text)
        _, f = await self.call("GET", "/api/factory?repo=site")
        self.assertEqual(f["tickets"][0]["max_rounds"], 3)

    async def test_a_linked_ticket_waits_for_its_parent_to_merge_then_starts_on_the_latest_code(self):
        st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": "x", "done_looks": "y", "after": "#999"})
        self.assertEqual(st, 400); self.assertIn("no ticket #999", out["error"])
        st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": "x", "done_looks": "y", "after": "soon"})
        self.assertEqual(st, 400)
        _, f = await self.call("GET", "/api/factory?repo=site")
        self.assertEqual(f["tickets"], [])                                              # a bad option undoes the whole ticket
        a = (await self.add(title="Parent", done_looks="feature.txt exists"))["id"]
        b = (await self.add(title="Child", done_looks="feature.txt exists", after=f"#{a}"))["id"]
        c = (await self.add(title="Unlinked", done_looks="feature.txt exists"))["id"]
        await self.settle(a); await self.settle(c)                                       # the unlinked one doesn't wait behind the child
        tb = await self.get(b)
        self.assertEqual((tb["state"], tb["why"], tb["branch"]), ("queued", f"Waiting for #{a} Parent to be merged", ""))
        await self.merge(a)
        head = self.git("rev-parse", "HEAD")
        tb = await self.settle(b)
        self.assertEqual(tb["state"], "ready", tb)
        self.assertEqual(tb["base_sha"], head)                                          # built from the code with the parent in it
        self.assertIn(f"#{a} is merged, so this one starts now", self.text(tb))


class CatchUpTests(FlowBase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.writer()

    async def test_after_a_merge_ready_tickets_catch_up_and_recheck_or_rebuild_on_a_clash(self):
        a = (await self.add(title="A", done_looks="WRITE x.txt=from A"))["id"]
        b = (await self.add(title="B", done_looks="WRITE x.txt=from B"))["id"]
        c = (await self.add(title="C", done_looks="WRITE y.txt=from C"))["id"]
        for tid in (a, b, c):
            self.assertEqual((await self.settle(tid))["state"], "ready")
        await self.merge(a)
        tb = await self.settle(b, ("ready", "needs_you", "failed"))
        tc = await self.settle(c, ("ready", "needs_you", "failed"))
        self.assertEqual((tb["state"], tc["state"]), ("ready", "ready"), (self.text(tb), self.text(tc)))
        self.assertIn("clashes with the latest code on main (#%d was merged). The files that clashed: x.txt." % a, self.text(tb))
        self.assertIn("The repo moved on (#%d was merged)" % a, self.text(tc))            # no clash: brought up to date, checks again
        self.assertNotIn("rebuild", [e["kind"] for e in tc["events"]])
        head = self.git("rev-parse", "HEAD")
        self.assertEqual((tb["base_sha"], tc["base_sha"]), (head, head))
        rebuilt = max(self.box.glob("prompt-*.txt"), key=lambda p: int(p.stem.split("-")[1])).read_text()
        self.assertIn("x.txt", rebuilt); self.assertIn("fresh copy of the latest code", rebuilt)  # the builder heard why
        await self.merge(c)
        tb = await self.settle(b, ("ready", "needs_you", "failed"))
        self.assertEqual(tb["state"], "ready")
        await self.merge(b)
        self.assertEqual(((self.repo / "x.txt").read_text(), (self.repo / "y.txt").read_text()), ("from B", "from C"))

        d = (await self.add(title="D", done_looks="WRITE z.txt=from D"))["id"]
        await self.settle(d)
        (self.repo / "w.txt").write_text("by hand"); self.git("add", "w.txt"); self.git("commit", "-qm", "by hand")
        st, out = await self.call("POST", f"/api/factory/tickets/{d}/merge", {})           # Merge's first tap checks the base first
        self.assertEqual(st, 400); self.assertIn("moved on", out["error"])
        td = await self.settle(d, ("ready", "needs_you", "failed"))
        self.assertEqual((td["state"], td["base_sha"]), ("ready", self.git("rev-parse", "HEAD")))
        await self.merge(d)
        self.assertEqual((self.repo / "z.txt").read_text(), "from D")


class LockTests(FlowBase):
    async def test_a_builder_stuck_past_its_lock_is_stopped_and_released(self):
        coding.AGENTS = {"claude": {"name": "Fake Claude Code", "exe": sys.executable, "args": ["-c", SLOW]}}
        pi.CFG["factory_lock_minutes"] = 0.01                                           # 0.6 seconds
        t = await self.add(title="Stuck", done_looks="anything")
        t = await self.settle(t["id"], ("needs_you", "failed", "ready"))
        self.assertEqual(t["state"], "needs_you", self.text(t))
        self.assertIn("stuck", t["why"]); self.assertIn("released", self.text(t))
        runs = [r for r in coding.runs.values() if r["kind"] == "agent"]
        for _ in range(100):
            if all(r["status"] != "running" for r in runs):
                break
            await asyncio.sleep(0.05)
        self.assertTrue(runs and all(r["status"] != "running" for r in runs))          # the builder process was stopped


class CommentTests(FlowBase):
    async def test_line_comments_go_back_together_and_rejected_reviewer_comments_are_not_repeated(self):
        c1 = {"file": "feature.txt", "line": 1, "text": "Rename the word made to built everywhere"}
        c2 = {"file": "feature.txt", "line": 1, "text": "Add a trailing newline"}
        self.verdicts = [json.dumps({"verdict": "pass", "notes": [], "comments": [c1, c2]}),
                         json.dumps({"verdict": "pass", "notes": [], "comments": [{**c1, "text": "Please rename made to built everywhere"}]})]
        tid = (await self.add(title="Commented", done_looks="feature.txt exists"))["id"]
        t = await self.settle(tid)
        self.assertEqual(t["state"], "ready")
        _, out = await self.call("GET", f"/api/factory/tickets/{tid}/comments")
        pend = out["comments"]
        self.assertEqual([(x["author"], x["status"]) for x in pend], [("reviewer", "pending")] * 2)   # they wait for Hari
        st, bad = await self.call("POST", f"/api/factory/comments/{pend[0]['id']}", {"action": "delete"})
        self.assertEqual(st, 400)                                                       # a reviewer comment is rejected, not deleted
        await self.call("POST", f"/api/factory/comments/{pend[0]['id']}", {"action": "reject"})
        await self.call("POST", f"/api/factory/comments/{pend[1]['id']}", {"action": "approve"})
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/comments", {"file": "feature.txt", "line": 1, "body": "Say which round made it", "hunk": "+made in round 1"})
        self.assertEqual(st, 200, out)
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/comments", {"file": "feature.txt", "line": 1, "body": "   "})
        self.assertEqual(st, 400)
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/send", {})
        self.assertEqual((st, out.get("sent")), (200, 2), out)
        t = await self.settle(tid)
        self.assertEqual((t["state"], t["round"]), ("ready", 2))
        second = (self.box / "prompt-2.txt").read_text()
        self.assertIn("feature.txt line 1: Say which round made it", second); self.assertIn("Add a trailing newline", second)
        self.assertNotIn("Rename the word made", second)                                # the rejected one never went
        review = self.asked[-1][1]
        self.assertIn("already rejected", review); self.assertIn("Rename the word made to built everywhere", review)
        _, out = await self.call("GET", f"/api/factory/tickets/{tid}/comments")
        self.assertEqual(sorted(x["status"] for x in out["comments"]), ["rejected", "sent", "sent"])   # the repeat was dropped
        self.assertIn("1 you'd rejected before were dropped", self.text(t))
        st, _ = await self.call("POST", f"/api/factory/tickets/{tid}/send", {})
        self.assertEqual(st, 400)                                                       # nothing left to send


class SpecTests(FlowBase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.specs, self.plans = [], []
        fake = brains.ask

        async def ask(key, prompt, timeout=420):
            if prompt.startswith("You are the spec writer"):
                self.asked.append((key, prompt))
                return self.specs.pop(0)
            if prompt.startswith("You are the planner in a software factory. Turn"):
                self.asked.append((key, prompt))
                return self.plans.pop(0)
            return await fake(key, prompt, timeout)
        brains.ask = ask

    async def test_spec_then_plan_then_build_then_converge(self):
        self.specs = ["Here it is: " + json.dumps({"story": "As Hari, I want a feature file, so that I know it ran", "done": ["feature.txt exists"], "edge_cases": ["Question: what if it exists?"]})]
        self.plans = [json.dumps({"tasks": [{"title": "Write the file", "done": "feature.txt exists", "files": ["feature.txt", "../evil.txt"]}, {"title": "Mention it", "done": "said"}]})]
        self.verdicts = [json.dumps({"verdict": "pass", "notes": [], "gaps": ["The edge case about an existing file isn't handled"]}),
                         json.dumps({"verdict": "pass", "notes": [], "gaps": []})]
        t = await self.add(title="Spec it", done_looks="Make the feature file", spec="feature")
        self.assertEqual((t["state"], t["kind_words"]), ("speccing", "Spec first"))
        t = await self.settle(t["id"], ("spec_check", "needs_you", "failed"))
        self.assertEqual(t["state"], "spec_check", self.text(t))
        self.assertEqual(t["spec"]["done"], ["feature.txt exists"])
        spec = {**t["spec"], "done": ["feature.txt exists", "It says which round made it"]}          # Hari edits it
        st, out = await self.call("POST", f"/api/factory/tickets/{t['id']}/spec", {"spec": spec, "approve": True})
        self.assertEqual(st, 200, out)
        t = await self.settle(t["id"], ("plan_check", "needs_you", "failed"))
        self.assertEqual(t["state"], "plan_check", self.text(t))
        self.assertIn("From the approved spec:\n- feature.txt exists\n- It says which round made it", t["done_looks"])
        self.assertEqual([(x["title"], x["files"]) for x in t["tasks"]], [("Write the file", ["feature.txt"]), ("Mention it", [])])   # the unsafe path is dropped
        st, out = await self.call("POST", f"/api/factory/tickets/{t['id']}/plan", {"approve": True, "split": "one"})
        self.assertEqual(st, 200, out)
        t = await self.settle(t["id"])
        self.assertEqual((t["state"], t["round"]), ("ready", 2), self.text(t))
        first = (self.box / "prompt-1.txt").read_text()
        self.assertIn("The approved spec (build exactly this):", first); self.assertIn("1. Write the file: feature.txt exists", first)
        self.assertIn("Spec gap: The edge case about an existing file", (self.box / "prompt-2.txt").read_text())
        self.assertIn("Converged: every point of the spec is met.", self.text(t))
        self.assertIn('"gaps"', self.asked[-1][1])

    async def test_tasks_can_become_linked_sub_tickets(self):
        self.specs = [json.dumps({"story": "As Hari, I want two things", "done": ["one", "two"], "edge_cases": []})]
        self.plans = [json.dumps({"tasks": [{"title": "First half", "done": "feature.txt exists"}, {"title": "Second half", "done": "feature.txt exists"}]})]
        t = await self.add(title="Big one", done_looks="Two parts", spec="feature", loop=4)
        t = await self.settle(t["id"], ("spec_check",))
        await self.call("POST", f"/api/factory/tickets/{t['id']}/spec", {"approve": True})
        t = await self.settle(t["id"], ("plan_check",))
        st, out = await self.call("POST", f"/api/factory/tickets/{t['id']}/plan", {"approve": True, "split": "tickets"})
        self.assertEqual(st, 200, out)
        k1, k2 = out["tickets"]
        self.assertEqual(out["ticket"]["state"], "split")
        t1 = await self.settle(k1)
        self.assertEqual(t1["state"], "ready")
        t2 = await self.get(k2)
        self.assertEqual((t2["state"], t2["after_id"], t2["parent_id"], t2["max_rounds"]), ("queued", k1, t["id"], 4))
        self.assertEqual(t2["why"], f"Waiting for #{k1} First half to be merged")

    async def test_an_idea_check_gives_a_verdict_and_only_build_goes_on(self):
        self.specs = [json.dumps({"verdict": "don't", "why": "It duplicates the search page.", "questions": []}),
                      json.dumps({"story": "As Hari, I want it", "done": ["it works"], "edge_cases": []})]
        t = await self.add(title="An idea", done_looks="What if the factory sang?", spec="idea")
        t = await self.settle(t["id"], ("spec_check", "needs_you"))
        self.assertEqual((t["state"], t["outcome"], t["spec"]["verdict"]), ("spec_check", "dont", "dont"))
        self.assertIn("Don't build it", t["why"])
        st, out = await self.call("POST", f"/api/factory/tickets/{t['id']}/spec", {"approve": True})
        self.assertEqual(st, 400); self.assertIn("build", out["error"])
        st, out = await self.call("POST", f"/api/factory/tickets/{t['id']}/spec", {"spec": {**t["spec"], "verdict": "build"}, "approve": True})
        self.assertEqual(st, 200, out)
        t = await self.settle(t["id"], ("spec_check", "needs_you"))
        self.assertEqual((t["state"], t["spec_kind"], t["spec"]["story"]), ("spec_check", "feature", "As Hari, I want it"))
        self.assertIn("duplicates the search page", self.asked[-1][1])                  # the assessment fed the spec


class RoutingTests(crew_tests.CrewTests):
    """Reuses the crew setup (fake chat tabs); only the test below runs here."""
    for _n in [n for n in dir(crew_tests.CrewTests) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    async def test_a_failed_check_goes_back_only_to_the_part_that_owns_the_file(self):
        check = "import util, sys; v = util.answer(); print('util.py: answer() gave %s' % v); sys.exit(0 if v == 42 else 1)"
        cfg = json.loads(coding.CONFIG.read_text())
        cfg["commands"]["site"] = {"Util check": [sys.executable, "-c", check]}
        coding.CONFIG.write_text(json.dumps(cfg))
        await self.crew({"mode": "crew", "members": ["tab:main/gemini", "tab:work/claude"], "planner": "tab:main/gemini", "integrator": "tab:main/gemini"})
        plan = {"summary": "two files", "parts": [{"title": "Helper", "files": ["util.py"], "interfaces": "answer()"}, {"title": "Main", "files": ["app.py"], "interfaces": "main()"}]}

        def gemini(p, n):
            if "You are the planner" in p:
                return json.dumps(plan)
            if "YOUR part is: Helper" in p:
                return files(("util.py", "def answer():\n    return %d" % (42 if "Fix these" in p else 41)))
            return "NO CHANGES" + " " * (n % 3)

        self.script = {"gemini": gemini, "claude": lambda p, n: files(("app.py", "import util\n\n\ndef main():\n    return util.answer()")),
                       "perplexity": lambda p, n: json.dumps({"verdict": "pass", "notes": []})}
        tid = await self.ticket(title="Routed", check="cmd:Util check", done="util.answer() returns 42")
        t = await self.settle(tid)
        self.assertEqual((t["state"], t["round"]), ("ready", 2), "\n".join(e["text"] for e in t["events"]))
        self.assertIn("Sent to Part 1 Helper (Gemini chat tab (main), owns util.py), then the integrator.", "\n".join(e["text"] for e in t["events"]))
        self.assertEqual(sum("YOUR part is: Helper" in p for p in self.prompts["gemini"]), 2)
        self.assertEqual(sum("YOUR part is: Main" in p for p in self.prompts["claude"]), 1)   # the part that wasn't named isn't redone
        self.assertEqual([(p["title"], p["status"]) for p in t["parts"]], [("Helper", "done"), ("Main", "done"), ("Integration", "done")])


@contextlib.contextmanager
def _db(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


class FlowRuleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "f.db"
        self.db = lambda: _db(self.path)
        with self.db() as c:
            factory.init(c)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rounds_names_files_and_similar_comments(self):
        self.assertEqual([factory_flow.loop_value(v) for v in (None, 0, True, "on", 2, 9, -1)], [0, 0, 3, 3, 2, 5, 0])
        self.assertEqual(factory_flow.cap({"loop_rounds": 0}), factory.MAX_ROUNDS)
        self.assertEqual(factory_flow.cap({"loop_rounds": 7}), 5)                       # the hard cap holds even for old rows
        self.assertEqual([factory_flow.ticket_number(v) for v in ("#12", " 7 ", "", None)], [12, 7, 0, 0])
        known = ["src/util.py", "src/app.py", "tests/app.py", "README.md"]
        self.assertEqual(factory_flow.files_named('File "C:\\x\\src\\util.py", line 3\nREADME.md: bad', known), ["src/util.py", "README.md"])
        self.assertEqual(factory_flow.files_named("app.py is wrong", known), [])        # two app.py files: a bare name is ambiguous
        self.assertEqual(factory_flow.files_named("tests/app.py failed", known), ["tests/app.py"])
        self.assertTrue(factory_flow.similar("Rename made to built everywhere", "Please rename made to built everywhere"))
        self.assertFalse(factory_flow.similar("Rename made to built", "Add a trailing newline"))

    def test_specs_and_task_lists_are_checked(self):
        with self.assertRaisesRegex(Exception, "left out Regression test"):
            factory_flow.clean_spec("bug", {"repro": "click", "fix": "guard it"})
        bug = factory_flow.clean_spec("bug", {"repro": "click", "fix": "guard it", "regression_test": "test_click", "done": "- a\n- b"})
        self.assertEqual(bug["done"], ["a", "b"])
        with self.assertRaisesRegex(Exception, "verdict"):
            factory_flow.clean_spec("idea", {"verdict": "maybe", "why": "x"})
        self.assertEqual(factory_flow.clean_spec("idea", {"verdict": "Need info", "why": "x"})["verdict"], "need_info")
        tasks = factory_flow.clean_tasks({"tasks": [{"title": "a", "files": ["x.py", ".env"]}, {"title": "b", "files": ["x.py", "y.py"]}]})
        self.assertEqual([x["files"] for x in tasks], [["x.py"], ["y.py"]])            # secrets dropped, a file in one task only

    def test_routing_marks_only_the_owning_parts(self):
        with self.db() as c:
            tid = factory.add(c, "site", "t", "d")
            parts = [{"title": "Helper", "files": ["util.py"], "who": "tab:main/gemini", "by": "tab:main/gemini", "status": "done"},
                     {"title": "Main", "files": ["app.py"], "who": "cli:codex", "by": "tab:work/claude", "status": "done"},
                     {"title": "Integration", "files": ["app.py", "util.py"], "who": "tab:main/gemini", "status": "done"}]
            c.execute("UPDATE factory_tickets SET mode='crew', parts=? WHERE id=?", (json.dumps(parts), tid))
            owners = factory_flow.route(c, tid, ['The check failed:\n  File "app.py", line 2'])
            got = json.loads(factory.row(c, tid)["parts"])
        self.assertEqual([p.get("status") for p in got], ["done", "redo", "done"])
        self.assertEqual(owners, ["Part 2 Main (Claude chat tab (work), owns app.py)"])   # whoever actually wrote it gets it back

    def test_a_part_has_one_holder_until_its_lock_runs_out(self):
        with self.db() as c:
            tid = factory.add(c, "site", "t", "d")
            factory_flow.take(c, tid, "Part 1", "tab:main/gemini", 60)
            factory_flow.take(c, tid, "Part 1", "tab:main/gemini", 60)                  # the same holder can renew
            with self.assertRaisesRegex(Exception, "two builders never work on the same part"):
                factory_flow.take(c, tid, "Part 1", "cli:claude", 60)
            factory_flow.take(c, tid, "Part 2", "cli:claude", 60)                       # other parts are free
            c.execute("UPDATE factory_locks SET expires=? WHERE part='Part 1'", (time.time() - 1,))
            factory_flow.take(c, tid, "Part 1", "cli:claude", 60)                       # an expired lock can be taken over
            factory.setstate(c, tid, "checking")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM factory_locks").fetchone()[0], 0)   # leaving "building" frees them

    async def test_a_stuck_crew_member_is_released_and_the_next_one_stands_in(self):
        app = {"cfg": {"factory_lock_minutes": 0.002}, "db": self.db}
        with self.db() as c:
            tid = factory.add(c, "site", "t", "d")
            t = factory.row(c, tid)
        seen = []

        async def ask_any(app_, wanted, pool, prompt, tabs):
            seen.append(wanted)
            if wanted == "tab:main/gemini":
                await asyncio.sleep(30)
            return "reply", wanted, ""
        real = factory_crew.ask_any
        factory_crew.ask_any = ask_any
        try:
            text, by, note = await factory_flow.ask_locked(app, t, "Part 1", "tab:main/gemini", ["tab:main/gemini", "cli:gemini"], "p", set())
        finally:
            factory_crew.ask_any = real
        self.assertEqual((text, by, seen), ("reply", "cli:gemini", ["tab:main/gemini", "cli:gemini"]))
        self.assertIn("stood in after Gemini chat tab (main) was stuck", note)
        with self.db() as c:
            self.assertIn("was released", c.execute("SELECT text FROM factory_events WHERE kind='released'").fetchone()[0])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM factory_locks").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
