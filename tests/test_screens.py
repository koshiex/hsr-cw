"""Screen detection and board geometry on saved screenshots. No device, no OCR binary."""
import unittest

from PIL import Image

from tests.fixtures_env import FIXTURES, fixture
import board
import screen

EXPECTED_STATES = {
    "battle": "battle", "battle_cutscene": "battle", "board6": "board", "board7": "board", "chest": "chest",
    "choice": "choice", "companion": "companion", "difficulty": "difficulty", "encounter": "encounter",
    "expert": "expert", "final": "final", "invasion": "invasion", "loot": "loot", "menu": "menu",
    "missions": "missions", "notfull": "notfull", "rankprogress": "rankprogress", "rankup": "rankup",
    "result": "result", "resume": "resume", "shop": "shop", "stats": "stats", "summary": "summary",
    "supply": "supply", "unitpanel": "unitpanel",
}


class StateTest(unittest.TestCase):
    def test_every_fixture_has_an_expectation(self):
        self.assertEqual(sorted(p.stem for p in FIXTURES.glob("*.jpg")), sorted(EXPECTED_STATES))

    def test_state_of_each_saved_screen(self):
        for name, expected in EXPECTED_STATES.items():
            with self.subTest(name=name):
                self.assertEqual(screen.state(fixture(name)), expected)

    def test_white_screen_is_not_a_battle(self):
        white = Image.new("RGB", (1400, 934), "white")
        self.assertFalse(screen.is_battle(white))
        self.assertEqual(screen.state(white), "unknown")

    def test_black_screen_is_unknown(self):
        self.assertEqual(screen.state(Image.new("RGB", (1400, 934), "black")), "unknown")


class BoardGeometryTest(unittest.TestCase):
    def test_offfield_box_count(self):
        self.assertEqual(screen.offfield_slots(fixture("board6")), 6)
        self.assertEqual(screen.offfield_slots(fixture("board7")), 7)

    def test_offfield_slots_shift_with_seventh_box(self):
        self.assertEqual(screen.slot("o1", fixture("board6")), "426,566")
        self.assertEqual(screen.slot("o1", fixture("board7")), "372,566")
        self.assertEqual(screen.slot("b3", fixture("board6")), "b3")

    def test_occupied_slots(self):
        view = fixture("board6")
        occupied = [t for t in board.slot_tokens("all", view) if board.occupied(view, t)]
        self.assertEqual(occupied, ["f1", "f2", "f3", "f4", "o1", "o2", "b1", "b2", "b8", "b9"])

    def test_no_orbs_on_a_cleared_board(self):
        self.assertEqual(board.find_orbs(fixture("board6")), [])

    def test_orbs_found_on_a_fresh_board(self):
        self.assertGreater(len(board.find_orbs(fixture("shop"))), 0)


if __name__ == "__main__":
    unittest.main()
