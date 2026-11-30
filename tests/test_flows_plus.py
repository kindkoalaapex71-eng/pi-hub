# Research flows, part two: stand-in brains when one is at its limit or signed out, plain states and the
# "needs you" alerts, closing / rematch / saving to the notebook, the internal Grant check, Persona reviews,
# and the two ways of working together: Split the work and Build together.
# Brains and chat tabs are stand-ins (see test_flows.FlowBase). Nothing real is contacted.

import asyncio
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_flows import DIGEST, FlowBase  # noqa: E402

import app as pi  # noqa: E402
import brainhealth  # noqa: E402
import brains  # noqa: E402
import flows  # noqa: E402
import hub  # noqa: E402

CODEX_LIMIT = ("You've hit your usage limit. Upgrade to Pro (https://openai.com/chatgpt/pricing) or try again at Dec 20th, 2026 9:56 PM.")


class PlusBase(FlowBase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.out, self.hang = {}, asyncio.Event()
        self.hanging = set()

        async def fake_cli(key, prompt, timeout=420):
            self.asked.append((key, prompt))
            if key in self.hanging:
                await self.hang.wait()
            if key in self.out:
                raise brains.BrainError(self.out[key])
            if "high-school student read answers" in prompt:
                return json.dumps(DIGEST)
            return f"{key} says: " + prompt[-40:]
        brains.ask = fake_cli
        self._stuck = flows.STUCK_AFTER

    async def asyncTearDown(self):
        flows.STUCK_AFTER = self._stuck
        self.hang.set()
        await asyncio.sleep(0.05)
        await super().asyncTearDown()

    def turns(self):            # teammates' turns only: not the summary, not the claim check that ends a Grant check
        return [k for k, p in self.asked if "high-school student read answers" not in p and "You check a final answer against its sources" not in p]

    async def run_flow(self, project, kind, question="Is homework useful?", **body):
        st, out = await self.call("POST", "/api/flows", {"project": project, "question": question, "kind": kind, **body})
        self.assertEqual(st, 200, out)
        fid = out["flow"]["id"]
        self.asked.clear()
        st, got = await self.call("POST", f"/api/flows/{fid}/go", {})
        self.assertEqual(st, 200, got)
        return fid, out


class FallbackTests(PlusBase):
    def test_the_try_again_time_is_read_from_the_error(self):
        now = datetime(2026, 11, 25, 12, 0).timestamp()
        self.assertEqual(brainhealth.parse_until(CODEX_LIMIT, now), datetime(2026, 12, 20, 21, 56).timestamp())
        self.assertEqual(brainhealth.parse_until("Limit reached, try again in 2 hours 30 minutes", now), now + 9000)
        self.assertEqual(brainhealth.parse_until("try again at 3:15 PM", now), datetime(2026, 11, 25, 15, 15).timestamp())
        self.assertEqual(brainhealth.parse_until("try again at 9:00 AM", now), datetime(2026, 11, 26, 9, 0).timestamp())   # already past today: tomorrow
        self.assertIsNone(brainhealth.parse_until("Something broke", now))
        self.assertEqual(brainhealth.classify("ChatGPT has hit its usage limit on your plan."), "limit")
        self.assertEqual(brainhealth.classify("Claude isn't signed in on the PC."), "login")
        self.assertEqual(brainhealth.classify("Gemini isn't installed on the PC."), "missing")
        self.assertIsNone(brainhealth.classify("Claude took longer than 7 minutes and was stopped."))

    async def test_a_brain_at_its_limit_hands_its_turn_to_the_next_and_is_skipped_until_then(self):
        await self.member("Rivals", "Codex", kind="brain", target="cli:codex")
        self.out["codex"] = "ChatGPT has hit its usage limit on your plan. It says: " + CODEX_LIMIT
        fid, _ = await self.run_flow("Rivals", "everyone")
        f = await self.finished(fid)
        rep = f["replies"][0]
        self.assertEqual((rep["status"], rep["answered_by"], rep["state"]), ("done", "cli:claude", "done"))
        self.assertTrue(rep["note"].startswith("Answered by Claude instead of Codex"), rep["note"])
        self.assertIn("usage limit until Dec 20", rep["note"])
        self.assertEqual(self.turns(), ["codex", "claude"])
        _, h = await self.call("GET", "/api/flow-health?project=Rivals")
        codex = next(b for b in h["brains"] if b["engine"] == "cli:codex")
        self.assertEqual((codex["state"], codex["until"]), ("limit", datetime(2026, 12, 20, 21, 56).timestamp()))
        fid, _ = await self.run_flow("Rivals", "everyone", question="Second question")       # still out: not even asked
        f = await self.finished(fid)
        self.assertEqual(self.turns(), ["claude"]); self.assertIn("instead of Codex", f["replies"][0]["note"])
        await self.call("POST", "/api/flow-health", {"project": "Rivals", "engine": "cli:codex", "clear": True})   # "it's fixed, try it"
        self.out.clear()
        fid, _ = await self.run_flow("Rivals", "everyone", question="Third question")
        f = await self.finished(fid)
        self.assertEqual((self.turns(), f["replies"][0]["note"]), (["codex"], None))

    async def test_the_order_is_per_project_and_stand_ins_can_be_switched_off(self):
        await self.member("Rivals", "Claude Code", kind="brain", target="cli:claude")
        self.out["claude"] = "Claude isn't signed in on the PC. Open a terminal on the PC, type  claude  and sign in once."
        await self.call("POST", "/api/flow-health", {"project": "Rivals", "order": ["cli:codex", "cli:claude"]})
        fid, _ = await self.run_flow("Rivals", "everyone")
        f = await self.finished(fid)
        self.assertEqual(self.turns(), ["claude", "codex"]); self.assertEqual(f["replies"][0]["answered_by"], "cli:codex")
        await self.call("POST", "/api/flow-health", {"project": "Rivals", "engine": "cli:claude", "clear": True})
        _, h = await self.call("POST", "/api/flow-health", {"project": "Rivals", "order": ["cli:codex", "cli:claude"], "on": False})
        self.assertEqual(h["fallback"], {"on": False, "order": ["cli:codex", "cli:claude", "cli:gemini"]})
        fid, _ = await self.run_flow("Rivals", "everyone", question="Again")
        f = await self.finished(fid, summary=False)
        self.assertEqual((f["status"], f["state"], f["replies"][0]["state"]), ("failed", "failed", "needs_you"))   # sign-in: only Hari can fix it
        self.assertEqual(self.turns(), ["claude"])

    async def test_when_every_brain_is_out_it_says_who_was_tried_and_chat_tabs_are_never_swapped(self):
        await self.member("Rivals", "Gemini CLI", kind="brain", target="cli:gemini")
        for k in ("claude", "codex", "gemini"):
            self.out[k] = f"{k} has hit its usage limit on your plan."
        fid, _ = await self.run_flow("Rivals", "everyone")
        f = await self.finished(fid, summary=False)
        self.assertEqual(f["status"], "failed")
        self.assertIn("Also tried: Claude, Codex.", f["replies"][0]["error"])
        self.assertEqual(self.turns(), ["gemini", "claude", "codex"])
        fid, _ = await self.run_flow("Sleep", "everyone", question="How does sleep affect memory?")    # chat tabs only
        f = await self.finished(fid)
        self.assertEqual({r["answered_by"] for r in f["replies"]}, {None}); self.assertEqual(self.turns(), [])


class StateTests(PlusBase):
    async def test_cancel_all_on_the_relay_card_stops_the_whole_flow(self):
        self.a.write_steps, self.a.step = 200, 0.05                                    # Gemini keeps writing
        _, out = await self.call("POST", "/api/flows", {"project": "Sleep", "question": "Do naps help?", "kind": "chain", "picks": {"first": self.g}})
        fid = out["flow"]["id"]
        await self.call("POST", f"/api/flows/{fid}/go", {})
        watch = (await self.until(lambda: self._first_watch(fid)))
        hub.watches[watch].update(status="error", error="Cancelled by Hari", resolution="cancel")   # what the card's "Cancel all" leaves behind
        async def stopped():
            f = await self.flow(fid)
            return f if f["status"] == "stopped" else None
        f = await self.until(stopped)
        self.assertEqual(f["replies"][0]["error"], "Cancelled by you")
        self.assertEqual(self.b.sent, [])                                              # the next teammate was never asked

    async def _first_watch(self, fid):
        with closing(sqlite3.connect(pi.DB_FILE)) as c:
            r = c.execute("SELECT watch_id FROM flow_replies WHERE flow_id = ? AND status = 'waiting'", (fid,)).fetchone()
        return r[0] if r and r[0] in hub.watches else None

    async def test_a_stuck_flow_needs_you_on_home_and_a_failed_one_too(self):
        await self.member("Rivals", "Claude Code", kind="brain", target="cli:claude")
        self.hanging.add("claude")
        fid, _ = await self.run_flow("Rivals", "everyone")
        f = await self.flow(fid)
        self.assertEqual((f["state"], f["replies"][0]["state"]), ("working", "working"))
        flows.STUCK_AFTER = 0.3
        await asyncio.sleep(0.4)

        async def flagged():
            with closing(sqlite3.connect(pi.DB_FILE)) as c:
                return c.execute("SELECT alerted FROM flows WHERE id = ?", (fid,)).fetchone()[0]
        await self.until(flagged)                                                  # the tick pinged it once
        _, now = await self.call("GET", "/api/now")
        item = next(x for x in now["flows"] if x["id"] == fid)
        self.assertEqual((item["state"], item["label"]), ("needs_you", "Needs you")); self.assertIn("No progress", item["state_why"])
        await self.call("POST", f"/api/flows/{fid}/stop", {})
        flows.STUCK_AFTER = self._stuck
        self.hanging.clear(); self.out["claude"] = "Claude took longer than 7 minutes and was stopped."
        await self.call("POST", "/api/flow-health", {"project": "Rivals", "on": False})
        fid2, _ = await self.run_flow("Rivals", "everyone", question="Another")
        await self.finished(fid2, summary=False)
        _, now = await self.call("GET", "/api/now")
        item = next(x for x in now["flows"] if x["id"] == fid2)
        self.assertEqual((item["state"], item["label"]), ("failed", "Didn't finish: needs you"))

    async def test_a_seen_finished_flow_is_ready_to_close_then_closes_reopens_rematches_and_saves(self):
        cl = await self.member("Rivals", "Claude Code", kind="brain", target="cli:claude")
        cx = await self.member("Rivals", "Codex", kind="brain", target="cli:codex")
        fid, _ = await self.run_flow("Rivals", "debate", question="Nuclear vs solar?", picks={"first": cl})
        await self.finished(fid)
        self.assertFalse((await self.flow(fid))["ready_to_close"])
        _, got = await self.call("GET", f"/api/flows/{fid}?seen=1")
        self.assertTrue((await self.flow(fid))["ready_to_close"])
        st, out = await self.call("POST", f"/api/flows/{fid}/archive", {})
        self.assertEqual((st, out["flow"]["state"]), (200, "closed"))
        _, lst = await self.call("GET", "/api/flows?project=Rivals")
        self.assertNotIn(fid, [x["id"] for x in lst["flows"]])
        _, lst = await self.call("GET", "/api/flows?project=Rivals&closed=1")
        self.assertEqual([x["id"] for x in lst["flows"]], [fid])
        await self.call("POST", f"/api/flows/{fid}/archive", {"on": False})
        _, lst = await self.call("GET", "/api/flows?project=Rivals")
        self.assertIn(fid, [x["id"] for x in lst["flows"]])
        st, out = await self.call("POST", f"/api/flows/{fid}/rematch", {})                   # roles swapped, waits for Go
        self.assertEqual(st, 200, out)
        self.assertEqual((out["flow"]["status"], out["flow"]["steps"][0]["members"], out["flow"]["steps"][1]["members"]), ("review", [cx], [cl]))
        self.assertEqual(out["preview"][0]["name"], "Codex")
        again = out["flow"]["id"]
        st, out = await self.call("POST", f"/api/flows/{fid}/export", {})
        self.assertEqual(st, 200, out)
        with closing(sqlite3.connect(pi.DB_FILE)) as c:
            note = c.execute("SELECT project, text FROM notes WHERE id = ?", (out["note"],)).fetchone()
            found = c.execute("SELECT text, source FROM notebook WHERE project = 'Rivals' AND section = 'finding'").fetchall()
        self.assertEqual(note[0], "Rivals")
        self.assertIn("## Step 2: Challenges it", note[1]); self.assertIn("### Codex", note[1]); self.assertIn("## In short", note[1])
        self.assertIn(("Sleep helps memory.", f"research flow {fid}"), found)
        st, out = await self.call("POST", f"/api/flows/{again}/archive", {})             # the rematch hasn't run: can't close it yet
        self.assertEqual(st, 400); self.assertIn("still going", out["error"])


class PresetTests(PlusBase):
    async def test_the_grant_check_uses_only_the_facts_block_and_sends_nothing_outside(self):
        _, p = await self.call("GET", "/api/flow-presets?project=Grants")
        grant = next(x for x in p["presets"] if x["id"] == "grant")
        self.assertEqual(grant["missing"], ["Grant drafter", "Skeptical funder"])
        _, out = await self.call("POST", "/api/flow-presets/setup", {"project": "Grants", "preset": "grant"})
        self.assertEqual(out["added"], ["Grant drafter", "Skeptical funder"])
        _, out = await self.call("POST", "/api/flow-presets/setup", {"project": "Grants", "preset": "grant"})
        self.assertEqual(out["added"], [])                                                                 # once is enough
        st, out = await self.call("POST", "/api/flows", {"project": "Grants", "question": "Describe your impact (150 words).", "kind": "grant"})
        self.assertEqual(st, 400); self.assertIn("facts block", out["error"])
        facts = "Kind Koalas Apex runs hygiene-kit drives in Apex, NC. 2025: 120 kits handed out."
        fid, made = await self.run_flow("Grants", "grant", question="Describe your impact (150 words).", facts=facts)
        self.assertEqual([s["label"] for s in made["flow"]["steps"]], ["Drafts from the facts", "Skeptical funder review", "Fixes the flagged claims", "Funder's verdict"])
        self.assertEqual([s["names"] for s in made["flow"]["steps"]], [["Grant drafter"], ["Skeptical funder"], ["Grant drafter"], ["Skeptical funder"]])
        first = made["preview"][0]["text"]
        self.assertIn("TODO(what is missing)", first); self.assertIn("Never invent", first); self.assertIn(facts, first)
        f = await self.finished(fid)
        self.assertEqual(f["status"], "done")
        turns = [(k, p) for k, p in self.asked if "high-school student read answers" not in p and "You check a final answer against its sources" not in p]
        self.assertEqual([k for k, _ in turns], ["claude", "gemini", "claude", "gemini"])          # (then the built-in claim check, see test_flows_council)
        self.assertIn("skeptical funder", turns[1][1]); self.assertIn(facts, turns[1][1]); self.assertIn("--- Grant drafter (Drafts from the facts) ---", turns[1][1])
        self.assertTrue(all(facts in p for _, p in turns))                                             # every turn sees the facts
        self.assertEqual(self.a.sent + self.b.sent, [])                                                 # no chat tab, nothing outside

    async def test_facts_load_from_a_text_file_but_never_a_secrets_file(self):
        with tempfile.TemporaryDirectory() as d:
            good, env = Path(d) / "Standard-Answers.md", Path(d) / ".env.md"
            good.write_text("EIN: TODO\nFounded 2024.\n", encoding="utf-8"); env.write_text("KEY=1", encoding="utf-8")
            st, out = await self.call("POST", "/api/flow-facts", {"path": str(good)})
            self.assertEqual((st, out["facts"]), (200, "EIN: TODO\nFounded 2024."))
            for bad, why in ((env, "secrets"), (Path(d) / "x.py", ".md or .txt"), (Path(d) / "gone.md", "No file")):
                st, out = await self.call("POST", "/api/flow-facts", {"path": str(bad)})
                self.assertEqual(st, 400); self.assertIn(why, out["error"])

    async def test_persona_reviews_work_with_one_brain_playing_every_reader(self):
        await self.member("Flyer", "Reader", kind="brain", target="cli:claude")
        draft = "Free hygiene kits this Saturday at the library. Bring a friend!"
        fid, made = await self.run_flow("Flyer", "personas", question=draft, picks={"personas": ["a busy parent", "a coach", " ", "a busy parent"]})
        self.assertEqual([s["label"] for s in made["flow"]["steps"]], ["As a busy parent", "As a coach", "Combined verdict"])
        f = await self.finished(fid)
        turns = [p for k, p in self.asked if "high-school student read answers" not in p]
        self.assertEqual(len(turns), 3)
        self.assertTrue(turns[0].startswith("Read the draft below as a busy parent") and turns[0].endswith(draft))
        self.assertTrue(turns[1].startswith("Read the draft below as a coach") and turns[1].endswith(draft))     # the draft, not the last review
        self.assertNotIn("The original question was", turns[1])
        self.assertIn("--- Reader (As a busy parent) ---", turns[2]); self.assertIn("--- Reader (As a coach) ---", turns[2])
        self.assertEqual(f["status"], "done")
        _, out = await self.call("POST", "/api/flows", {"project": "Flyer", "question": draft, "kind": "personas"})
        self.assertEqual([s["label"] for s in out["flow"]["steps"]], ["As a parent of a student", "As a teacher", "As a donor", "Combined verdict"])


class RadiantTests(PlusBase):
    async def test_the_calm_backgrounds_are_served_from_this_pi_and_nothing_else_in_their_folder(self):
        for name in ("moonlit-ripple", "aurora-veil", "shifting-veils", "stardust-veil"):
            async with self.http.get(self.base + f"/vendor/radiant/{name}.html") as r:
                self.assertEqual(r.status, 200, name)
                text = await r.text()
                self.assertNotIn("http://", text); self.assertNotIn("https://", text); self.assertNotIn("<script src", text)
        for bad in ("/vendor/radiant/LICENSE", "/vendor/radiant/../../hub.html", "/vendor/radiant/nope.html"):
            async with self.http.get(self.base + bad) as r:
                self.assertEqual(r.status, 404, bad)


class CollabTests(PlusBase):
    """Working together, not only arguing: Split the work and Build together, with chat tabs and brains mixed."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        plain = brains.ask
        self.plan = "Here is the plan:\n1. What causes poor sleep in teens? -> Gemini\n2. How does sleep affect grades? (Claude)\n3. What can schools change? -> Codex"

        async def fake_cli(key, prompt, timeout=420):
            if "Split the question below" in prompt:
                self.asked.append((key, prompt))
                if key in self.out:
                    raise brains.BrainError(self.out[key])
                return self.plan
            if "shared draft" in prompt and "## Notes for the team" in prompt:
                self.asked.append((key, prompt))
                if key in self.out:
                    raise brains.BrainError(self.out[key])
                n = sum(1 for k, p in self.asked if "shared draft" in p)
                return f"## Draft\nDraft v{n} by {key}\n## What I changed\n- pass {n}\n## Notes for the team\n- note from {key} turn {n}"
            return await plain(key, prompt, timeout)
        brains.ask = fake_cli

    def test_the_wording_suggests_working_together(self):
        self.assertEqual(flows.recommend("Research everything about teen sleep", 3)[0], "split")
        self.assertEqual(flows.recommend("A big report that covers all angles of school start times", 3)[0], "split")
        self.assertEqual(flows.recommend("Let's co-write a letter to the principal", 2)[0], "build")
        self.assertEqual(flows.recommend("Write together a flyer for the kit drive", 2)[0], "build")
        self.assertEqual(flows.recommend("Write a plan for my science fair project", 3)[0], "boss")     # the old ones still work
        self.assertEqual(flows.recommend("Research everything about sleep", 1)[0], "everyone")

    async def test_split_the_work_hands_each_teammate_its_own_part_then_the_lead_merges(self):
        lead = await self.member("Sleep", "Lead", kind="brain", target="cli:codex")
        await self.member("Sleep", "Codex", kind="brain", target="cli:gemini")      # a brain helper named Codex, running on Gemini
        self.out["codex"] = "ChatGPT has hit its usage limit on your plan."                 # the lead is out: its turn falls back
        fid, made = await self.run_flow("Sleep", "split", question="Research everything about teen sleep", picks={"first": lead})
        self.assertEqual([(s["label"], s["names"]) for s in made["flow"]["steps"]],
                         [("Splits the work", ["Lead"]), ("Each answers a part", ["Gemini", "Claude", "Codex"]), ("Merges the parts", ["Lead"])])
        self.assertIn("Gemini, Claude, Codex", made["preview"][0]["text"])
        f = await self.finished(fid)
        self.assertEqual(f["status"], "done", f.get("error"))
        self.assertEqual([(x["n"], x["name"]) for x in f["plan"]], [(1, "Gemini"), (2, "Claude"), (3, "Codex")])
        parts = {r["name"]: r["part"] for r in f["replies"] if r["step"] == 1}
        self.assertEqual(parts, {"Gemini": "Part 1: What causes poor sleep in teens?", "Claude": "Part 2: How does sleep affect grades?", "Codex": "Part 3: What can schools change?"})
        gem = [t for _, t, _ in self.a.sent][0]; cla = [t for _, t, _ in self.b.sent][0]
        self.assertIn("Your part:\n1. What causes poor sleep in teens?", gem); self.assertNotIn("Your part:\n2.", gem)
        self.assertIn("Your part:\n2. How does sleep affect grades?", cla)
        self.assertIn("The plan:\n1. What causes poor sleep in teens? -> Gemini", cla)                      # each sees the whole plan
        helper = next(p for k, p in self.asked if "Your part" in p)
        self.assertIn("Your part:\n3. What can schools change?", helper)
        merge = [p for k, p in self.asked if "Merge them into one" in p][0]
        self.assertIn("--- Part 3: What can schools change? (by Codex) ---", merge); self.assertIn("(by Gemini)", merge)
        self.assertIn("Gaps", merge)
        self.assertEqual({r["name"]: r["answered_by"] for r in f["replies"] if r["step"] == 1}, {"Gemini": None, "Claude": None, "Codex": "cli:gemini"})
        self.assertTrue(any((r["note"] or "").startswith("Answered by Claude instead of Codex") for r in f["replies"] if r["name"] == "Lead"))
        _, out = await self.call("POST", f"/api/flows/{fid}/export", {})
        with closing(sqlite3.connect(pi.DB_FILE)) as c:
            text = c.execute("SELECT text FROM notes WHERE id = ?", (out["note"],)).fetchone()[0]
        self.assertIn("### Claude - Part 2: How does sleep affect grades?", text)

    async def test_a_lead_without_a_usable_plan_gives_everyone_the_whole_question(self):
        lead = await self.member("Sleep", "Lead", kind="brain", target="cli:claude")
        self.plan = "I think we should all just look into it."
        fid, _ = await self.run_flow("Sleep", "split", question="Research everything about naps", picks={"first": lead})
        f = await self.finished(fid)
        self.assertEqual(f["status"], "done")
        self.assertEqual(sorted(x["name"] for x in f["plan"]), ["Claude", "Gemini"])
        self.assertTrue(all(x["part"] == "Research everything about naps" for x in f["plan"]))

    async def test_build_together_passes_one_draft_with_running_notes_then_a_final_pass(self):
        a = await self.member("Letter", "Claude Code", kind="brain", target="cli:claude")
        await self.member("Letter", "Gemini CLI", kind="brain", target="cli:gemini")
        await self.member("Letter", "Codex", kind="brain", target="cli:codex")
        fid, made = await self.run_flow("Letter", "build", question="Co-write a letter asking for later school start times", picks={"first": a})
        self.assertEqual([(s["label"], s["names"]) for s in made["flow"]["steps"]],
                         [("Starts the draft", ["Claude Code"]), ("Turn 2: improves it", ["Gemini CLI"]), ("Turn 3: improves it", ["Codex"]), ("Final pass", ["Claude Code"])])
        f = await self.finished(fid)
        self.assertEqual(f["status"], "done")
        turns = [(k, p) for k, p in self.asked if "shared draft" in p]
        self.assertEqual([k for k, _ in turns], ["claude", "gemini", "codex", "claude"])
        self.assertIn("Draft v1 by claude", turns[1][1]); self.assertIn("note from claude turn 1", turns[1][1])     # the next turn gets the draft and the notes
        self.assertIn("note from codex turn 3", turns[3][1]); self.assertIn("final pass", turns[3][1])
        last = f["replies"][-1]
        self.assertEqual((last["team_notes"], last["changed"]), ("- note from claude turn 4", "- pass 4"))


if __name__ == "__main__":
    unittest.main()
