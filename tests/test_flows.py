# Redesign tests: research flows (review once, then run the fixed steps and stop), the plain summary,
# simpler wording, team on/off, the planner (deadlines, tasks, home, search, recap) and Coding on the PC.
# Chat tabs are fake Chrome profiles; the subscription brain and the Pi model are stand-ins. Nothing real is contacted.

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402  (sets up a fake hub with tabs main/gemini, work/claude, work/perplexity)

import app as pi  # noqa: E402
import brain  # noqa: E402
import brains  # noqa: E402
import coding  # noqa: E402
import flows  # noqa: E402

DIGEST = {"summary": "Sleep helps memory.", "agree": ["Sleep consolidates memory"], "disagree": ["How many hours are needed"], "unknown": [],
          "terms": [{"word": "consolidates", "meaning": "makes a memory stable"}, {"word": "", "meaning": "dropped"}]}


class FlowBase(Base):
    async def asyncSetUp(self):
        pi.CFG["flow_tick"] = 0.05
        await super().asyncSetUp()
        self.asked, self.claude_ok = [], True

        async def fake_cli(key, prompt, timeout=420):          # the subscription brain on the PC
            self.asked.append((key, prompt))
            if not self.claude_ok:
                raise brains.BrainError("Claude isn't signed in on the PC.")
            return json.dumps(DIGEST) if "high-school student read answers" in prompt else "Simple words: " + prompt[-30:]

        async def fake_pi(app, cfg, system, user, as_json=False, images=None, **kw):      # the small model on the Pi
            self.asked.append(("local", system))
            return {**DIGEST, "summary": "From the Pi."} if as_json else "Pi says it simply, in plain everyday words."
        self._ask, brains.ask = brains.ask, fake_cli
        brain.organizer = fake_pi
        self.g = await self.member("Sleep", "Gemini", target="main/gemini", role="researcher", orders="Cite sources.")
        self.c = await self.member("Sleep", "Claude", target="work/claude", role="auditor", orders="Be strict.")

    async def asyncTearDown(self):
        brains.ask = self._ask
        await super().asyncTearDown()

    async def flow(self, fid):
        return (await self.call("GET", f"/api/flows/{fid}"))[1]["flow"]

    async def finished(self, fid, summary=True):
        async def check():
            f = await self.flow(fid)
            return f if f["status"] in ("done", "failed", "stopped") and (not summary or f["digest_state"] in ("done", "failed")) else None
        return await self.until(check, tries=400)


class FlowTests(FlowBase):
    async def test_frenemies_subscription_brains_argue_it_out_with_no_chat_tabs(self):
        cl = await self.member("Rivals", "Claude Code", kind="brain", target="cli:claude", orders="Cite sources.")
        cx = await self.member("Rivals", "Codex", kind="brain", target="cli:codex")
        st, out = await self.call("POST", "/api/team", {"project": "Rivals", "name": "Bad", "kind": "brain", "target": "cli:nope"})
        self.assertNotEqual(st, 200)                                                               # only the real subscription brains
        self.assertEqual(flows.recommend("Nuclear vs solar: which is better?", 2)[0], "debate")
        _, out = await self.call("POST", "/api/flows", {"project": "Rivals", "question": "Is nuclear better than solar?", "kind": "debate", "picks": {"first": cl}})
        fid = out["flow"]["id"]
        self.assertEqual([(s["label"], s["names"]) for s in out["flow"]["steps"]],
                         [("Answers", ["Claude Code"]), ("Challenges it", ["Codex"]), ("Replies", ["Claude Code"]), ("Verdict", ["Codex"])])
        self.asked.clear()
        await self.call("POST", f"/api/flows/{fid}/go", {})
        f = await self.finished(fid)
        # the stand-in challenger names no flaws, so it is pushed back once (anti-sycophancy), then the debate goes on
        self.assertEqual([(r["step"], r["name"], r["status"]) for r in f["replies"]],
                         [(0, "Claude Code", "done"), (1, "Codex", "redo"), (1, "Codex", "done"), (2, "Claude Code", "done"), (3, "Codex", "done")])
        turns = [(k, p) for k, p in self.asked if "high-school student read answers" not in p]
        self.assertEqual([k for k, _ in turns], ["claude", "codex", "codex", "claude", "codex"])   # they took turns, in order
        self.assertTrue(turns[0][1].startswith("Cite sources.") and turns[0][1].endswith("Is nuclear better than solar?"))
        self.assertIn("You are debating a rival AI", turns[1][1])
        self.assertIn("mostly agreed with it", turns[2][1])
        self.assertIn("--- Claude Code (Answers) ---", turns[4][1]); self.assertIn("--- Codex (Challenges it) ---", turns[4][1])  # the verdict sees the whole debate
        self.assertEqual(self.a.sent + self.b.sent, [])                                            # no chat tab was touched
        self.assertEqual(f["digest_state"], "done")

    async def test_a_brain_that_fails_is_reported_and_the_flow_stops(self):
        cl = await self.member("Rivals", "Claude Code", kind="brain", target="cli:claude")
        await self.member("Rivals", "Codex", kind="brain", target="cli:codex")
        self.claude_ok = False
        _, out = await self.call("POST", "/api/flows", {"project": "Rivals", "question": "Pros and cons of homework?", "kind": "debate", "picks": {"first": cl}})
        await self.call("POST", f"/api/flows/{out['flow']['id']}/go", {})
        f = await self.finished(out["flow"]["id"], summary=False)
        self.assertEqual(f["status"], "failed"); self.assertEqual(len(f["replies"]), 1)
        self.assertIn("signed in", f["replies"][0]["error"])

    async def test_a_mixed_team_of_a_chat_tab_and_a_brain_both_answer(self):
        await self.member("Sleep", "Codex", kind="brain", target="cli:codex")
        _, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "How does sleep affect memory?", "kind": "everyone"})
        await self.call("POST", f"/api/flows/{out['flow']['id']}/go", {})
        f = await self.finished(out["flow"]["id"])
        self.assertEqual(sorted((r["name"], r["status"]) for r in f["replies"]), [("Claude", "done"), ("Codex", "done"), ("Gemini", "done")])

    def test_a_flow_is_suggested_from_the_question(self):
        self.assertEqual(flows.recommend("Is it true that naps help memory? Fact-check this", 2)[0], "audit")
        self.assertEqual(flows.recommend("Write a plan for my science fair project", 3)[0], "boss")
        self.assertEqual(flows.recommend("Improve this step by step", 2)[0], "chain")
        self.assertEqual(flows.recommend("How does sleep affect memory?", 2)[0], "everyone")
        kind, why = flows.recommend("Fact-check this", 1)
        self.assertEqual(kind, "everyone"); self.assertIn("one teammate", why)

    async def test_nothing_is_sent_until_go_then_everyone_answers_and_it_is_summarized(self):
        st, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "How does sleep affect memory?", "kind": "everyone", "rules": "Under 200 words."})
        self.assertEqual(st, 200, out)
        fid, first = out["flow"]["id"], {p["name"]: p["text"] for p in out["preview"]}
        self.assertEqual(out["flow"]["status"], "review")
        self.assertEqual(first["Gemini"], "Cite sources.\n\nUnder 200 words.\n\nHow does sleep affect memory?")      # its rules + the flow's rules + the question
        await asyncio.sleep(0.3)
        self.assertEqual(self.a.sent + self.b.sent, [])                                                                  # reviewing sends nothing
        st, _ = await self.call("POST", f"/api/flows/{fid}/go", {})
        self.assertEqual(st, 200)
        f = await self.finished(fid)                                                                                     # nobody polls the hub state here: it moves by itself
        self.assertEqual((f["status"], len(f["replies"]), {r["status"] for r in f["replies"]}), ("done", 2, {"done"}))
        self.assertEqual(self.a.sent[0][1], first["Gemini"]); self.assertEqual(self.b.sent[0][1], first["Claude"])      # exactly what was shown
        self.assertEqual((f["digest_state"], f["digest_by"], f["digest"]["agree"]), ("done", "Claude", ["Sleep consolidates memory"]))
        self.assertEqual(f["digest"]["terms"], [{"word": "consolidates", "meaning": "makes a memory stable"}])          # the blank term was dropped
        st, _ = await self.call("POST", f"/api/flows/{fid}/go", {})
        self.assertNotEqual(st, 200)                                                                                     # it can't be started twice
        _, lst = await self.call("GET", "/api/flows?project=Sleep")
        self.assertEqual((lst["flows"][0]["id"], lst["active"], lst["rules"]["everyone"]), (fid, 2, "Under 200 words."))

    async def test_audit_gives_the_answer_to_the_auditor_and_stops_after_the_last_step(self):
        _, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "Do naps help?", "kind": "audit", "picks": {"first": self.g}})
        fid = out["flow"]["id"]
        self.assertEqual([(s["label"], s["names"]) for s in out["flow"]["steps"]], [("Answers", ["Gemini"]), ("Checks the answer", ["Claude"])])
        await self.call("POST", f"/api/flows/{fid}/go", {})
        f = await self.finished(fid)
        self.assertEqual([(r["step"], r["name"], r["status"]) for r in f["replies"]], [(0, "Gemini", "done"), (1, "Claude", "done")])
        audit = self.b.sent[0][1]
        self.assertTrue(audit.startswith("Be strict.\n\nAudit the answer below."))                # the auditor's own rules, then the step's instruction
        self.assertIn("The original question was: Do naps help?", audit)
        self.assertTrue(audit.endswith(f["replies"][0]["text"]))                                   # ...then Gemini's answer
        sent = len(self.a.sent) + len(self.b.sent)
        await asyncio.sleep(0.6)
        self.assertEqual(len(self.a.sent) + len(self.b.sent), sent)                               # finished means finished: nothing more goes out

    async def test_stop_ends_it_before_the_next_step(self):
        self.a.write_steps, self.a.step = 12, 0.05                                                 # Gemini takes a while
        _, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "Do naps help?", "kind": "chain"})
        fid = out["flow"]["id"]
        await self.call("POST", f"/api/flows/{fid}/go", {})
        await self.call("POST", f"/api/flows/{fid}/stop", {})
        await asyncio.sleep(1.2)
        f = await self.flow(fid)
        self.assertEqual((f["status"], self.b.sent), ("stopped", []))                              # Claude was never asked

    async def test_a_switched_off_teammate_is_skipped_and_two_step_flows_need_two(self):
        await self.call("POST", f"/api/team/{self.c}/toggle", {})
        _, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "q?", "kind": "everyone"})
        self.assertEqual([p["name"] for p in out["preview"]], ["Gemini"])
        st, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "q?", "kind": "audit"})
        self.assertNotEqual(st, 200); self.assertIn("at least 2 teammates", out["error"])
        st, out = await self.call("POST", "/api/flows", {"project": "Nobody", "question": "q?", "kind": "everyone"})
        self.assertIn("Add a teammate", out["error"])
        st, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "  ", "kind": "everyone"})
        self.assertIn("Type your question", out["error"])

    async def test_custom_steps_and_a_summary_from_the_pi_when_claude_cant(self):
        self.claude_ok = False
        _, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "q?", "kind": "custom",
                                                        "steps": [{"members": [self.c]}, {"members": [self.g], "instruction": "Shorten it."}]})
        fid = out["flow"]["id"]
        await self.call("POST", f"/api/flows/{fid}/go", {})
        f = await self.finished(fid)
        self.assertEqual([r["name"] for r in f["replies"]], ["Claude", "Gemini"])
        self.assertIn("Shorten it.", self.a.sent[0][1])
        self.assertEqual((f["digest_state"], f["digest_by"], f["digest"]["summary"]), ("done", "This Pi", "From the Pi."))

    async def test_a_teammate_can_write_the_summary(self):
        _, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "q?", "kind": "everyone"})
        fid = out["flow"]["id"]
        await self.call("POST", f"/api/flows/{fid}/go", {})
        await self.finished(fid)
        self.b.tabs["claude"]["replies"] = []
        async def json_reply(tab, prompt):                                                         # this chat answers with the summary JSON
            tab["busy"] = True; await asyncio.sleep(0.1); tab["replies"].append(json.dumps({**DIGEST, "summary": "Claude tab wrote this."})); tab["busy"] = False
        self.b.write = json_reply
        await self.call("POST", f"/api/flows/{fid}/digest", {"engine": f"member:{self.c}"})
        async def check():
            f = await self.flow(fid)
            return f if f["digest_by"] == "Claude" and f["digest"]["summary"] == "Claude tab wrote this." else None
        f = await self.until(check, tries=400)
        self.assertEqual(len(f["replies"]), 2)                                                     # the summary request isn't listed as an answer

    async def test_explain_simpler_is_remembered(self):
        st, out = await self.call("POST", "/api/explain", {"text": "Hippocampal replay consolidates declarative memory during slow-wave sleep."})
        self.assertEqual(st, 200, out); self.assertTrue(out["text"].startswith("Simple words"))
        n = len(self.asked)
        _, again = await self.call("POST", "/api/explain", {"text": "Hippocampal replay consolidates declarative memory during slow-wave sleep."})
        self.assertEqual((again["text"], len(self.asked)), (out["text"], n))                       # no second call to a brain


class PlannerTests(FlowBase):
    async def test_deadlines_tasks_home_search_and_recap(self):
        await self.call("POST", "/api/projects", {"name": "Biology", "kind": "school"})
        st, out = await self.call("POST", "/api/deadlines", {"project": "Biology", "title": "Krebs cycle quiz", "due": time.time() + 86400, "kind": "exam"})
        self.assertEqual(st, 200, out)
        await self.call("POST", "/api/deadlines", {"project": "Biology", "title": "Lab report", "due": time.time() - 3600})
        await self.call("POST", "/api/deadlines", {"project": "Biology", "title": "Far away", "due": time.time() + 30 * 86400})
        st, bad = await self.call("POST", "/api/deadlines", {"project": "Biology", "title": "", "due": 1})
        self.assertNotEqual(st, 200)
        _, d = await self.call("GET", "/api/deadlines?project=Biology")
        self.assertEqual([(x["title"], x["late"]) for x in d["deadlines"]], [("Lab report", True), ("Krebs cycle quiz", False), ("Far away", False)])
        _, cards = await self.call("GET", "/api/project-cards?kind=school")
        self.assertEqual((cards["projects"][0]["name"], cards["projects"][0]["next"]["title"], cards["projects"][0]["due"]), ("Biology", "Lab report", 3))

        _, t = await self.call("POST", "/api/tasks", {"title": "Email the venue"})
        await self.call("POST", f"/api/tasks/{t['id']}/move", {"col": "now"})
        _, flow = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "How does sleep affect memory?", "kind": "everyone"})
        _, now = await self.call("GET", "/api/now")
        self.assertEqual([x["title"] for x in now["deadlines"]], ["Lab report", "Krebs cycle quiz"])           # only what's due within 3 days
        self.assertEqual(([x["title"] for x in now["tasks"]], [(f["status"], f["project"]) for f in now["flows"]]), (["Email the venue"], [("review", "Sleep")]))

        await self.call("POST", "/api/notes", {"project": "Biology", "text": "Mitochondria make ATP in the Krebs cycle"})
        _, s = await self.call("GET", "/api/search?q=krebs")
        self.assertEqual({(x["type"], x["go"]) for x in s["results"]}, {("Deadline", "school/Biology/due"), ("Note", "school/Biology/notes")})
        _, s = await self.call("GET", "/api/search?q=sleep")
        self.assertEqual(s["results"][0]["go"], f"research/Sleep/ask/{flow['flow']['id']}")

        await self.call("POST", f"/api/deadlines/{d['deadlines'][0]['id']}/done", {})
        await self.call("POST", f"/api/tasks/{t['id']}/move", {"col": "done"})
        _, r = await self.call("GET", "/api/recap")
        self.assertIn("You finished 1 deadline.", r["lines"]); self.assertIn("Office: 1 task done.", r["lines"])
        self.assertEqual([x["title"] for x in r["ahead"]], ["Krebs cycle quiz"])
        _, board = await self.call("GET", "/api/tasks")
        self.assertEqual((board["board"]["now"], len(board["board"]["done"])), ([], 1))


class HabitTests(FlowBase):
    async def test_ticking_a_habit_builds_a_streak_and_today_unticked_does_not_break_it(self):
        import datetime
        today = datetime.date(2026, 11, 20)
        day = lambda back: (today - datetime.timedelta(days=back)).isoformat()  # noqa: E731
        st, bad = await self.call("POST", "/api/habits", {"title": "  "})
        self.assertNotEqual(st, 200)
        _, h = await self.call("POST", "/api/habits", {"title": "Read 20 minutes"})
        for back in (1, 2, 4):
            await self.call("POST", f"/api/habits/{h['id']}/toggle", {"day": day(back)})
        _, out = await self.call("GET", f"/api/habits?day={day(0)}")
        self.assertEqual((out["habits"][0]["done"], out["habits"][0]["streak"], out["habits"][0]["week"]), (False, 2, [False, False, True, False, True, True, False]))
        _, t = await self.call("POST", f"/api/habits/{h['id']}/toggle", {"day": day(0)})
        self.assertTrue(t["done"])
        _, out = await self.call("GET", f"/api/habits?day={day(0)}")
        self.assertEqual((out["habits"][0]["done"], out["habits"][0]["streak"]), (True, 3))
        _, t = await self.call("POST", f"/api/habits/{h['id']}/toggle", {"day": day(0)})                    # a second tap un-ticks it
        self.assertFalse(t["done"])
        st, bad = await self.call("POST", f"/api/habits/{h['id']}/toggle", {"day": "soon"})
        self.assertNotEqual(st, 200)
        await self.call("POST", f"/api/habits/{h['id']}/delete", {})
        _, out = await self.call("GET", f"/api/habits?day={day(0)}")
        self.assertEqual(out["habits"], [])


class CodingTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repo = Path(self.tmp.name) / "site"
        self.repo.mkdir()
        git = lambda *a: subprocess.run(["git", *a], cwd=self.repo, capture_output=True, check=True)
        git("init", "-q"); git("config", "user.email", "t@example.com"); git("config", "user.name", "T")
        (self.repo / "a.txt").write_text("one"); git("add", "."); git("commit", "-qm", "first commit")
        (self.repo / "b.txt").write_text("new")
        self._cfg, self._agents, self._log = coding.CONFIG, coding.AGENTS, coding.LOG
        coding.CONFIG, coding.LOG = Path(self.tmp.name) / "repos.json", Path(self.tmp.name) / "code_runs.jsonl"
        coding.CONFIG.write_text(json.dumps({"roots": [], "repos": [{"name": "site", "path": str(self.repo)}],
                                             "commands": {"site": {"Hello": [sys.executable, "-c", "print('hello from the repo')"]}}}))
        coding.AGENTS = {"claude": {"name": "Fake agent", "exe": sys.executable, "args": ["-c", "import sys, pathlib; t = sys.stdin.read(); pathlib.Path('done.txt').write_text(t); print('did: ' + t)"]}}
        coding.runs.clear()

    async def asyncTearDown(self):
        coding.CONFIG, coding.AGENTS, coding.LOG = self._cfg, self._agents, self._log
        await super().asyncTearDown()

    async def settled(self, rid):
        async def check():
            _, out = await self.call("GET", "/api/code/runs?repo=site")
            r = next(x for x in out["runs"] if x["id"] == rid)
            return r if r["status"] != "running" else None
        return await self.until(check, tries=400)

    async def test_repos_changes_allowed_commands_and_the_agent(self):
        st, out = await self.call("GET", "/api/code/repos")                                       # the Pi passes it on to the PC
        self.assertEqual(st, 200, out)
        card = out["repos"][0]
        self.assertEqual((card["name"], card["last"], card["changed"], out["agents"]), ("site", "first commit", 1, [{"id": "claude", "name": "Fake agent"}]))
        _, ch = await self.call("GET", "/api/code/repos/site/changes")
        self.assertEqual((ch["commits"][0]["subject"], ch["uncommitted"]), ("first commit", ["?? b.txt"]))
        _, d = await self.call("GET", f"/api/code/repos/site/diff?commit={ch['commits'][0]['hash']}")       # tap a commit: what it changed
        self.assertIn("first commit", d["diff"]); self.assertIn("+++ b/a.txt", d["diff"]); self.assertIn("+one", d["diff"]); self.assertFalse(d["cut"])
        (self.repo / "a.txt").write_text("two")
        _, d = await self.call("GET", "/api/code/repos/site/diff")                                          # no commit: what isn't committed yet
        self.assertIn("-one", d["diff"]); self.assertIn("+two", d["diff"])
        (self.repo / "a.txt").write_text("one")
        st, bad = await self.call("GET", "/api/code/repos/site/diff?commit=--output%3Dx")
        self.assertNotEqual(st, 200)
        _, cmds = await self.call("GET", "/api/code/repos/site/commands")
        self.assertEqual([c["label"] for c in cmds["commands"]], ["Status", "Fetch", "Pull", "Hello"])
        st, out = await self.call("POST", "/api/code/repos/site/run", {"command": "rm -rf /"})
        self.assertNotEqual(st, 200); self.assertIn("isn't on the allowed list", out["error"])       # only listed commands, never free text
        st, run = await self.call("POST", "/api/code/repos/site/run", {"command": "Hello"})
        self.assertEqual(st, 200, run)
        self.assertEqual(((await self.settled(run["id"]))["output"]), "hello from the repo")
        st, out = await self.call("POST", "/api/code/repos/site/agent", {"task": "  "})
        self.assertNotEqual(st, 200)
        st, run = await self.call("POST", "/api/code/repos/site/agent", {"task": "Add a done file", "agent": "claude"})
        self.assertEqual(st, 200, run)
        r = await self.settled(run["id"])
        self.assertEqual((r["status"], r["output"], r["kind"], r["task"]), ("done", "did: Add a done file", "agent", "Add a done file"))
        self.assertEqual((self.repo / "done.txt").read_text(), "Add a done file")                    # it worked inside the repo
        self.assertIn('"task": "Add a done file"', coding.LOG.read_text())                           # and it was logged
        st, _ = await self.call("GET", "/api/code/repos/nope/changes")
        self.assertNotEqual(st, 200)


if __name__ == "__main__":
    unittest.main()
