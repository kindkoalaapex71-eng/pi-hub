# Words on photos, read on the Pi with indra-ocr: the words fill unread photo notes (so search finds them), "point at
# question 3" uses them with no brain, and inbox photos get sorted. The reader is a fake here; one test runs the real one.

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_assistant import Script  # noqa: E402
from test_brain import Base  # noqa: E402

import app as pi  # noqa: E402
import assistant  # noqa: E402
import photoread  # noqa: E402

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def line(text, y, x=0.05, w=0.6, h=0.04):
    return {"x": x, "y": y, "w": w, "h": h, "text": text, "conf": 0.95}


SHEET = [line("Chapter 4 review", 0.05), line("1. What is the powerhouse of the cell?", 0.15), line("2. Name the parts of a resistor circuit", 0.30),
         line("in series and in parallel.", 0.35), line("3. Draw the mitochondria and label it.", 0.50), line("Show your working.", 0.55),
         line("4. Bonus: photosynthesis equation", 0.70)]


class FindTests(unittest.TestCase):
    def test_a_question_number_boxes_the_whole_question(self):
        got = photoread.find_text(SHEET, "question 2")
        self.assertEqual(len(got), 1)
        self.assertAlmostEqual(got[0]["y"], 0.294, places=3)                                  # starts at line "2." ...
        self.assertAlmostEqual(got[0]["y"] + got[0]["h"], 0.396, places=3)                    # ... and takes its second line
        for ask in ("3", "Q3", "q 3", "#3", "problem 3?"):
            self.assertEqual(len(photoread.find_text(SHEET, ask)), 1, ask)
        self.assertEqual(photoread.find_text(SHEET, "question 9"), [])

    def test_words_are_found_even_smudged_or_plural(self):
        self.assertEqual(len(photoread.find_text(SHEET, "the mitochondria")), 1)
        self.assertEqual(len(photoread.find_text(SHEET, "mitochondrias")), 1)
        self.assertEqual(len(photoread.find_text(SHEET, "resistor")), 1)
        self.assertEqual(len(photoread.find_text(SHEET, "photosynthsis")), 1)                  # a letter missing
        self.assertEqual(photoread.find_text(SHEET, "battery"), [])
        self.assertEqual(photoread.find_text([], "cell"), [])

    def test_unread_placeholder_is_swapped_for_the_words(self):
        self.assertTrue(photoread.UNREAD.search("(This photo wasn't read: the small brain on the Pi can't read photos.)"))


class ReadTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.keep = {k: pi.CFG.get(k) for k in ("assistant_url", "assistant_relay", "llm_vision", "photo_ocr")}
        pi.CFG.update({"assistant_url": "", "assistant_relay": False, "llm_vision": False, "photo_ocr": True})
        self.real = (photoread.read_path, photoread.available, assistant.chat)
        self.reads = []

        def fake(path, threads=4):
            self.reads.append(Path(path).name)
            return {"text": "\n".join(l["text"] for l in SHEET), "lines": SHEET, "ms": 12}
        photoread.read_path = fake
        photoread.available = lambda: True
        assistant.chat = Script()

    async def asyncTearDown(self):
        photoread.read_path, photoread.available, assistant.chat = self.real
        pi.CFG.update(self.keep)
        await super().asyncTearDown()

    async def photo(self, project="General"):
        async with self.http.post(self.base + f"/api/assistant/photo?project={project}", data=PNG, headers={"Content-Type": "image/png"}) as r:
            return r.status, await r.json()

    async def test_a_photo_no_brain_can_read_gets_its_words_and_search_finds_it(self):
        st, out = await self.photo()
        self.assertEqual((st, out["read"], out["words"]), (200, False, True))
        self.assertEqual(assistant.chat.seen, [])                                             # no brain was asked
        with pi.db() as c:
            text = c.execute("SELECT text FROM notes WHERE id = ?", (out["note"],)).fetchone()["text"]
        self.assertIn(photoread.HEAD, text)
        self.assertIn("powerhouse of the cell", text)
        self.assertIn("![[", text)                                                            # the photo stays attached
        self.assertIn(out["note"], [n["id"] for n in pi.search_notes("mitochondria")])
        st, w = await self.call("GET", f"/api/photo/{out['note']}/words")
        self.assertEqual(len(w["words"]["lines"]), len(SHEET))

    async def test_point_at_uses_the_words_with_no_brain(self):
        st, out = await self.photo()
        st, info = await self.call("GET", f"/api/photo/{out['note']}/marks")
        self.assertEqual((info["can_point"], info["words"], info["by_brain"]), (True, True, False))
        st, got = await self.call("POST", f"/api/photo/{out['note']}/point", {"what": "question 3"})
        self.assertEqual((st, got["found"]), (200, 1))
        self.assertIn("words on the photo", got["said"])
        self.assertEqual(got["marks"][0]["label"], "question 3")
        st, got = await self.call("POST", f"/api/photo/{out['note']}/point", {"what": "a battery"})
        self.assertEqual((st, got["found"], len(got["marks"])), (200, 0, 1))                  # not there: says so, old box kept
        self.assertEqual(assistant.chat.seen, [])

    async def test_old_unread_photos_are_read_in_the_background(self):
        pi.CFG.update(photo_ocr=False)
        st, out = await self.photo()
        with pi.db() as c:
            self.assertIn("wasn't read", c.execute("SELECT text FROM notes WHERE id = ?", (out["note"],)).fetchone()["text"])
        pi.CFG.update(photo_ocr=True)
        self.assertEqual(await photoread.read_waiting(self.pi_server.app), 1)
        with pi.db() as c:
            text = c.execute("SELECT text FROM notes WHERE id = ?", (out["note"],)).fetchone()["text"]
        self.assertNotIn("wasn't read", text)
        self.assertIn(out["note"], [n["id"] for n in pi.search_notes("photosynthesis")])
        self.assertEqual(await photoread.read_waiting(self.pi_server.app), 0)                 # read once, not again

    async def test_without_indra_nothing_changes(self):
        photoread.available = lambda: False
        st, out = await self.photo()
        self.assertEqual((out["words"], self.reads), (False, []))
        st, info = await self.call("GET", f"/api/photo/{out['note']}/marks")
        self.assertFalse(info["can_point"])
        st, err = await self.call("POST", f"/api/photo/{out['note']}/words", {})
        self.assertEqual(st, 400)
        self.assertIn("install indra-ocr", err["error"])


@unittest.skipUnless(photoread.available(), "indra-ocr isn't installed")
class RealReaderTest(unittest.TestCase):
    def test_the_real_reader_reads_a_printed_sheet(self):
        import cv2
        import numpy as np
        img = np.full((500, 900, 3), 255, np.uint8)
        for i, t in enumerate(["1. What is 7 x 8?", "2. Name the powerhouse of the cell."]):
            cv2.putText(img, t, (40, 120 + i * 150), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sheet.png"
            cv2.imwrite(str(path), img)
            got = photoread.read_path(path)
        self.assertIn("powerhouse", got["text"])
        box = photoread.find_text(got["lines"], "question 2")[0]
        self.assertTrue(0.3 < box["y"] < 0.6 and 0 < box["x"] < 0.1, box)                     # boxes are fractions of the photo


if __name__ == "__main__":
    unittest.main()
