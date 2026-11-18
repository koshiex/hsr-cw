"""Screen detection and board geometry on saved screenshots. No device, no OCR binary."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from PIL import Image

from tests.fixtures_env import FIXTURES, fixture
import board
import flow
import parse
import rewards
import screen

EXPECTED_STATES = {
    "final47": "final",
    "lead_pending47": "board",
    "armor_details47": "armor_details",
    "orbs47": "board", "orb_blocked47": "board", "menu47": "menu", "board47": "board", "protagonist47": "protagonist", "coin_tooltip47": "coin_tooltip",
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
    "board7": "f1:1 f2:1 f3:2 f4:1 o1:1 o2:1! o7:? b1:1 b5:1",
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

    def test_a3_final_victory_on_fresh_patch(self):
        self.assertFalse(flow.run_lost(fixture("final47")))

    def test_47_board_label_is_visible(self):
        self.assertTrue(screen.board_label_visible(fixture("board47")))

    def test_advanced_chest_over_visible_launch_button_keeps_fight_from_tapping(self):
        with Image.open(FIXTURES.parent / "season47" / "advanced-chest.png") as view:
            self.assertTrue(screen.board_label_visible(view))
            self.assertEqual(screen.launch_button(view), "battle")
            self.assertEqual(screen.state(view), "chest")
            output = StringIO()
            with patch("flow.grab_view", return_value=view), patch("device.save_view", return_value="fixture"), \
                    patch("ocr.view_text", return_value=[]), patch("device.adb", side_effect=AssertionError("offline")), \
                    patch("device.tap") as tap, patch("device.run") as run, redirect_stdout(output):
                flow.cmd_fight()
            tap.assert_not_called()
            run.assert_not_called()
            self.assertIn("next: hsr chest N", output.getvalue())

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
                    found.append(f"{token}:{board.stars(view, token) or '?'}{'!' if board.misplaced(view, token) else ''}")
            with self.subTest(name=name):
                self.assertEqual(" ".join(found), labels)

    def test_item_slots(self):
        self.assertEqual(board.item_slots(fixture("board6")), ["e1", "e2", "e3", "e4"])
        self.assertEqual(board.item_slots(fixture("board7")), ["e1", "e2", "e3", "e4", "e5", "e6", "e7"])

    def test_no_orbs_on_a_cleared_board(self):
        self.assertEqual(board.find_orbs(fixture("board6")), [])

    def test_full_bench_banner_during_ore_collection(self):
        self.assertTrue(board.ore_bench_full(fixture("orb_blocked47")))
        self.assertFalse(board.ore_bench_full(fixture("orbs47")))

    def test_orb_below_extra_item_columns(self):
        orbs = board.find_orbs(fixture("orbs47"))
        self.assertEqual(len(orbs), 1)
        x, y = orbs[0]
        self.assertAlmostEqual(x, 1156, delta=10)
        self.assertAlmostEqual(y, 350, delta=10)

    def test_orbs_found_on_a_fresh_board(self):
        self.assertGreater(len(board.find_orbs(fixture("shop"))), 0)


class PurchaseVerificationTest(unittest.TestCase):
    def test_unreadable_gold_does_not_confirm_a_purchase(self):
        self.assertEqual(board.bought_by_gold([1], [("Светлячок", "2")], 12, None), [])

    def test_unreadable_price_does_not_confirm_a_purchase(self):
        self.assertEqual(board.bought_by_gold([1], [("Светлячок", "?")], 12, 10), [])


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
