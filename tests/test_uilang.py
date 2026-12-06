# Answer cards in the office's UI language: the Pi's copy of the library stays identical to the office's, the assistant's
# briefing teaches the language only to a brain that can write it, and a card's script is never read aloud.
# The drawing side is tested in tests/uilang_ui_test.js (node). Nothing real is contacted.

import importlib.util
import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))
from test_assistant import Script, say  # noqa: E402
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import sync_uilang  # noqa: E402
import uiprompt  # noqa: E402

OFFICE_HERE = sync_uilang.drift() is not None
CARD = 'root = Card([CardHeader("Due"), Stat("Tests", 2)])'


def office_uilang():
    spec = importlib.util.spec_from_file_location("office_uilang", sync_uilang.OFFICE / "uilang.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CopyTests(unittest.TestCase):
    @unittest.skipUnless(OFFICE_HERE, "the office folder isn't on this machine (on the Pi itself)")
    def test_the_copies_match_the_office_files(self):
        self.assertEqual(sync_uilang.drift(), [], "run: hub\\.venv\\Scripts\\python tools\\sync_uilang.py")

    @unittest.skipUnless(OFFICE_HERE, "the office folder isn't on this machine")
    def test_the_prompt_is_the_office_prompt_word_for_word(self):
        office = office_uilang()
        for style in ("chat", "compact", "dashboard"):
            self.assertEqual(uiprompt.prompt_for(style), office.prompt_for(style), style)

    def test_drift_is_caught(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            office, copy = Path(t) / "office", Path(t) / "copy"
            (office / "web").mkdir(parents=True); copy.mkdir()
            for name, src in sync_uilang.FILES.items():
                (office / src).write_bytes(b"x\n"); (copy / name).write_bytes(b"x\r\n")       # line endings alone are not drift
            self.assertEqual(sync_uilang.drift(office, copy), [])
            (copy / "uilang_spec.json").write_bytes(b"y\n")
            (copy / "uilang.css").unlink()
            self.assertEqual(sorted(sync_uilang.drift(office, copy)), ["uilang.css", "uilang_spec.json"])
            self.assertIsNone(sync_uilang.drift(Path(t) / "nowhere", copy))

    def test_the_copy_on_the_pi_is_complete(self):
        names = {c["name"] for c in uiprompt.spec()["components"]}
        self.assertTrue({"Card", "Table", "BarChart", "FollowUps", "Button", "Form"} <= names)
        js = (ROOT / "pi" / "ui" / "vendor" / "uilang" / "uilang.js").read_text(encoding="utf-8")
        start, end = js.index("/*SPEC-BEGIN*/") + len("/*SPEC-BEGIN*/"), js.index("/*SPEC-END*/")
        self.assertEqual(json.loads(js[start:end]), uiprompt.spec(), "the library's own copy of the spec matches the spec file")


class PlainTests(unittest.TestCase):
    def test_a_card_is_never_part_of_the_words(self):
        self.assertEqual(uiprompt.plain("Two things are due.\n\n```ui\n" + CARD + "\n```"), "Two things are due.")
        self.assertEqual(uiprompt.plain("Here.\n```UI\n" + CARD + "\n```\nChanged on the hub: x."), "Here.\n\nChanged on the hub: x.")
        self.assertEqual(uiprompt.plain("Cut off.\n```ui\nroot = Card(["), "Cut off.")
        self.assertEqual(uiprompt.plain(CARD), "")                                          # a bare script, the office's form
        self.assertEqual(uiprompt.plain("x = 3 is fine"), "x = 3 is fine")
        self.assertEqual(uiprompt.plain("Code:\n```python\nroot = 1\n```"), "Code:\n```python\nroot = 1\n```")

    def test_who_gets_the_language(self):
        own, online = {"own": True}, {"own": False}
        self.assertTrue(uiprompt.wanted({}, online))
        self.assertFalse(uiprompt.wanted({}, own))                                          # the Pi's small model: too much for it
        self.assertTrue(uiprompt.wanted({"uilang_local": True}, own))
        self.assertFalse(uiprompt.wanted({"uilang": False}, online))

    def test_the_hub_note_keeps_the_rules(self):
        part = uiprompt.system_part()
        self.assertIn("```ui", part)
        self.assertIn("tap", part)                                                         # forms never skip the tap-to-confirm
        self.assertIn("The screen is small", part)                                         # the spec's compact style
        self.assertIn("COMPONENTS", part)


class BriefingTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k, "") for k in ("assistant_url", "assistant_model", "assistant_key", "uilang", "uilang_local")}

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    async def ask(self, reply="ok"):
        b = assistant.chat = Script(say(reply))
        st, out = await self.call("POST", "/api/assistant", {"text": "what's due this week?", "brain_only": True})
        self.assertEqual(st, 200, out)
        return b.seen[0][0]["content"], out

    async def test_an_online_brain_is_taught_the_language_and_its_card_comes_back_whole(self):
        pi.CFG.update(assistant_url="https://example.invalid/v1", assistant_model="m", assistant_key="k", uilang="", uilang_local="")
        answer = "Two things are due.\n\n```ui\n" + CARD + "\n```"
        system, out = await self.ask(answer)
        self.assertTrue(system.startswith(assistant.SYSTEM))
        self.assertIn("RICH ANSWERS", system)
        self.assertIn(uiprompt.prompt_for("compact"), system)
        self.assertEqual(out["reply"], answer)                                             # the sheet draws it (hub-uilang.js)

    async def test_the_pis_own_brain_and_a_switched_off_hub_are_not(self):
        pi.CFG.update(assistant_url="", assistant_model="", assistant_key="", uilang="", uilang_local="")
        system, _ = await self.ask()
        self.assertEqual(system, assistant.SYSTEM)
        pi.CFG.update(assistant_url="https://example.invalid/v1", assistant_model="m", assistant_key="k", uilang=False)
        system, _ = await self.ask()
        self.assertNotIn("RICH ANSWERS", system)

    async def test_a_card_is_never_read_aloud_on_the_speaker(self):
        said = []
        keep = (pi.bluetooth_sink, pi.say_aloud, shutil.which)

        async def sink():
            return "speaker"

        async def say_aloud(app, text, s):
            said.append(text)
        pi.bluetooth_sink, pi.say_aloud = sink, say_aloud
        shutil.which = lambda name: "/usr/bin/" + name
        try:
            st, out = await self.call("POST", "/api/speak", {"text": "Two things are due.\n```ui\n" + CARD + "\n```"})
            self.assertEqual((st, out["spoken"]), (200, True))
            st, out = await self.call("POST", "/api/speak", {"text": CARD})
            self.assertEqual(out, {"spoken": False, "reason": "Nothing to say"})
        finally:
            pi.bluetooth_sink, pi.say_aloud, shutil.which = keep
        self.assertEqual(said, ["Two things are due."])

    async def test_the_library_is_served_but_nothing_else_from_its_folder(self):
        async with self.http.get(self.base + "/vendor/uilang/uilang.js") as r:
            self.assertEqual(r.status, 200)
            self.assertIn("UiLang", await r.text())
        async with self.http.get(self.base + "/vendor/uilang/uilang.css") as r:
            self.assertEqual(r.status, 200)
        async with self.http.get(self.base + "/vendor/uilang/uilang_spec.json") as r:
            self.assertEqual(r.status, 404)


if __name__ == "__main__":
    unittest.main()
