"""Screen detection and board geometry on saved screenshots. No device, no OCR binary."""
import unittest

from PIL import Image

from tests.fixtures_env import FIXTURES, fixture
import board
import flow
import parse
import rewards
import screen

EXPECTED_STATES = {
    "battle": "battle", "battle_cutscene": "battle", "board6": "board", "bondlink": "bondlink", "board7": "board", "chest": "chest",
    "choice": "choice", "companion": "companion", "contract": "contract", "databank": "databank", "difficulty": "difficulty",
    "encounter": "encounter", "expert": "expert", "final": "final", "final_lost": "final", "invasion": "invasion", "loot": "loot",
    "menu": "menu", "missions": "missions", "notfull": "notfull", "promo": "promo", "rankprogress": "rankprogress",
    "rankup": "rankup", "result": "result", "resume": "resume", "shop": "shop", "stats": "stats",
    "summary": "summary", "supply": "supply", "unitpanel": "unitpanel", "wish": "wish",
}
# Hand-labelled from the fixtures: stars per occupied slot, "!" = red position icon (wrong row).
BOARD_LABELS = {
    "board6": "f1:1 f2:1! f3:2 f4:1 o1:2 o2:2 b1:1 b2:1 b8:1 b9:1",
    "board7": "f1:1 f2:1 f3:2 f4:1 o1:1 o2:1! o7:0 b1:1 b5:1",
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

    def test_board_with_covered_shop_button_is_not_board(self):
        """An overlay without its own template must not pass as the board (the shop tap would hit «Продать»)."""
        view = fixture("board6")
        view.paste(fixture("unitpanel").crop((1250, 820, 1360, 875)), (1250, 820))
        self.assertEqual(screen.state(view), "unknown")


class BoardGeometryTest(unittest.TestCase):
    def test_offfield_box_count(self):
        self.assertEqual(screen.offfield_slots(fixture("board6")), 6)
        self.assertEqual(screen.offfield_slots(fixture("board7")), 7)

    def test_offfield_slots_shift_with_seventh_box(self):
        self.assertEqual(screen.slot("o1", fixture("board6")), "426,566")
        self.assertEqual(screen.slot("o1", fixture("board7")), "372,566")
        self.assertEqual(screen.slot("b3", fixture("board6")), "b3")

    def test_occupied_slots_stars_and_wrong_rows(self):
        for name, labels in BOARD_LABELS.items():
            view = fixture(name)
            found = []
            for token in board.slot_tokens("all", view):
                if board.occupied(view, token):
                    found.append(f"{token}:{board.stars(view, token)}{'!' if board.misplaced(view, token) else ''}")
            with self.subTest(name=name):
                self.assertEqual(" ".join(found), labels)

    def test_item_slots(self):
        self.assertEqual(board.item_slots(fixture("board6")), ["e1", "e2", "e3", "e4"])
        self.assertEqual(board.item_slots(fixture("board7")), ["e1", "e2", "e3", "e4", "e5", "e6", "e7"])

    def test_no_orbs_on_a_cleared_board(self):
        self.assertEqual(board.find_orbs(fixture("board6")), [])

    def test_orbs_found_on_a_fresh_board(self):
        self.assertGreater(len(board.find_orbs(fixture("shop"))), 0)


class RunEndTest(unittest.TestCase):
    def test_lost_run_is_told_apart_from_a_win(self):
        self.assertTrue(flow.run_lost(fixture("final_lost")))
        self.assertFalse(flow.run_lost(fixture("final")))


class BondQuestTest(unittest.TestCase):
    def test_badge_marks_only_finished_unclaimed_quests(self):
        view = fixture("bondlink")
        quests = {  # quest text starts read by OCR from this screenshot
            ("Сяньчжоу", 5): (83, 475), ("Сяньчжоу", 7): (81, 551), ("Охота на волков", 5): (459, 476),
            ("Полубоги ночи", 7): (838, 551), ("Полубоги дня", 6): (1218, 551),
        }
        ready = [key for key, (x, y) in quests.items()
                 if rewards.quest_claimable(view, parse.BondQuest(key[0], key[1], False, x, y))]
        self.assertEqual(ready, [("Сяньчжоу", 5), ("Сяньчжоу", 7)])


if __name__ == "__main__":
    unittest.main()
