# Factory crews and the patch lane: web chat tabs and brains (which can't touch files) answer with text, the PC
# writes it only inside the ticket's worktree and only to allowed files, and several AIs split and integrate a ticket.
# The chat tabs are test_brain's fake Chrome profiles (main/gemini, work/claude, work/perplexity) with scripted replies;
# the brains are a fake brains.ask. Nothing real is contacted.

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_factory import FactoryBase  # noqa: E402

import app as pi  # noqa: E402
import coding  # noqa: E402
import factory_crew  # noqa: E402
import factory_patch  # noqa: E402
from factory_pc import FactoryError  # noqa: E402

CHECK = "import app, sys; ok = app.main() == 42; print('main is 42' if ok else 'main is wrong'); sys.exit(0 if ok else 1)"


def files(*pairs):
    return "\n\n".join(f"FILE: {p}\n```python\n{body}\n```\nEND FILE" for p, body in pairs)


class PatchLaneParsing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "wt"
        (self.root / "pkg").mkdir(parents=True)
        (self.root / "pkg" / "a.py").write_text("x = 1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_whole_files_and_diffs_are_understood(self):
        got = factory_patch.parse("Here you go.\n\n**FILE: pkg/a.py**\n```python\nx = 2\n```\nEND FILE\nThanks!")
        self.assertEqual(got, {"kind": "files", "files": {"pkg/a.py": "x = 2\n"}})
        got = factory_patch.parse("FILE: b.py\nprint(1)\nEND FILE")                      # no fence is fine with END FILE
        self.assertEqual(got["files"], {"b.py": "print(1)\n"})
        self.assertIsNone(factory_patch.parse("FILE: b.py\nprint(1)\nand then some chat"))  # can't tell where it ends
        self.assertEqual(factory_patch.parse("```diff\n--- a/pkg/a.py\n+++ b/pkg/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 3\n```")["kind"], "diff")
        self.assertIsNone(factory_patch.parse("Sure! I changed x to 2 in a.py."))
        self.assertTrue(factory_patch.nothing_to_change("NO CHANGES"))

    def test_paths_that_escape_or_touch_secrets_are_refused(self):
        allowed = {"pkg/a.py", "new.py"}
        for bad in ("../outside.py", "pkg/../../x.py", "/etc/passwd", "C:/Windows/x.py", "~/x.py", ".env", "config/.env.local", "secrets/key.txt",
                    "data/big.csv", "node_modules/x.js", "my_token.txt", "store.db"):
            with self.assertRaises(FactoryError, msg=bad):
                factory_patch.check_path(self.root, bad, allowed)
        with self.assertRaises(FactoryError):
            factory_patch.check_path(self.root, "pkg/other.py", allowed)                 # inside the repo but not on the list
        self.assertEqual(factory_patch.check_path(self.root, "./pkg\\a.py", allowed)[0], "pkg/a.py")

    def test_symlinks_are_refused(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        try:
            os.symlink(outside, self.root / "link", target_is_directory=True)
        except (OSError, NotImplementedError):                                          # Windows without developer mode: pretend
            (self.root / "link").mkdir()
            real = Path.is_symlink
            Path.is_symlink = lambda p: p.name == "link" or real(p)
            self.addCleanup(setattr, Path, "is_symlink", real)
        with self.assertRaises(FactoryError) as e:
            factory_patch.check_path(self.root, "link/x.py", {"link/x.py"})
        self.assertIn("symlink", str(e.exception))


class CrewTests(FactoryBase):
    async def asyncSetUp(self):
        pi.CFG["factory_poll"] = 0.05
        await super().asyncSetUp()
        (self.repo / "app.py").write_text("def main():\n    return 0\n")
        (self.repo / "util.py").write_text("")
        (self.repo / ".env").write_text("SECRET=nope\n")
        self.git("add", "app.py", "util.py"); self.git("commit", "-qm", "app")
        cfg = json.loads(coding.CONFIG.read_text())
        cfg["commands"]["site"] = {"Main check": [sys.executable, "-c", CHECK]}
        coding.CONFIG.write_text(json.dumps(cfg))
        self.pctasks_off()
        self.prompts = {"gemini": [], "claude": [], "perplexity": []}
        self.script = {}
        for prof in (self.a, self.b):
            self.scripted(prof)

    def pctasks_off(self):
        import pctasks
        pctasks.TASKS_FILE.write_text("[]")                                             # no default test: just the picked check

    def scripted(self, prof):
        async def write(tab, prompt):
            name = next(k for k, v in prof.tabs.items() if v is tab)
            self.prompts[name].append(prompt)
            tab["busy"] = True; tab["replies"].append("")
            await asyncio.sleep(0.05)
            tab["replies"][-1] = self.script[name](prompt, len(self.prompts[name]))
            await asyncio.sleep(0.05)
            tab["busy"] = False
        prof.write = write

    async def crew(self, settings):
        st, out = await self.call("POST", "/api/factory/crew", {"repo": "site", "settings": settings})
        self.assertEqual(st, 200, out)

    async def test_a_crew_plans_splits_builds_in_parallel_integrates_and_a_different_ai_reviews(self):
        await self.crew({"mode": "crew", "members": ["tab:main/gemini", "cli:codex", "tab:work/claude"], "planner": "tab:main/gemini", "integrator": "tab:main/gemini"})
        good_plan = {"summary": "helper plus caller", "parts": [{"title": "Helper", "files": ["util.py"], "interfaces": "util.answer() returns 42"},
                                                               {"title": "Main", "files": ["app.py"], "interfaces": "main() returns util.answer()"}]}
        overlap = {"summary": "x", "parts": [{"title": "A", "files": ["util.py", "app.py"]}, {"title": "B", "files": ["app.py"]}]}

        def gemini(p, n):
            if "You are the planner" in p:
                return json.dumps(good_plan if "refused" in p else overlap)              # first split claims app.py twice
            if "YOUR part is: Helper" in p:
                return "Writing the helper.\n\n" + files(("util.py", "def answer():\n    return 42"))
            if "You are the integrator" in p:
                return "NO CHANGES"
            return "?"

        def claude(p, n):
            if "couldn't be used" in p:
                return files(("app.py", "import util\n\n\ndef main():\n    return util.answer()"))
            return "Sure! Just make main call util.answer(), that's all."              # wrong shape the first time

        self.script = {"gemini": gemini, "claude": claude, "perplexity": lambda p, n: json.dumps({"verdict": "pass", "notes": ["Parts fit"]})}
        tid = await self.ticket(title="Main returns the answer", check="cmd:Main check", done="main() returns 42 by asking util.answer().")
        t = await self.settle(tid)
        self.assertEqual(t["state"], "ready", t)
        kinds = [(e["kind"], e["text"]) for e in t["events"]]
        text = "\n".join(x for _, x in kinds)
        self.assertIn("both claim app.py", text)                                         # the overlapping split was refused, then fixed
        self.assertIn('Part 1 "Helper" (util.py) goes to Gemini chat tab (main)', text)
        self.assertIn('Part 2 "Main" (app.py) goes to Codex (subscription)', text)
        self.assertIn("done by Claude chat tab (work) instead of Codex (subscription) (Codex (subscription) out of usage until 2999-01-01)", text)
        self.assertIn("refused: it wasn't in the format asked for. Asked to resend once", text)   # the malformed reply got one retry
        self.assertIn("All parts handed to Gemini chat tab (main)", text)
        parts = t["parts"]
        self.assertEqual([(p["title"], p["by"], p["status"]) for p in parts],
                         [("Helper", "tab:main/gemini", "done"), ("Main", "tab:work/claude", "done"), ("Integration", "tab:main/gemini", "done")])
        self.assertIn("The plan:", self.prompts["gemini"][-1])
        main_prompt = next(p for p in self.prompts["claude"] if "YOUR part is: Main" in p)
        self.assertIn("util.answer() returns 42", main_prompt)                           # each member sees the others' plan
        self.assertNotIn("SECRET", "".join(sum(self.prompts.values(), [])))               # .env never shown
        self.assertEqual(t["reviewer"], "Perplexity chat tab (work)")                    # not Gemini or Claude: they built it
        self.assertEqual([(c["label"], c["ok"]) for c in t["checks"]], [("Main check", True)])
        self.assertEqual((self.repo / "app.py").read_text(), "def main():\n    return 0\n")  # main checkout untouched until merge
        _, first = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {})
        st, out = await self.call("POST", f"/api/factory/tickets/{tid}/merge", {"confirm": first["confirm"]})
        self.assertEqual(st, 200, out)
        self.assertIn("util.answer()", (self.repo / "app.py").read_text())

    async def test_pair_writes_reviews_inline_and_fixes(self):
        await self.crew({"mode": "pair", "members": ["tab:main/gemini", "tab:work/claude"]})
        self.script = {
            "gemini": lambda p, n: files(("app.py", "def main():\n    return 42" if "asks for these fixes" in p else "def main():\n    return 41")),
            "claude": lambda p, n: json.dumps({"ok": False, "fixes": ["main must return 42, not 41"]}) if n == 1 else json.dumps({"ok": True, "fixes": []}),
            "perplexity": lambda p, n: json.dumps({"verdict": "pass", "notes": []})}
        st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": "Answer 42", "done_looks": "main() returns 42", "check": "cmd:Main check", "files": "app.py"})
        self.assertEqual(st, 200, out)
        t = await self.settle(out["ticket"]["id"])
        self.assertEqual(t["state"], "ready", t)
        self.assertEqual([p["title"] for p in t["parts"]], ["Round 1: writes", "Round 1: reviews", "Round 2: writes", "Round 2: reviews"])
        self.assertIn("main must return 42", self.prompts["gemini"][1])                   # B's fix reached A
        text = "\n".join(e["text"] for e in t["events"])
        self.assertIn("1 fix(es) for Gemini chat tab (main)", text); self.assertIn("reviewed it: looks right", text)
        self.assertEqual(t["files"], ["app.py"])

    async def test_a_reply_that_reaches_outside_its_files_is_refused_and_nothing_is_written(self):
        await self.crew({"mode": "solo", "builder": "tab:main/gemini"})
        # each try's reply differs a little: the hub ignores a reply that's identical to the one already in the tab
        self.script = {"gemini": lambda p, n: files(("../escaped.py", f"boom {n}"), ("app.py", "def main():\n    return 42")),
                       "claude": lambda p, n: "", "perplexity": lambda p, n: ""}
        st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": "Escape", "done_looks": "main() returns 42", "files": ["app.py"]})
        t = await self.settle(out["ticket"]["id"])
        self.assertEqual(t["state"], "failed", t)
        self.assertIn("steps outside the repo", "\n".join(e["text"] for e in t["events"]))
        self.assertEqual(len(self.prompts["gemini"]), 2)                                  # one resend, then it stops
        wt = Path(self.tmp.name) / "wt"
        self.assertFalse(list(Path(self.tmp.name).rglob("escaped.py")))
        self.assertFalse(any("return 42" in f.read_text() for f in wt.rglob("app.py")))  # all-or-nothing: the good file wasn't written either

    async def test_crew_settings_and_file_lists_are_checked(self):
        for bad in ({"mode": "pair", "members": ["tab:main/gemini"]}, {"mode": "crew", "members": ["agent:claude", "cli:gemini"]},
                    {"mode": "solo", "builder": "rm -rf /"}, {"mode": "party"}):
            st, _ = await self.call("POST", "/api/factory/crew", {"repo": "site", "settings": bad})
            self.assertEqual(st, 400, bad)
        for bad in ("../x.py", ".env", "/abs.py", "data/x.csv"):
            st, out = await self.call("POST", "/api/factory/tickets", {"repo": "site", "title": "x", "done_looks": "y", "files": bad})
            self.assertEqual(st, 400, bad)
        _, out = await self.call("GET", "/api/factory/crew?repo=site")
        by = {c["who"]: c for c in out["choices"]}
        self.assertEqual(out["settings"]["mode"], "solo")
        self.assertIn("tab:work/perplexity", by); self.assertEqual(by["cli:codex"]["why_not"], "out of usage until 2999-01-01")


class CrewRuleTests(unittest.TestCase):
    def test_plans_with_overlaps_or_off_list_files_are_refused(self):
        ok = json.dumps({"parts": [{"title": "a", "files": ["x.py"]}, {"title": "b", "files": ["y.py"]}]})
        self.assertEqual(len(factory_crew.check_plan(ok, 2, 4, [])["parts"]), 2)
        with self.assertRaisesRegex(Exception, "both claim x.py"):
            factory_crew.check_plan(json.dumps({"parts": [{"title": "a", "files": ["x.py"]}, {"title": "b", "files": ["./x.py"]}]}), 2, 4, [])
        with self.assertRaisesRegex(Exception, "isn't on the ticket's list"):
            factory_crew.check_plan(ok, 2, 4, ["x.py"])
        with self.assertRaisesRegex(Exception, "1 to 1"):
            factory_crew.check_plan(ok, 1, 1, [])
        self.assertEqual((factory_crew.family("tab:main/gemini"), factory_crew.family("tab:work/chatgpt"), factory_crew.family("cli:codex")), ("gemini", "openai", "openai"))


if __name__ == "__main__":
    unittest.main()
