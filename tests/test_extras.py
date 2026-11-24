# Extras: the repo library and its Word doc, research goals, competitions, and the AI usage count.
# The PC hub, GitHub and the AIs here are stand-ins. Nothing real is contacted.

import io
import json
import sys
import time
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import extras  # noqa: E402
import hub  # noqa: E402


class ExtrasTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.calls, self.pc_on, self.plan = [], True, '["What does the data show?", "Is the effect real?", "What should change?"]'

        async def fake_hub(app, method, path, body=None, timeout=45):
            if not self.pc_on:
                raise pi.AppError("Can't reach the hub on your PC (ClientConnectorError). Is the PC on and is this Pi on Tailscale?")
            self.calls.append((path, body))
            if path.startswith("/api/github/repo"):
                if "nope/nothing" in path:
                    raise pi.AppError("GitHub has no public repo with that name")
                return {"full_name": "processing/p5.js", "html_url": "https://github.com/processing/p5.js", "description": "A JS library for creative coding", "stargazers_count": 21000, "language": "JavaScript", "topics": ["art", "canvas"]}
            if path == "/api/brains/ask":
                return {"text": self.plan if "JSON list" in body["prompt"] else "- A light show\n- A sketchbook"}
            if path == "/api/brains/usage":
                return {"brains": [{"id": "cli:claude", "name": "Claude", "today": 2, "week": 9, "last": time.time(), "limit_at": None, "limit_says": "", "last_problem": ""}], "chats": ["gemini"]}
            return {}
        self.real_hub, pi.hub = pi.hub, fake_hub

    async def asyncTearDown(self):
        pi.hub = self.real_hub
        await super().asyncTearDown()

    async def test_repo_library_grows_a_word_doc(self):
        st, out = await self.call("POST", "/api/repos", {"repo": "https://github.com/processing/p5.js/tree/main/src"})
        self.assertEqual((st, out["repos"][0]["full_name"], out["repos"][0]["stars"]), (200, "processing/p5.js", 21000))
        self.assertEqual(self.calls[-1][0], "/api/github/repo?name=processing/p5.js")           # only the repo's name leaves the Pi
        st, dup = await self.call("POST", "/api/repos", {"repo": "processing/p5.js"})
        self.assertEqual(st, 502); self.assertIn("already in your library", dup["error"])
        for bad in ("not a repo", "https://example.com/a/b", ""):
            st, out = await self.call("POST", "/api/repos", {"repo": bad})
            self.assertEqual(st, 502, bad)
        st, out = await self.call("POST", "/api/repos", {"repo": "nope/nothing"})
        self.assertEqual(st, 502)
        rid = (await self.call("GET", "/api/repos"))[1]["repos"][0]["id"]
        await self.call("POST", f"/api/repos/{rid}/note", {"why": "Generative art for the Pi screen"})
        st, out = await self.call("POST", f"/api/repos/{rid}/ideas", {})
        self.assertEqual(out["repos"][0]["ideas"], "- A light show\n- A sketchbook")
        doc = Path(pi.CFG["brain_dir"]) / "Repo library.docx"
        with zipfile.ZipFile(doc) as z:                                                       # a real Word file on disk, kept up to date
            xml = z.read("word/document.xml").decode("utf-8")
            self.assertIn("[Content_Types].xml", z.namelist())
        for words in ("processing/p5.js", "Generative art for the Pi screen", "A light show", "21,000 stars"):
            self.assertIn(words, xml)
        async with self.http.get(self.base + "/api/repos/doc") as r:
            self.assertEqual(r.status, 200); self.assertIn("wordprocessingml", r.headers["Content-Type"])
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(await r.read())))
        self.pc_on = False                                                                     # PC off: the name is still kept
        st, out = await self.call("POST", "/api/repos", {"repo": "torvalds/linux"})
        self.assertEqual((st, out["repos"][0]["full_name"], out["repos"][0]["about"]), (200, "torvalds/linux", ""))
        st, out = await self.call("POST", f"/api/repos/{rid}/delete", {})
        self.assertEqual([r["full_name"] for r in out["repos"]], ["torvalds/linux"])

    async def test_a_goal_is_steps_you_run_one_at_a_time(self):
        await self.call("POST", "/api/projects", {"name": "Deform", "kind": "research"})
        st, out = await self.call("POST", "/api/goals/plan", {"project": "Deform", "goal": "Decide if dose conditioning helps"})
        self.assertEqual([s["q"] for s in out["steps"]], ["What does the data show?", "Is the effect real?", "What should change?"])
        self.plan = "I can't plan that."
        st, bad = await self.call("POST", "/api/goals/plan", {"project": "Deform", "goal": "x"})
        self.assertEqual(st, 502)
        st, bad = await self.call("POST", "/api/goals", {"project": "Nowhere", "goal": "x", "steps": []})
        self.assertEqual(st, 502)
        st, out = await self.call("POST", "/api/goals", {"project": "Deform", "goal": "Decide if dose conditioning helps", "steps": [{"q": " What does the data show? "}, {"q": ""}, {"q": "Is the effect real?"}]})
        g = out["goals"][0]
        self.assertEqual(([s["state"] for s in g["steps"]], g["next"], g["done"]), (["todo", "todo"], 0, False))
        with pi.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM flows").fetchone()[0], 0)        # saving a goal starts nothing
        st, nxt = await self.call("GET", "/api/next")
        ask = next(a for a in nxt["asks"] if a["key"].startswith("goal:"))
        self.assertEqual(ask["options"][0]["act"], {"ask": ["Deform", "What does the data show?"]})
        with pi.db() as c:                                                                    # the team answered step 1
            c.execute("INSERT INTO flows (project, question, kind, status, created, updated) VALUES ('Deform', 'What does the data show?', 'everyone', 'done', 1, 1)")
        st, out = await self.call("GET", "/api/goals?project=Deform")
        g = out["goals"][0]
        self.assertEqual(([s["state"] for s in g["steps"]], g["next"]), (["done", "todo"], 1))
        st, out = await self.call("POST", f"/api/goals/{g['id']}/done", {})
        self.assertEqual(out["goals"], [])

    async def test_competitions_match_projects_by_their_own_notes_and_carry_no_dates(self):
        await self.call("POST", "/api/projects", {"name": "Cough sensor", "kind": "research"})
        await self.call("POST", "/api/projects", {"name": "Empty", "kind": "research"})
        for i in range(3):
            pi.add_note("Cough sensor", "note", "The wearable sensor hears a cough and logs asthma symptom triggers. The prototype device uses a microphone and an ESP32.")
        st, out = await self.call("GET", "/api/competitions")
        by = {c["key"]: c for c in out["competitions"]}
        self.assertEqual([f["project"] for f in by["conrad"]["fits"]], ["Cough sensor"])
        self.assertIn("device", by["conrad"]["fits"][0]["because"])
        self.assertEqual(by["genius"]["fits"], [])                                             # an environment contest: nothing in the notes points there
        self.assertEqual([f["project"] for f in by["isef"]["fits"]], ["Cough sensor"])          # the empty project matches nothing
        self.assertFalse([k for c in out["competitions"] for k in c if "date" in k or "deadline" in k])
        st, out = await self.call("POST", "/api/competitions/track", {"key": "conrad", "project": "Cough sensor"})
        self.assertEqual(next(c for c in out["competitions"] if c["key"] == "conrad")["tracked"]["project"], "Cough sensor")
        st, out = await self.call("POST", "/api/competitions/track", {"key": "conrad", "on": False})
        self.assertIsNone(next(c for c in out["competitions"] if c["key"] == "conrad")["tracked"])
        st, bad = await self.call("POST", "/api/competitions/track", {"key": "made-up"})
        self.assertEqual(st, 502)

    async def test_ai_usage_page_data(self):
        st, out = await self.call("POST", "/api/ai-usage/plan", {"id": "cli:claude", "note": "Max, resets every 5 hours"})
        st, out = await self.call("GET", "/api/ai-usage")
        self.assertEqual((out["pc"], out["brains"][0]["today"], out["chats"], out["plans"]), (True, 2, ["gemini"], {"cli:claude": "Max, resets every 5 hours"}))
        self.pc_on = False
        st, out = await self.call("GET", "/api/ai-usage")
        self.assertEqual((st, out["pc"], out["brains"]), (200, False, []))


class UsageCountTests(unittest.TestCase):
    def test_the_hub_counts_its_own_calls_and_notices_a_limit(self):
        import tempfile
        now = 1795300000.0
        day = now - (now - time.timezone) % 86400
        lines = [{"kind": "brain", "brain": "claude", "chars_in": 100, "chars_out": 50, "at": day + 60}, {"kind": "brain", "brain": "claude", "chars_in": 10, "chars_out": 5, "at": day - 3 * 86400},
                 {"kind": "brain", "brain": "claude", "failed": "Claude has hit its usage limit on your plan. It says: try again at 9pm", "limit": True, "at": day + 120},
                 {"kind": "brain", "brain": "claude", "chars_in": 1, "chars_out": 1, "at": day - 9 * 86400}, {"kind": "relay", "at": day + 5}, "not json"]
        saved, avail = hub.LOG_FILE, hub.brains.available
        with tempfile.TemporaryDirectory() as d:
            hub.LOG_FILE = Path(d) / "log.jsonl"
            hub.LOG_FILE.write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines), encoding="utf-8")
            hub.brains.available = lambda: [{"id": "cli:claude", "name": "Claude"}]
            try:
                b = hub.brain_usage(now)[0]
                self.assertEqual((b["today"], b["week"], b["chars_today"]), (1, 2, 150))
                self.assertEqual(b["limit_at"], day + 120); self.assertIn("try again at 9pm", b["limit_says"])
                with hub.LOG_FILE.open("a", encoding="utf-8") as f:
                    f.write("\n" + json.dumps({"kind": "brain", "brain": "claude", "chars_in": 1, "chars_out": 1, "at": day + 300}))
                self.assertIsNone(hub.brain_usage(now)[0]["limit_at"])                         # it answered again: no longer out
            finally:
                hub.LOG_FILE, hub.brains.available = saved, avail

    def test_repo_names(self):
        for text, want in (("processing/p5.js", "processing/p5.js"), ("https://github.com/shadcn-ui/ui", "shadcn-ui/ui"), ("github.com/a/b.git", None), ("https://github.com/a/b.git", "a/b"), ("https://github.com/a/b/issues/3", "a/b")):
            if want:
                self.assertEqual(extras.repo_name(text), want)
            else:
                with self.assertRaises(extras.ExtraError):
                    extras.repo_name(text)


if __name__ == "__main__":
    unittest.main()
