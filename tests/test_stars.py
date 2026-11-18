"""Gold and blue star glyphs from both archived 3-1 captures, including the 800px JPEG."""
from pathlib import Path
import unittest

from PIL import Image

import board
import readiness
from tests.fixtures_env import fixture


ASSETS = Path(__file__).with_name("readiness")


def armored_field(row=0):
    frame = fixture("board47")
    with Image.open(ASSETS / "protagonist-stars47.png") as strip:
        frame.paste(strip.crop((0, row * 66, 191, (row + 1) * 66)), (716, 346))
    return frame


def cover_stars(frame, slot):
    x, y = map(round, board.slot_xy(slot, frame))
    cy = y + {"b": 38, "f": 35, "o": 30}[slot[0]]
    frame.paste((65, 60, 80), (x - 25, cy - 8, x + 26, cy + 9))


class StarTest(unittest.TestCase):
    def test_blue_field_stars_survive_the_original_and_the_compressed_capture(self):
        for row in (0, 1):
            with self.subTest(row=row):
                frame = armored_field(row)
                self.assertEqual((board.stars(frame, "f3"), board.stars(frame, "f4")), (2, 3))
                self.assertIn("f3:2★", board.slots_line(frame, []))
                self.assertIn("f4:3★", board.slots_line(frame, []))

    def test_unreadable_or_off_center_badge_is_unknown_and_never_reported_as_a_bond(self):
        frame = armored_field()
        cover_stars(frame, "f4")
        self.assertIsNone(board.stars(frame, "f4"))
        self.assertIn("f4:?★", board.slots_line(frame, []))
        x, y = map(round, board.slot_xy("f4", frame))
        frame.paste((250, 221, 165), (x + 20, y + 28, x + 27, y + 35))
        self.assertIsNone(board.stars(frame, "f4"))

    def test_off_field_blue_stars_and_actual_starless_unit(self):
        with Image.open(ASSETS / "kafka47.jpg") as frame:
            self.assertEqual((board.stars(frame, "o2"), board.stars(frame, "o3")), (3, 2))
        self.assertIsNone(board.stars(fixture("board7"), "o7"))

    def test_visible_blue_copies_can_complete_an_eight_of_nine_projector(self):
        with Image.open(ASSETS / "kafka47.jpg") as image:
            frame = image.convert("RGB")
        band = armored_field().crop((736, 380, 777, 399))
        frame.paste(band, (624, 380))
        self.assertEqual(readiness.inspect_board(frame, []).promotions, [("f2", 8, 9, ("b4", "b5", "b9"))])

    def test_unknown_deployed_or_duplicate_rank_prevents_an_exact_projector_count(self):
        with Image.open(ASSETS / "plane2.jpg") as image:
            before = image.convert("RGB")
        for target in ("f1", "b1"):
            with self.subTest(slot=target):
                frame = before.copy()
                cover_stars(frame, target)
                report = readiness.inspect_board(frame, [])
                self.assertFalse(any(offer[0] == "f1" for offer in report.promotions))
                self.assertEqual(report.unreadable_copies["f1"], (target,))
        frame = before.copy()
        x, y = map(round, board.slot_xy("b1", frame))
        dx, dy = map(round, board.slot_xy("b3", frame))
        frame.paste(frame.crop((x - 50, y - 58, x + 50, y + 58)), (dx - 50, dy - 58))
        cover_stars(frame, "b3")
        report = readiness.inspect_board(frame, [])
        self.assertFalse(any(offer[0] == "f1" for offer in report.promotions))
        self.assertEqual(report.unreadable_copies["f1"], ("b3",))
