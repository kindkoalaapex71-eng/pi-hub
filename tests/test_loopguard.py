# Loop guard and memory redaction: a brain stuck asking for the same thing is stopped (and says so), and secret-looking
# text never goes into memory. The brain is a stand-in that plays back scripted tool calls. Everything is made up.

import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import brain  # noqa: E402
import dreams  # noqa: E402
import loopguard  # noqa: E402
import secretish  # noqa: E402


def calls(*pairs):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(pairs)]}


class GuardRules(unittest.TestCase):
    def test_third_same_call_with_same_answer_is_refused(self):
        g = loopguard.Guard()
        self.assertEqual(g.blocked("whats_due", {}), "")
        g.saw("whats_due", {}, {"due": []})
        self.assertEqual(g.blocked("whats_due", {}), "")
        g.saw("whats_due", {}, {"due": []})
        why = g.blocked("whats_due", {}, "checking what's due")
        self.assertIn("third time", why); self.assertIn("checking what's due", why)
        self.assertEqual(g.stopped, why)

    def test_a_changed_answer_or_other_arguments_keep_it_going(self):
        g = loopguard.Guard()
        g.saw("list_tasks", {}, ["a"]); g.saw("list_tasks", {}, ["a", "b"])
        self.assertEqual(g.blocked("list_tasks", {}), "")                     # the answer moved on
        g.saw("search", {"q": "x"}, "nothing"); g.saw("search", {"q": "x"}, "nothing")
        self.assertEqual(g.blocked("search", {"q": "y"}), "")                 # a different question
        self.assertNotEqual(g.blocked("search", {"q": "x"}), "")
        self.assertEqual(loopguard.call_key("a", {"x": 1, "y": 2}), loopguard.call_key("a", {"y": 2, "x": 1}))

    def test_timings_in_output_dont_count_as_a_new_answer(self):
        a = "FAILED test_x (0.31s) at 10:42:01, object at 0x7f00aa"
        b = "FAILED test_x (0.29s) at 10:44:13, object at 0x7f11bb"
        self.assertEqual(loopguard.digest(a), loopguard.digest(b))
        self.assertNotEqual(loopguard.digest("3 failed"), loopguard.digest("2 failed"))

    def test_history_survives_json(self):
        g = loopguard.Guard()
        g.saw("check", {"check": "t"}, "boom"); g.saw("check", {"check": "t"}, "boom")
        again = loopguard.Guard(json.loads(json.dumps(g.history)))
        self.assertNotEqual(again.blocked("check", {"check": "t"}), "")


class SecretRules(unittest.TestCase):
    def test_secrets_are_spotted(self):
        cases = {
            "my card is 4111 1111 1111 1111": "a card number",
            "card 4242-4242-4242-4242 exp 12/28": "a card number",
            "my password is hunter2!": "a password",
            "School portal password: Tr0ub4dor&3": "a password",
            "my pin is 4821": "a password",
            "the api key is sk-proj-abcdefghijklmnop1234": "an API key or token",
            "ghp_abcdefghijklmnopqrstuvwxyz0123456789": "an API key or token",
            "slack xoxb-1234567890-abcdefghij": "an API key or token",
            "AKIAIOSFODNN7EXAMPLE": "an API key or token",
            "token: 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08": "an API key or token",
            "use aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gH2 for the bot": "an API key or token",
            "SSN 123-45-6789": "a social security number",
            "his social security number is 123456789": "a social security number",
        }
        for text, what in cases.items():
            self.assertEqual(secretish.why_secret(text), what, text)

    def test_normal_facts_are_fine(self):
        for text in ("Mr. Lee wants MLA format", "the bio test is on chapter 4", "my locker is 1123, combo 12-34-56",
                     "call mom at 919-555-1234", "the password is required for the portal", "I always forget my password is the problem",
                     "order 1234567812345678 shipped", "ISBN 9780306406157", "class doc https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit",
                     "test_keep_going_until_checks_pass_feeds_back", "AP Bio lab report due 12/3 at 11:59pm", ""):
            self.assertEqual(secretish.why_secret(text), "", text)

    def test_luhn(self):
        self.assertTrue(secretish.luhn("4111111111111111"))
        self.assertFalse(secretish.luhn("4111111111111112"))


class StoppedLoops(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat, self.real_llm, self.real_tool = assistant.chat, brain.llm_chat, pi.run_tool
        self.keep = {k: pi.CFG.get(k) for k in ("assistant_auto", "assistant_url")}
        pi.CFG.update(assistant_auto=True, assistant_url="")
        self.script, self.seen = [], []

        async def fake(app, cfg, messages, tools=None, **k):
            self.seen.append(messages)
            if not self.script:
                raise assistant.AssistantError("the script ran out")
            step = self.script.pop(0)
            return (step if isinstance(step, dict) else {"content": step}), {"prompt_tokens": 1, "completion_tokens": 1}
        assistant.chat = fake

    async def asyncTearDown(self):
        assistant.chat, brain.llm_chat, pi.run_tool = self.real_chat, self.real_llm, self.real_tool
        for k, v in self.keep.items():
            if v is None:
                pi.CFG.pop(k, None)
            else:
                pi.CFG[k] = v
        await super().asyncTearDown()

    async def test_the_assistant_stops_a_brain_going_round_in_circles_and_says_so(self):
        self.script = [calls(("list_tasks", {}))] * 6 + ["never reached"]
        st, out = await self.call("POST", "/api/assistant", {"text": "what's on my list", "brain_only": True})
        self.assertEqual(st, 200, out)
        self.assertIn("I stopped there", out["reply"]); self.assertIn("third time", out["reply"])
        self.assertTrue(out["loop_stopped"])
        self.assertEqual(len(self.seen), 3)                      # two real calls, the third asked for and refused, then no more brain turns
        self.assertEqual(len(self.script), 4)

    async def test_a_loop_that_makes_progress_is_left_alone(self):
        self.script = [calls(("list_tasks", {})), calls(("add_task", {"title": "poster board"})), calls(("list_tasks", {})),
                       calls(("add_task", {"title": "glue"})), calls(("list_tasks", {})), "Added two to-dos."]
        st, out = await self.call("POST", "/api/assistant", {"text": "add poster board and glue", "brain_only": True})
        self.assertEqual(st, 200, out)
        self.assertTrue(out["reply"].startswith("Added two to-dos.")); self.assertNotIn("I stopped there", out["reply"]); self.assertEqual(out.get("loop_stopped", ""), "")

    async def test_the_organizer_agent_loop_is_guarded_too(self):
        ran = []

        async def llm(app, cfg, messages, tools=None, timeout=0):
            return calls(("search_memory", {"query": "bio"}))

        async def tool(app, name, args, project, tabs):
            ran.append(name)
            return [{"id": 1, "text": "same"}]
        brain.llm_chat, pi.run_tool = llm, tool
        out = await pi.run_agent(None, "find my bio notes", "General", [], max_rounds=5)
        self.assertEqual(len(ran), 2)
        self.assertIn("I stopped there", out["reply"]); self.assertTrue(out["loop_stopped"])


class NoSecretsInMemory(Base):
    async def test_remember_refuses_secrets_and_keeps_normal_facts(self):
        with pi.db() as c:
            with self.assertRaises(assistant.AssistantError) as e:
                assistant.remember(c, "my school password is Tr0ub4dor&3")
            self.assertIn("looks like a password", str(e.exception))
            for bad in ("card 4111 1111 1111 1111", "key sk-abcdefghijklmnopqrstu123", "SSN 123-45-6789"):
                self.assertRaises(assistant.AssistantError, assistant.remember, c, bad)
            assistant.remember(c, "Mr. Lee wants MLA format", "English")
            self.assertEqual([m["text"] for m in assistant.memory(c)], ["Mr. Lee wants MLA format"])

    async def test_typed_remember_says_why_it_didnt_save(self):
        st, out = await self.call("POST", "/api/assistant", {"text": "remember my wifi password is purple-Monkey-77"})
        self.assertEqual(st, 200, out)
        self.assertIn("didn't save it", json.dumps(out))
        st, out = await self.call("POST", "/api/assistant", {"text": "remember the chem lab is in room 214"})
        with pi.db() as c:
            self.assertEqual([m["text"] for m in assistant.memory(c)], ["the chem lab is in room 214"])

    async def test_dream_lessons_and_notebook_findings_skip_secrets(self):
        with pi.db() as c:
            n = dreams.file_candidates(c, [{"sig": "s1", "kind": "style", "text": "Hari likes short answers", "evidence": []},
                                           {"sig": "s2", "kind": "style", "text": "Hari's password is hunter22", "evidence": []}], now=time.time())
            self.assertEqual(n, 1)
            self.assertEqual([r["text"] for r in c.execute("SELECT text FROM dream_lessons")], ["Hari likes short answers"])


if __name__ == "__main__":
    unittest.main()
