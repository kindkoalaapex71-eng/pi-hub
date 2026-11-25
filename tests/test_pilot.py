# Pilot: the assistant does what it's told without a tap, has the whole hub as tools, and takes its own turns.
# The brain is a stand-in that plays back scripted tool calls. Everything is made up.

import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import pilot  # noqa: E402
import planner  # noqa: E402
import watcher  # noqa: E402


def calls(*pairs):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(pairs)]}


class PilotTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k) for k in ("assistant_auto", "autopilot_on", "lookout_on", "lookout_brain", "assistant_url", "bedtime", "pc_mac")}
        pi.CFG.update(assistant_auto=True, autopilot_on=True, lookout_on=True, lookout_brain=True, assistant_url="", bedtime="22:00", pc_mac="")
        self.script, self.seen = [], []

        async def fake(app, cfg, messages, tools=None, **k):
            self.seen.append({"tools": [t["function"]["name"] for t in tools or []], "messages": messages})
            if not self.script:
                raise assistant.AssistantError("the script ran out")
            step = self.script.pop(0)
            return (step if isinstance(step, dict) else {"content": step}), {"prompt_tokens": 10, "completion_tokens": 5}
        assistant.chat = fake
        await self.call("POST", "/api/projects", {"name": "Calculus", "kind": "school"})
        self.now = time.time()

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        for k, v in self.keep.items():
            if v is None:
                pi.CFG.pop(k, None)
            else:
                pi.CFG[k] = v
        await super().asyncTearDown()

    def tool_replies(self):
        return [json.loads(m["content"]) for m in self.seen[-1]["messages"] if m["role"] == "tool"]

    async def test_one_instruction_becomes_several_real_changes(self):
        self.script = [calls(("add_deadline", {"title": "Unit 5 test", "due": "friday", "project": "Calculus", "kind": "exam"}), ("set_reminder", {"text": "Start reviewing unit 5", "when": "tomorrow at 5pm"}),
                             ("make_rule", {"name": "Evening plan", "when_kind": "time", "when_arg": "19:00 weekdays", "steps": ["plan tonight"]}), ("run_command", {"text": "todo: buy poster board"})),
                       "Done. I added the test, a reminder, an evening rule and the to-do."]
        st, out = await self.call("POST", "/api/assistant", {"text": "set me up for the unit 5 test on friday and get poster board on my list", "brain_only": True})
        self.assertEqual((st, out["proposals"]), (200, []))                                                   # nothing waits for a tap
        self.assertEqual(len(out["did"]), 4, out["did"])
        with pi.db() as c:
            self.assertEqual([d["title"] for d in planner.deadlines(c)], ["Unit 5 test"])
            self.assertEqual([r["text"] for r in assistant.reminders(c)], ["Start reviewing unit 5"])
            self.assertEqual([r["name"] for r in watcher.rules(c)], ["Evening plan"])
            self.assertEqual([t["title"] for t in planner.tasks(c)["next"]], ["buy poster board"])
            log = [r for r in watcher.activity(c) if r["who"] == "assistant"]
            self.assertEqual(len(log), 4)
            self.assertTrue(all(r["can_undo"] for r in log))
            first = next(r for r in log if "deadline" in r["what"])
        self.assertIn("make_rule", self.seen[0]["tools"])
        self.assertIn("Nothing waits for a tap", self.seen[0]["messages"][0]["content"])
        st, d = await self.call("POST", "/api/lookout/undo", {"id": first["id"]})
        with pi.db() as c:
            self.assertEqual(planner.deadlines(c), [])                                                        # one tap takes it back

    async def test_it_drives_the_screen_and_hears_about_mistakes(self):
        self.script = [calls(("run_command", {"text": "timer 20"}), ("open_app", {"name": "lookout"}), ("open_app", {"name": "spaceship"}), ("show_screen", {"realm": "school", "project": "calculus"}),
                             ("run_command", {"text": "launch the rockets"}), ("change_setting", {"key": "bedtime", "value": "22:30"}), ("change_setting", {"key": "assistant_key", "value": "x"})),
                       "Timer started and Lookout is open."]
        st, out = await self.call("POST", "/api/assistant", {"text": "start a 20 minute timer and open the lookout", "brain_only": True, "apps": [["lookout", "Lookout"], ["macros", "Macros"]]})
        self.assertEqual(out["ui"], [{"timer": out["ui"][0]["timer"]}, {"app": "lookout"}, {"route": ["school", "Calculus"]}])
        got = self.tool_replies()
        self.assertIn("No app matches", got[2]["error"]); self.assertIn("isn't one of the instant commands", got[4]["error"]); self.assertIn("isn't a setting", got[6]["error"])
        self.assertEqual(pi.CFG["bedtime"], "22:30")
        self.assertEqual(out["did"], ["set bedtime to 22:30"])                                                # only what changed something is logged

    async def test_switched_off_it_asks_again(self):
        await self.call("POST", "/api/lookout/settings", {"auto": False})
        self.script = [calls(("add_deadline", {"title": "Unit 5 test", "due": "friday", "project": "Calculus"})), "It's waiting for your tap."]
        st, out = await self.call("POST", "/api/assistant", {"text": "add the unit 5 test for friday", "brain_only": True})
        self.assertEqual(len(out["proposals"]), 1)
        self.assertNotIn("make_rule", self.seen[0]["tools"])
        with pi.db() as c:
            self.assertEqual(planner.deadlines(c), [])

    async def test_autopilot_helps_but_cannot_reach_outside(self):
        with pi.db() as c:
            planner.add_deadline(c, "Calculus", "Unit 5 test", self.now + 3 * 86400, "exam")
        self.script = [calls(("wake_pc", {}), ("make_rule", {"name": "Sneaky", "when_kind": "due_in", "when_arg": "2", "steps": ["send turn-in {title}"]}), ("finish_deadline", {"words": "unit 5"}),
                             ("set_reminder", {"text": "Start reviewing unit 5", "when": "tomorrow at 5pm"}), ("make_rule", {"name": "Evening plan", "when_kind": "time", "when_arg": "19:00 weekdays", "steps": ["plan tonight"]})),
                       "I set a reminder to start reviewing and a rule to plan each evening, because the unit 5 test is in three days."]
        res = await pi.autopilot_run(self.pi_server.app, self.now)
        self.assertEqual(len(res["did"]), 2, res)
        self.assertTrue(set(self.seen[0]["tools"]) <= pilot.SELF_TOOLS)                                       # the outward and deleting tools aren't even offered
        got = self.tool_replies()
        self.assertTrue(all("error" in g for g in got[:3]), got[:3])                                          # waking the PC, a rule that sends, marking work done: all refused
        with pi.db() as c:
            self.assertEqual([r["name"] for r in watcher.rules(c)], ["Evening plan"])
            self.assertEqual(len(planner.deadlines(c)), 1)
            alert = next(a for a in watcher.alerts(c, self.now) if a["kind"] == "pilot")
            self.assertTrue(alert["title"].startswith("I went ahead and"))
            self.assertEqual(len([r for r in watcher.activity(c) if r["who"] == "autopilot" and r["can_undo"]]), 2)

    async def test_the_loop_gives_it_a_turn_and_nothing_is_fine(self):
        env = pi.lookout_env(self.pi_server.app)
        env["buzz"] = lambda level: None
        self.script = ["[]", "Nothing needs doing right now."]                                               # the second look, then its own turn
        await watcher.tick(self.pi_server.app, env, self.now, force_brain=True)
        with pi.db() as c:
            self.assertTrue(any(r["what"].startswith("Autopilot looked") for r in watcher.activity(c)))
        st, d = await self.call("POST", "/api/lookout/settings", {"autopilot": False})
        self.assertEqual(d["pilot"], {"auto": True, "autopilot": False, "said": d["pilot"]["said"]})
        self.script = ["[]"]
        await watcher.tick(self.pi_server.app, env, self.now + 60, force_brain=True)
        self.assertEqual(self.script, [])                                                                     # switched off: only the second look ran


if __name__ == "__main__":
    unittest.main()
