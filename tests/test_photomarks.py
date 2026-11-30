# Marked-up photos: boxes on a photo note, drawn by hand or by the brain that sees photos. The brain is a script.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_assistant import Script, say  # noqa: E402
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import photomarks  # noqa: E402

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


class CleanTests(unittest.TestCase):
    def test_boxes_are_kept_inside_the_photo(self):
        got = photomarks.clean([{"x": 0.9, "y": -1, "w": 0.5, "h": 0.2, "label": "  q 3 "}, {"x": "a"}, "junk", {"x": 0.1, "y": 0.1, "w": 0, "h": 0.5}])
        self.assertEqual(got, [{"x": 0.9, "y": 0.0, "w": 0.1, "h": 0.2, "label": "q 3", "by": "you"}])
        self.assertEqual(len(photomarks.clean([{"x": 0, "y": 0, "w": 0.1, "h": 0.1}] * 30)), photomarks.MAX_MARKS)

    def test_boxes_are_read_out_of_a_wordy_reply(self):
        self.assertEqual(photomarks.pull_boxes('Sure!\n```json\n{"boxes":[{"x":0.1}]}\n```'), [{"x": 0.1}])
        with self.assertRaises(photomarks.MarkError):
            photomarks.pull_boxes("I can't see it")


class MarkTests(Base):
    KEYS = ("assistant_url", "assistant_model", "assistant_key", "assistant_relay", "llm_vision", "photo_ocr")

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.real_chat = assistant.chat
        self.keep = {k: pi.CFG.get(k) for k in self.KEYS}
        pi.CFG.update({"assistant_url": "", "assistant_relay": False, "llm_vision": True, "photo_ocr": False})     # the words reader is tested in test_photoread
        assistant.chat = Script(say("Question 3: draw the circuit."))
        async with self.http.post(self.base + "/api/assistant/photo?project=General", data=PNG, headers={"Content-Type": "image/png"}) as r:
            self.note = (await r.json())["note"]

    async def asyncTearDown(self):
        assistant.chat = self.real_chat
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    async def test_the_photo_is_served_and_hand_drawn_boxes_are_saved(self):
        async with self.http.get(self.base + f"/api/photo/{self.note}") as r:
            self.assertEqual((r.status, r.content_type, await r.read()), (200, "image/png", PNG))
        st, info = await self.call("GET", f"/api/photo/{self.note}/marks")
        self.assertEqual((st, info["marks"], info["can_point"]), (200, [], True))
        st, out = await self.call("POST", f"/api/photo/{self.note}/marks", {"marks": [{"x": 0.2, "y": 0.3, "w": 0.4, "h": 0.1, "label": "Q3"}]})
        self.assertEqual([m["label"] for m in out["marks"]], ["Q3"])
        self.assertEqual((await self.call("GET", f"/api/photo/{self.note}/marks"))[1]["marks"][0]["x"], 0.2)
        with pi.db() as c:
            plain = c.execute("INSERT INTO notes (project, kind, text, created) VALUES ('General', 'note', 'no photo', 0)").lastrowid
        self.assertEqual((await self.call("GET", f"/api/photo/{plain}/marks"))[0], 404)
        self.assertEqual((await self.call("GET", "/api/photo/99999/marks"))[0], 404)

    async def test_point_at_asks_the_brain_and_draws_its_boxes(self):
        script = assistant.chat = Script(say('{"boxes":[{"label":"resistor","x":0.1,"y":0.2,"w":0.2,"h":0.1}]}'), say('{"boxes":[]}'))
        st, out = await self.call("POST", f"/api/photo/{self.note}/point", {"what": "the resistor"})
        self.assertEqual((st, out["found"], [m["label"] for m in out["marks"]]), (200, 1, ["resistor"]))
        sent = script.seen[0][1]["content"]
        self.assertEqual(sent[0]["text"], "Point at: the resistor")
        self.assertTrue(sent[1]["image_url"]["url"].startswith("data:image/png;base64,"))     # the photo itself went with it
        st, out = await self.call("POST", f"/api/photo/{self.note}/point", {"what": "a battery"})
        self.assertEqual((out["found"], len(out["marks"])), (0, 1))                          # nothing found: the old box stays
        self.assertIn("couldn't find", out["said"])

    async def test_the_small_brain_without_vision_cannot_point_and_says_why(self):
        pi.CFG.update(llm_vision=False)
        assistant.chat = Script()
        st, info = await self.call("GET", f"/api/photo/{self.note}/marks")
        self.assertFalse(info["can_point"])
        self.assertIn("Draw the boxes yourself", info["why"])
        st, err = await self.call("POST", f"/api/photo/{self.note}/point", {"what": "q3"})
        self.assertEqual(st, 400)
        self.assertEqual(assistant.chat.seen, [])                                             # nothing was sent


if __name__ == "__main__":
    unittest.main()
