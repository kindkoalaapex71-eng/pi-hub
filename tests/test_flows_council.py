# Research flows, part three (2026-11-25): the Council flow and the voting module, anti-sycophancy for Frenemies,
# the claim-to-source check, and Deep Brief. Pure functions are tested directly; the flows run end to end against
# stand-in subscription brains (see test_flows.FlowBase). Nothing real is contacted.

import asyncio
import json
import re
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_flows import DIGEST, FlowBase  # noqa: E402

import brains  # noqa: E402
import claimaudit  # noqa: E402
import council  # noqa: E402
import deepbrief  # noqa: E402
import deliberate  # noqa: E402
import app as pi  # noqa: E402
import flows  # noqa: E402
import voting  # noqa: E402

FACTS = "Kind Koalas gave out 120 hygiene kits in 2026. The kits went to four schools in Wake County."


# ---------------- pure functions ----------------

class VotingTests(unittest.TestCase):
    def b(self, voter, ranking, approve=None, own=None, reasons=None):
        return {"voter": voter, "own": own or voter.lower(), "ranking": ranking, "approve": approve if approve is not None else ranking[:1], "reasons": reasons or {}}

    def test_a_table_of_ballots_with_known_results(self):
        cands = ["a", "b", "c"]
        table = [   # (ballots, winner or None for no consensus)
            ([self.b("A", ["b", "c"]), self.b("B", ["a", "c"]), self.b("C", ["a", "b"])], "a"),          # a: 4/4, b: 3/4, c: 2/4
            ([self.b("A", ["b", "c"]), self.b("B", ["c", "a"]), self.b("C", ["a", "b"])], None),         # a perfect cycle: no consensus
            ([self.b("X", ["c", "b", "a"], own="x"), self.b("Y", ["c", "a", "b"], own="y")], "c"),       # outside voters agree on c
            ([], None),                                                                                # nothing to count
        ]
        for ballots, winner in table:
            res = voting.tally(ballots, cands)
            self.assertEqual(res["winner"], winner, (ballots, res))
            self.assertEqual(res["consensus"], winner is not None)

    def test_borda_points_and_the_voters_own_answer_never_counts(self):
        res = voting.borda([self.b("A", ["a", "b", "c"])], ["a", "b", "c"])      # A put itself first: ignored
        self.assertEqual((res["a"]["points"], res["b"]["points"], res["c"]["points"]), (0, 2, 1))
        self.assertEqual(res["a"]["possible"], 0)

    def test_approval_counts_and_shares(self):
        ap = voting.approval([self.b("A", ["b", "c"], approve=["b", "c"]), self.b("B", ["a", "c"], approve=["c"])], ["a", "b", "c"])
        self.assertEqual((ap["c"]["approvals"], ap["c"]["share"]), (2, 1.0))
        self.assertEqual((ap["b"]["approvals"], ap["b"]["voters"]), (1, 1))

    def test_a_close_race_is_no_consensus_and_the_threshold_moves_it(self):
        ballots = [self.b("A", ["b", "c"]), self.b("B", ["a", "c"]), self.b("C", ["b", "a"]), self.b("D", ["a", "b"], own="d")]
        res = voting.tally(ballots, ["a", "b", "c"])
        self.assertFalse(res["consensus"]); self.assertIsNone(res["winner"]); self.assertIn("No consensus", res["why"])
        self.assertEqual(voting.tally(ballots, ["a", "b", "c"], threshold=0.0)["consensus"], True)

    def test_the_minority_report_is_always_there_and_names_the_strongest_dissent(self):
        ballots = [self.b("A", ["b", "c"]), self.b("B", ["a", "c"], reasons={"a": "it is the only one with sources"}), self.b("C", ["b", "a"])]
        res = voting.tally(ballots, ["a", "b", "c"])
        self.assertEqual(res["winner"], "b")                               # b 4/4, a 3/4, c 2/4
        mr = res["minority"]
        self.assertEqual((mr["voter"], mr["top"], mr["agrees"]), ("B", "a", False))  # B alone put another answer first
        self.assertIn("only one with sources", mr["reason"])
        calm = voting.tally([self.b("X", ["a", "b"], own="x"), self.b("Y", ["a", "b"], own="y")], ["a", "b"])
        self.assertTrue(calm["minority"]["agrees"])                     # everyone agreed: still shown, marked as agreeing


class DeliberateTests(unittest.TestCase):
    def test_a_real_challenge_passes_and_a_rubber_stamp_is_caught(self):
        good = "## Flaws\n1. It says solar is cheaper but gives no source for that.\n2. It ignores the cost of storing energy at night.\n## What it got right\nThe safety numbers."
        self.assertEqual(deliberate.check_challenge(good, 2)["rubber"], False)
        stamp = deliberate.check_challenge("I agree, great answer. Nothing to add.", 2)
        self.assertTrue(stamp["rubber"]); self.assertIn("0 concrete flaws", stamp["why"])
        thin = deliberate.check_challenge("## Flaws\n1. It forgets the cost of storage entirely.\n", 2)
        self.assertTrue(thin["rubber"])                                       # one flaw where two are required
        nf = deliberate.check_challenge("No flaw found, because every number matches the IEA 2025 report it cites.", 2)
        self.assertEqual((nf["rubber"], nf["no_flaw"]), (False, True))
        lazy = deliberate.check_challenge("No flaw found, because.", 2)
        self.assertTrue(lazy["rubber"])                                       # no real reason given
        self.assertTrue(deliberate.check_challenge(good + "\nGreat answer overall, I agree.", 2)["unsure"])   # agreeable words: ask a brain

    def test_overlap_and_what_changed(self):
        a = "Solar is cheaper to build than nuclear today. Nuclear runs day and night without stopping. Both are low carbon sources."
        self.assertEqual(deliberate.overlap(a, a), 1.0)
        new = "Point by point.\n## Revised answer\nSolar is cheaper to build than nuclear today. Both are low carbon sources. Storage costs make solar dearer at night."
        wc = deliberate.what_changed(a, new)
        self.assertEqual(wc["added"], ["Storage costs make solar dearer at night."])
        self.assertEqual(wc["dropped"], ["Nuclear runs day and night without stopping."])
        self.assertEqual(wc["kept"], 2)


class ClaimAuditTests(unittest.TestCase):
    def test_quotes_are_checked_in_code_and_invented_ones_do_not_count(self):
        sources = [("Facts block", FACTS)]
        out = claimaudit.verify([
            {"claim": "They gave out 120 kits", "verdict": "supported", "quote": "Kind Koalas gave out 120 hygiene kits in 2026.", "source": "Made up"},
            {"claim": "They served ten schools", "verdict": "supported", "quote": "The kits went to ten schools.", "source": "Facts block"},
            {"claim": "It started in 2019", "verdict": "unsupported", "quote": "whatever", "source": "x"},
            {"claim": "Kits went to Durham", "verdict": "contradicted", "quote": "The kits went to four schools in Wake County", "source": ""},
            {"claim": "TODO(EIN)", "verdict": "supported"},
        ], sources)
        self.assertEqual([(x["verdict"], x["source"]) for x in out],
                         [("supported", "Facts block"), ("unsupported", ""), ("unsupported", ""), ("contradicted", "Facts block")])
        self.assertIn("isn't in the sources", out[1]["note"])
        self.assertEqual(out[2]["quote"], "")
        self.assertEqual(claimaudit.todos("We are TODO(EIN) and TODO(year founded). TODO(EIN)"), ["EIN", "year founded"])


class CouncilPureTests(unittest.TestCase):
    def test_each_ranker_gets_the_others_answers_anonymised_in_its_own_order(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE flow_replies (id INTEGER PRIMARY KEY, flow_id INTEGER, step INTEGER, member_id INTEGER, name TEXT, text TEXT, status TEXT)")
        for i in range(1, 6):
            c.execute("INSERT INTO flow_replies (flow_id, step, member_id, name, text, status) VALUES (7, 0, ?, ?, ?, 'done')", (i, f"Mate{i}", f"answer number {i} " + "x" * (4000 if i == 1 else 10)))
        members = [{"id": i, "name": f"Mate{i}"} for i in range(1, 6)]
        per, maps = council.rank_texts(c, {"id": 7, "question": "Q?"}, 1, members)
        self.assertEqual(sorted(per), [1, 2, 3, 4, 5])
        for mid, (text, _) in per.items():
            self.assertNotIn(f"answer number {mid} ", text)                 # never your own answer
            self.assertNotIn("Mate", text)                                   # never a name
            self.assertEqual(sorted(maps[str(mid)]), ["A", "B", "C", "D"])
        self.assertGreater(len({tuple(m.values()) for m in maps.values()}), 1)   # shuffled differently per ranker
        self.assertIn("[cut here", per[2][0])                                # the long answer is cut to the same length
        b = council.parse_ballot("RANKING: C > A > B > D\nAPPROVE: C, A\nWHY:\nC: best sources\nA: fine\n", "ABCD")
        self.assertEqual((b["ranking"], b["approve"], b["reasons"]["C"]), (["C", "A", "B", "D"], ["C", "A"], "best sources"))
        loose = council.parse_ballot("I think Answer B is best, then Answer A.", "AB")
        self.assertEqual(loose["ranking"], ["B", "A"])


# ---------------- flows end to end ----------------

class Base(FlowBase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.gate = asyncio.Event(); self.gate.set()
        self.challenge = ["I agree, great answer."]          # what the challenger says, in turn
        self.answer_text = {}
        self.audit_reply = None

        async def fake(key, prompt, timeout=420):
            self.asked.append((key, prompt))
            if "high-school student read answers" in prompt:
                return json.dumps(DIGEST)
            if "You check a final answer against its sources" in prompt:
                return json.dumps(self.audit_reply or {"claims": []})
            if "Rank them from best to worst" in prompt:          # everyone prefers claude's answer, then gemini's
                labels = dict(re.findall(r"--- Answer ([A-H]) ---\n(\w+) says", prompt))
                pref = {"claude": 0, "gemini": 1, "codex": 2}
                order = sorted(labels, key=lambda L: pref.get(labels[L], 9))
                return f"RANKING: {' > '.join(order)}\nAPPROVE: {order[0]}\nWHY:\n" + "\n".join(f"{L}: {labels[L]} reason" for L in order)
            if "You chair a council" in prompt:
                return "The council's final answer."
            if "mostly agreed with it" in prompt:
                return "## Flaws\n1. It gives no source for the cost figure it quotes.\n2. It ignores what happens to the waste afterwards.\n"
            if "You are debating a rival AI" in prompt:
                return self.challenge.pop(0) if len(self.challenge) > 1 else self.challenge[0]
            if "You are in a debate" in prompt:
                return self.answer_text.get("reply", "Point by point.\n## Revised answer\nSomething else entirely here now.")
            if "last turn of a debate" in prompt:
                return "Verdict: they agree."
            if "Propose 3 or 4 different viewpoints" in prompt:
                await self.gate.wait()
                return "1. A student: grades and energy\n2. A scientist: what studies show\n3. A parent: health and mood"
            if "Write up to 3 sharp questions" in prompt:
                return f"1. {key} asks how much sleep teens need?\n2. {key} asks whether sleep changes grades?"
            if "You are a researcher on a team" in prompt:
                return f"## Answers\n**Q** Teens need 8 to 10 hours, says the CDC.\n## Learnings\n- 8 to 10 hours\n## Follow-up questions\n- {key} wonders: do naps help?"
            if "Write an outline" in prompt:
                return "1. Why sleep matters: the basics -> Alpha\n2. What helps: practical tips -> Bravo"
            if "You are writing your part" in prompt:
                return f"## Section by {key}\nTeens need 8 to 10 hours [S1]."
            if "Put the sections below together" in prompt:
                return "Teens need 8 to 10 hours of sleep [S1]. Naps can help a little [S3].\n## Why sleep matters\nIt helps memory [S2]."
            return self.answer_text.get(key, f"{key} says: " + prompt[-40:])
        brains.ask = fake

    async def brains3(self, project="Council"):
        a = await self.member(project, "Alpha", kind="brain", target="cli:claude")
        b = await self.member(project, "Bravo", kind="brain", target="cli:codex")
        c = await self.member(project, "Charlie", kind="brain", target="cli:gemini")
        return a, b, c

    def turns(self):
        return [(k, p) for k, p in self.asked if "high-school student read answers" not in p and "You check a final answer" not in p]

    async def start(self, project, kind, question="Is homework useful?", **body):
        st, out = await self.call("POST", "/api/flows", {"project": project, "question": question, "kind": kind, **body})
        self.assertEqual(st, 200, out)
        fid = out["flow"]["id"]
        self.asked.clear()
        st, got = await self.call("POST", f"/api/flows/{fid}/go", {})
        self.assertEqual(st, 200, got)
        return fid, out

    async def audited(self, fid):
        async def check():
            f = await self.flow(fid)
            return f if (f.get("audit") or {}).get("state") in ("done", "failed") else None
        return await self.until(check, tries=400)


class CouncilFlowTests(Base):
    async def test_council_answers_ranks_anonymously_then_the_chairman_sees_names_and_the_vote(self):
        a, b, c = await self.brains3()
        self.assertEqual(flows.recommend("Which answer is best? Let a council decide", 3)[0], "council")
        fid, out = await self.start("Council", "council", picks={"chair": b})
        self.assertEqual([(s["label"], s["names"]) for s in out["flow"]["steps"]],
                         [("Everyone answers", ["Alpha", "Bravo", "Charlie"]), ("Each ranks the others (names hidden)", ["Alpha", "Bravo", "Charlie"]),
                          ("Chairman writes the final answer", ["Bravo"])])
        f = await self.finished(fid)
        self.assertEqual(f["status"], "done", f.get("error"))
        ranks = [p for _, p in self.turns() if "Rank them from best to worst" in p]
        self.assertEqual(len(ranks), 3)
        for p in ranks:
            self.assertNotRegex(p, r"Alpha|Bravo|Charlie")                     # names hidden while ranking
            self.assertEqual(len(re.findall(r"--- Answer [A-H] ---", p)), 2)    # only the other two answers
        chair = [(k, p) for k, p in self.turns() if "You chair a council" in p]
        self.assertEqual([k for k, _ in chair], ["codex"])                     # the picked chairman
        self.assertIn("--- Alpha ---", chair[0][1]); self.assertIn("THE COUNT", chair[0][1]); self.assertIn("Strongest dissent", chair[0][1])
        v = f["vote"]
        self.assertEqual([r["name"] for r in v["order"]], ["Alpha", "Charlie", "Bravo"])
        self.assertEqual((v["consensus"], v["winner_name"]), (True, "Alpha"))
        self.assertEqual((v["minority"]["voter"], v["minority"]["top_name"]), ("Alpha", "Charlie"))   # Alpha couldn't vote for itself
        self.assertEqual(len(v["ballot_list"]), 3)

    async def test_everyone_can_end_with_a_vote(self):
        await self.brains3("Vote")
        fid, out = await self.start("Vote", "everyone", picks={"vote": True})
        self.assertEqual(len(out["flow"]["steps"]), 2)
        f = await self.finished(fid)
        self.assertEqual(f["vote"]["winner_name"], "Alpha")
        self.assertIn("Clear winner", f["vote"]["why"])
        plain, _ = await self.start("Vote", "everyone")
        self.assertEqual(len((await self.flow(plain))["steps"]), 1)            # no vote unless asked for


class FrenemiesTests(Base):
    async def debate(self, project="Rivals", **picks):
        a = await self.member(project, "Claude Code", kind="brain", target="cli:claude")
        await self.member(project, "Codex", kind="brain", target="cli:codex")
        return await self.start(project, "debate", question="Is nuclear better than solar?", picks={"first": a, **picks})

    async def test_a_rubber_stamp_is_pushed_back_once_and_the_challenge_must_name_flaws(self):
        self.challenge = ["I agree, great answer. Nothing to add."]
        fid, out = await self.debate()
        f = await self.finished(fid)
        self.assertEqual([(r["step"], r["status"]) for r in f["replies"]], [(0, "done"), (1, "redo"), (1, "done"), (2, "done"), (3, "done")])
        self.assertTrue(f["replies"][1]["note"].startswith("Pushed back:"))
        challenge = [p for k, p in self.turns() if "You are debating a rival AI" in p]
        self.assertIn("list at least 2 concrete flaws", challenge[0])
        self.assertEqual(len([p for _, p in self.turns() if "mostly agreed with it" in p]), 1)        # only once
        self.assertEqual(f["challenges"]["1"]["flaws"], 2)
        self.assertIn("1", f["pushed"])
        self.assertNotIn("I agree, great answer", [p for k, p in self.turns() if "last turn of a debate" in p][0])   # the verdict doesn't see the rubber stamp

    async def test_no_flaw_found_with_a_reason_stops_early_and_goes_to_the_verdict(self):
        self.challenge = ["No flaw found, because every number it gives matches the IEA 2025 report it cites."]
        fid, _ = await self.debate()
        f = await self.finished(fid)
        self.assertEqual([(r["step"], r["status"]) for r in f["replies"]], [(0, "done"), (1, "done"), (3, "done")])
        self.assertIn("2", f["skipped"]); self.assertIn("found no flaw", f["early_stop"])
        self.assertEqual([k for k, _ in self.turns()], ["claude", "codex", "codex"])

    async def test_two_rounds_stop_early_when_the_answer_stops_changing_and_what_changed_is_shown(self):
        first = "Nuclear gives steady power all day and night. Solar is cheaper to build per watt today. Both cut carbon a lot."
        self.answer_text = {"claude": first, "reply": "I concede the storage point.\n## Revised answer\n" + first}
        self.challenge = ["## Flaws\n1. It ignores what storage for solar costs at night.\n2. It gives no source for the cost per watt.\n"]
        fid, out = await self.debate(rounds=2)
        self.assertEqual([s["label"] for s in out["flow"]["steps"]],
                         ["Answers", "Challenges it", "Replies", "Challenges it (round 2)", "Replies (round 2)", "Verdict"])
        f = await self.finished(fid)
        self.assertEqual([r["step"] for r in f["replies"]], [0, 1, 2, 5])
        self.assertIn("converged", f["early_stop"]); self.assertEqual(sorted(f["skipped"]), ["3", "4"])
        self.assertEqual(f["what_changed"]["added"], []); self.assertEqual(f["what_changed"]["same"], 1.0)

    async def test_a_slow_second_opinion_runs_outside_the_lock_other_flows_keep_moving_and_the_debate_waits_for_it(self):
        release, asked = asyncio.Event(), asyncio.Event()

        async def slow_pi(app, cfg, system, user, as_json=False, images=None, **kw):     # the Pi's model, taking its time
            if "debater was told to find real flaws" in system:
                asked.set()
                await release.wait()
                return {"rubber_stamp": True, "why": "it mostly praised the answer"}
            return {**DIGEST, "summary": "From the Pi."} if as_json else "Pi text."
        flows_brain = sys.modules["brain"]
        flows_brain.organizer = slow_pi
        # two real flaws but agreeable words: the heuristics can't tell, so the Pi's model is asked
        self.challenge = ["## Flaws\n1. It gives no source for the cost per watt.\n2. It ignores storage costs at night.\nGreat answer overall, I agree."]
        fid, _ = await self.debate()
        await asyncio.wait_for(asked.wait(), 10)
        other = await self.member("Elsewhere", "Solo", kind="brain", target="cli:gemini")
        st, out = await self.call("POST", "/api/flows", {"project": "Elsewhere", "question": "What is a watt?", "kind": "everyone"})
        await self.call("POST", f"/api/flows/{out['flow']['id']}/go", {})
        g = await self.finished(out["flow"]["id"], summary=False)                    # the other flow finishes while the check hangs
        self.assertEqual(g["status"], "done")
        f = await self.flow(fid)
        self.assertEqual([(r["step"], r["status"]) for r in f["replies"]], [(0, "done"), (1, "done")])   # the debate waits for the verdict
        self.assertTrue(f["challenges"]["1"]["pending"])
        release.set()
        f = await self.finished(fid)
        self.assertEqual([(r["step"], r["status"]) for r in f["replies"]], [(0, "done"), (1, "redo"), (1, "done"), (2, "done"), (3, "done")])
        self.assertIn("Pi's model says it mostly agreed", f["replies"][1]["note"])
        self.assertEqual(len([p for _, p in self.turns() if "mostly agreed with it" in p]), 1)

    async def test_what_changed_lists_added_and_dropped_claims(self):
        self.answer_text = {"claude": "Nuclear gives steady power all day and night. Solar panels last about thirty years.",
                            "reply": "## Revised answer\nNuclear gives steady power all day and night. Waste storage is still an unsolved problem."}
        self.challenge = ["## Flaws\n1. It ignores the nuclear waste problem completely.\n2. It gives no source for panel lifetimes.\n"]
        fid, _ = await self.debate()
        f = await self.finished(fid)
        self.assertEqual(f["what_changed"]["added"], ["Waste storage is still an unsolved problem."])
        self.assertEqual(f["what_changed"]["dropped"], ["Solar panels last about thirty years."])


class AuditTests(Base):
    async def test_an_audit_at_the_end_marks_each_claim_and_never_counts_an_invented_quote(self):
        await self.member("Kits", "Alpha", kind="brain", target="cli:claude")
        self.audit_reply = {"claims": [
            {"claim": "120 kits were given out", "verdict": "supported", "quote": "Kind Koalas gave out 120 hygiene kits in 2026.", "source": "Facts block"},
            {"claim": "The kits reached 900 students", "verdict": "supported", "quote": "The kits reached 900 students.", "source": "Facts block"},
            {"claim": "The program began in 2019", "verdict": "unsupported", "quote": "", "source": ""}]}
        fid, _ = await self.start("Kits", "everyone", question="How many kits did we give out?", picks={"audit": True}, facts=FACTS)
        await self.finished(fid)
        f = await self.audited(fid)
        a = f["audit"]
        self.assertEqual(a["state"], "done", a)
        self.assertEqual([x["verdict"] for x in a["claims"]], ["supported", "unsupported", "unsupported"])
        self.assertEqual(a["claims"][0]["source"], "Facts block")
        self.assertEqual(a["counts"], {"supported": 1, "unsupported": 2, "contradicted": 0, "total": 3})
        checker = [p for k, p in self.asked if "You check a final answer against its sources" in p][0]
        self.assertIn("<<<SOURCE: Facts block", checker)
        _, again = await self.call("POST", f"/api/flows/{fid}/audit", {})                        # can be run again on demand
        self.assertTrue(again["started"])

    async def test_the_grant_check_always_ends_with_an_audit_against_the_facts_only(self):
        await self.member("Grant", "Drafter", kind="brain", target="cli:claude")
        await self.member("Grant", "Funder", kind="brain", target="cli:gemini")
        self.answer_text = {"claude": "We served four schools. Our EIN is TODO(EIN)."}
        self.audit_reply = {"claims": [{"claim": "Four schools", "verdict": "supported", "quote": "The kits went to four schools in Wake County.", "source": "x"}]}
        fid, _ = await self.start("Grant", "grant", question="Describe your reach (100 words)", facts=FACTS)
        f = await self.audited(fid)
        self.assertEqual(f["audit"]["sources"], ["Facts block"])                   # drafts are not evidence
        self.assertEqual(f["audit"]["todos"], ["EIN"])
        self.assertEqual(f["audit"]["claims"][0]["verdict"], "supported")

    async def test_no_audit_unless_asked(self):
        await self.member("Plain", "Alpha", kind="brain", target="cli:claude")
        fid, _ = await self.start("Plain", "everyone")
        f = await self.finished(fid)
        self.assertIsNone(f["audit"])


class DeepBriefTests(Base):
    async def two(self, project="Sleep2"):
        a = await self.member(project, "Alpha", kind="brain", target="cli:claude")
        b = await self.member(project, "Bravo", kind="brain", target="cli:codex")
        return a, b

    async def test_a_deep_brief_runs_its_rounds_cites_sources_takes_a_steer_and_lands_in_the_notebook(self):
        a, b = await self.two()
        self.assertEqual(flows.recommend("Brief me on teen sleep, with sources", 2)[0], "deepbrief")
        st, out = await self.call("POST", "/api/flows", {"project": "Sleep2", "question": "How much sleep do teens need?", "kind": "deepbrief", "picks": {"first": a}})
        f = out["flow"]
        self.assertEqual([s["label"] for s in f["steps"]], ["Picks 3-4 viewpoints", "Asks questions for each viewpoint", "Research round 1",
                                                             "Follow-up round 2", "Writes the outline", "Writes the sections", "Puts the brief together"])
        self.assertEqual((f["calls"]["planned"], f["calls"]["max"]), (11, 12))     # shown before Go
        self.gate.clear()
        fid = f["id"]
        self.asked.clear()
        await self.call("POST", f"/api/flows/{fid}/go", {})
        st, got = await self.call("POST", f"/api/flows/{fid}/steer", {"text": "Focus on high-school students"})
        self.assertEqual(st, 200, got)
        self.gate.set()
        f = await self.finished(fid)
        self.assertEqual(f["status"], "done", f.get("error"))
        self.assertLessEqual(f["calls"]["used"], 12)
        self.assertEqual(f["calls"]["used"], 11)
        later = [p for k, p in self.turns() if k != "local" and "Propose 3 or 4" not in p]
        self.assertTrue(all("Focus on high-school students" in p for p in later))           # the steer reached every later step
        research = [p for _, p in self.turns() if "You are a researcher on a team" in p]
        self.assertEqual(len(research), 4)
        self.assertIn("do naps help?", research[2] + research[3])                       # round 2 answers the follow-ups
        self.assertEqual(len(f["brief"]["perspectives"]), 3)
        self.assertEqual(len(f["brief"]["rounds"]["1"]), 4); self.assertEqual(len(f["brief"]["rounds"]["2"]), 2)
        text = f["brief"]["text"]
        self.assertIn("[S1]", text); self.assertIn("## Sources", text); self.assertIn("- [S1] Alpha, research round 1", text)
        self.assertTrue(f["brief"]["saved"])
        with closing(sqlite3.connect(pi.DB_FILE)) as c:
            c.row_factory = sqlite3.Row
            nb = c.execute("SELECT text, source FROM notebook WHERE project = 'Sleep2'").fetchall()
            self.assertIn(f"deep brief {fid}", [r["source"] for r in nb])
            note = c.execute("SELECT text FROM notes WHERE id = ?", (f["brief"]["saved"],)).fetchone()["text"]
            self.assertTrue(note.startswith("# Deep Brief:"))
        st, out = await self.call("POST", f"/api/flows/{fid}/steer", {"text": "too late"})
        self.assertNotEqual(st, 200)

    async def test_the_budget_is_hard_rounds_are_skipped_to_fit_it(self):
        a, b = await self.two("Tight")
        fid, out = await self.start("Tight", "deepbrief", question="How much sleep do teens need?", picks={"first": a, "max_calls": 2})
        self.assertEqual(out["flow"]["calls"]["max"], deepbrief.BUDGET_MIN)                  # clamped up to the smallest workable budget
        f = await self.finished(fid)
        self.assertEqual(f["status"], "done", f.get("error"))
        self.assertLessEqual(f["calls"]["used"], deepbrief.BUDGET_MIN)
        self.assertIn("budget", f["skipped"]["2"])
        self.assertTrue(f["brief"]["text"])

    async def test_stop_ends_a_deep_brief(self):
        a, b = await self.two("Halt")
        self.gate.clear()
        fid, _ = await self.start("Halt", "deepbrief", picks={"first": a})
        await self.call("POST", f"/api/flows/{fid}/stop", {})
        self.gate.set()
        await asyncio.sleep(0.4)
        f = await self.flow(fid)
        self.assertEqual(f["status"], "stopped")
        self.assertEqual([r["step"] for r in f["replies"]], [0])


if __name__ == "__main__":
    unittest.main()
