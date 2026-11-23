# Ideas board tests: goal, seed, branch, cross, the jury and its medals, evolve, briefs.
# The brain is a fake that answers by what it's asked; no model and no subscription is touched.

import asyncio
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["HUB_TOKEN"] = "test-token"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hub"))
sys.path.insert(0, str(ROOT / "pi"))

from aiohttp import ClientSession  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

import app as pi  # noqa: E402
import brain  # noqa: E402
import ideas  # noqa: E402


class MedalTests(unittest.TestCase):
    def test_medals_are_worked_out_in_code(self):
        self.assertEqual([ideas.medal_for(n) for n in (8, 9, 10, 11, 12, 13, 15)], ["", "bronze", "bronze", "silver", "silver", "gold", "gold"])

    def test_scores_are_clamped_to_1_to_5(self):
        self.assertEqual([ideas.clip(x) for x in (9, 0, "4", None, "x")], [5, 1, 4, 0, 0])

    def test_tournament_needs_two_judged_ideas_and_prefers_strong_ones(self):
        self.assertIsNone(ideas.pick_parents([{"id": 1, "score": 12}, {"id": 2, "score": 0}]))
        pool = [{"id": i, "score": s} for i, s in enumerate([15, 14, 3, 3, 3, 3], 1)]
        rng = random.Random(4)
        wins = sum(1 for _ in range(60) if {p["id"] for p in ideas.pick_parents(pool, rng)} & {1, 2})
        self.assertGreater(wins, 45)
        a, b = ideas.pick_parents(pool, rng)
        self.assertNotEqual(a["id"], b["id"])


    def test_replies_in_slightly_different_shapes_still_work(self):
        self.assertEqual(brain.parse_json('[{"title":"A","text":"x"}]'), {"_list": [{"title": "A", "text": "x"}]})
        self.assertEqual(brain.parse_json('Here:\n```json\n{"ideas": []}\n```\nHope that helps {really}'), {"ideas": []})
        self.assertEqual([d["title"] for d in ideas.clean_drafts({"_list": [{"title": "A", "text": "x"}]}, 3)], ["A"])
        self.assertEqual([d["title"] for d in ideas.clean_drafts({"title": "Solo", "text": "one idea, no wrapper"}, 3)], ["Solo"])
        self.assertEqual([d["title"] for d in ideas.clean_drafts({"ideas": {"title": "Dict", "text": "not a list"}}, 3)], ["Dict"])


class BoardFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        pi.DB_FILE, pi.CONFIG_FILE = t / "memory.db", t / "config.json"
        self.scores, self.asked, self.down = [(5, 4, 4)], [], False

        async def fake(app, cfg, system, user, as_json=False, images=None, **kw):
            self.asked.append((system, user))
            if self.down: return None
            if "strict, fair jury" in system:
                n = user.count("\n") - 2
                o, f, i = self.scores[0]
                return {"verdicts": [{"n": k, "originality": o, "feasibility": f, "impact": i, "reason": "Clear and doable.", "keywords": ["sleep", "memory"]} for k in range(1, n + 1)]}
            if "short, plain title" in system: return {"title": "Nap tracker"}
            if "Branch this idea" in system: return {"ideas": [{"title": f"Take {k}", "text": f"A different take number {k}."} for k in (1, 2, 3)] + [{"title": "empty", "text": ""}]}
            if "Cross these two ideas" in system: return {"ideas": [{"title": "Hybrid", "text": "Needs both parents."}]}
            if "project brief" in system: return "What it is: a nap tracker.\nFirst 5 steps: build, test, measure, share, improve."
            return {}
        self._orig = brain.organizer; brain.organizer = fake
        pi.CFG.update(hub_url="http://127.0.0.1:9", hub_token="test-token", llm_url="http://127.0.0.1:9", brain_dir=str(t / "brain"),
                      backup_dir=str(t / "backups"), warm_up=False, worker_idle=0.05, connector_tick=3600, pi_token="")
        self.server = TestServer(pi.make_app()); await self.server.start_server()
        self.base = str(self.server.make_url("")).rstrip("/")
        self.http = ClientSession()

    async def asyncTearDown(self):
        brain.organizer = self._orig
        await self.http.close(); await self.server.close(); self.tmp.cleanup()

    async def call(self, method, path, body=None):
        async with self.http.request(method, self.base + path, json=body) as r:
            return r.status, await r.json(content_type=None)

    async def settled(self):
        for _ in range(300):
            _, v = await self.call("GET", "/api/ideas?project=Fair")
            if not v["working"]: return v
            await asyncio.sleep(0.03)
        self.fail("steps never finished")

    async def start(self):
        await self.call("POST", "/api/ideas/goal", {"project": "Fair", "goal": "Win the science fair with a sleep study"})
        await self.call("POST", "/api/ideas/seed", {"project": "Fair", "text": "Track naps with a phone and test recall after"})
        return await self.settled()

    async def test_goal_is_needed_first(self):
        st, out = await self.call("POST", "/api/ideas/seed", {"project": "Fair", "text": "an idea"})
        self.assertNotEqual(st, 200); self.assertIn("Set a goal", out["error"])

    async def test_seed_is_titled_judged_and_given_a_medal(self):
        v = await self.start()
        i = v["ideas"][0]
        self.assertEqual((i["title"], i["score"], i["medal"], i["kind"], i["made_by"]), ("Nap tracker", 13, "gold", "seed", "This Pi"))
        self.assertEqual((i["reason"], i["keywords"]), ("Clear and doable.", ["sleep", "memory"]))
        jury = next(u for s, u in self.asked if "strict, fair jury" in s)
        self.assertIn("Goal: Win the science fair", jury)                  # ideas are judged against the board's goal
        self.assertEqual(v["engines"], [{"id": "local", "label": "This Pi (quick, basic)"}])   # PC off: only the Pi is offered

    async def test_branch_cross_and_lineage(self):
        v = await self.start(); seed = v["ideas"][0]["id"]
        self.scores[0] = (3, 3, 3)
        await self.call("POST", f"/api/ideas/{seed}/branch", {})
        v = await self.settled()
        kids = [i for i in v["ideas"] if i["kind"] == "branch"]
        self.assertEqual((len(kids), kids[0]["parents"], kids[0]["medal"]), (3, [seed], "bronze"))      # the empty draft was dropped
        self.assertEqual(v["ideas"][0]["id"], seed)                                                         # best score first
        st, out = await self.call("POST", "/api/ideas/cross", {"a": seed, "b": seed})
        self.assertNotEqual(st, 200)
        await self.call("POST", "/api/ideas/cross", {"a": seed, "b": kids[0]["id"]})
        v = await self.settled()
        hybrid = next(i for i in v["ideas"] if i["kind"] == "cross")
        self.assertEqual((hybrid["title"], sorted(hybrid["parents"])), ("Hybrid", sorted([seed, kids[0]["id"]])))

    async def test_evolve_is_one_step_per_tap(self):
        v = await self.start()
        st, out = await self.call("POST", "/api/ideas/evolve", {"project": "Fair"})
        self.assertNotEqual(st, 200); self.assertIn("at least two", out["error"])
        await self.call("POST", "/api/ideas/seed", {"project": "Fair", "text": "Compare caffeine and naps"})
        await self.settled()
        await self.call("POST", "/api/ideas/evolve", {"project": "Fair"})
        v = await self.settled()
        before = len(v["ideas"])
        self.assertGreater(before, 2)
        await asyncio.sleep(0.4)                                       # nothing keeps breeding by itself
        _, v = await self.call("GET", "/api/ideas?project=Fair")
        self.assertEqual(len(v["ideas"]), before)

    async def test_brief(self):
        v = await self.start(); seed = v["ideas"][0]["id"]
        await self.call("POST", f"/api/ideas/{seed}/brief", {})
        v = await self.settled()
        self.assertTrue(v["ideas"][0]["has_brief"])
        _, b = await self.call("GET", f"/api/ideas/{seed}/brief")
        self.assertIn("First 5 steps", b["brief"])

    async def test_pi_model_not_ready_waits_instead_of_failing(self):
        await self.call("POST", "/api/ideas/goal", {"project": "Fair", "goal": "g"})
        self.down = True
        await self.call("POST", "/api/ideas/seed", {"project": "Fair", "text": "x"})
        await asyncio.sleep(0.5)
        _, v = await self.call("GET", "/api/ideas?project=Fair")
        self.assertEqual((v["working"], v["problem"], v["ideas"]), (1, "", []))

    async def test_subscription_problem_is_shown_and_can_be_dismissed(self):
        await self.call("POST", "/api/ideas/goal", {"project": "Fair", "goal": "g"})
        await self.call("POST", "/api/ideas/seed", {"project": "Fair", "text": "x", "engine": "cli:claude"})   # the PC hub is unreachable in this test
        v = await self.settled()
        self.assertIn("Can't reach the hub", v["problem"])
        await self.call("POST", f"/api/ideas/problem/{v['problem_id']}/dismiss", {})
        _, v = await self.call("GET", "/api/ideas?project=Fair")
        self.assertEqual(v["problem"], "")


if __name__ == "__main__":
    unittest.main()
