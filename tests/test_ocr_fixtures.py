"""Parsers on real Vision OCR output of saved screenshots. Needs macOS, the built ./ocr helper and no sandbox."""
import sys
import unittest

from tests.fixtures_env import fixture
import board
import ocr
import parse

def ocr_works() -> bool:
    """Vision cannot load its model inside the Claude Code sandbox: skip instead of failing there."""
    if sys.platform != "darwin" or not ocr.OCR_BIN.exists():
        return False
    try:
        ocr.view_text(fixture("notfull"), "test_probe")
    except SystemExit:
        return False
    return True


HAS_OCR = ocr_works()


@unittest.skipUnless(HAS_OCR, "needs macOS Vision and ./ocr (swiftc -O ocr.swift -o ocr)")
class OcrFixtureTest(unittest.TestCase):
    def rows(self, name):
        return ocr.view_text(fixture(name), f"test_{name}")

    def test_board_status_with_plain_counter(self):
        status = parse.board_status(self.rows("board6"))
        self.assertEqual((status.placed, status.limit, status.level, status.gold), (6, 7, 7, 47))
        self.assertEqual((status.node, status.node_type, status.hp, status.interest), ("2-5", "Встреча", 100, 4))

    def test_board_status_with_garbled_counter(self):
        status = parse.board_status(self.rows("board7"))
        self.assertEqual((status.placed, status.limit, status.level, status.gold), (7, 7, 6, 49))
        self.assertEqual((status.node, status.node_type), ("1-9", "Босс"))

    def test_board_report_bonds_and_streak(self):
        lines = board.board_report(fixture("board7"))
        self.assertIn("streak 4", lines[0])
        self.assertIn("o2:1★!", lines[1])
        self.assertIn("Экипаж экспресса 2/4/6 (on 4)", lines[2])
        self.assertIn("Сяньчжоу 1/3 (off)", lines[2])

    def test_streak_digit(self):
        self.assertEqual(ocr.small_numbers([fixture("board6").crop(board.STREAK_BOX)]), ["8"])

    def test_supply_cards(self):
        cards = parse.dialog_cards("supply", self.rows("supply"))
        self.assertEqual(len(cards), 4)
        self.assertIn("Химеко: Нова", cards[2])

    def test_choice_has_three_cards_with_titles(self):
        cards = parse.dialog_cards("choice", self.rows("choice"))
        self.assertEqual(len(cards), 3)
        self.assertTrue(all(len(texts) >= 2 for texts in cards))

    def test_expert_cards_have_no_board_text(self):
        cards = parse.dialog_cards("expert", self.rows("expert"))
        self.assertEqual(cards[4], ["Лучше монеты"])
        self.assertLess(len(cards[0]), 5)

    def test_chest_names(self):
        self.assertEqual(parse.dialog_cards("chest", self.rows("chest"))[1], ["Счастливая звезда"])

    def test_companion_cards_show_the_pick(self):
        self.assertEqual(parse.select_cards(self.rows("companion")), [["Очки навыков", "[picked]"], ["Энергия"]])

    def test_result_summary(self):
        self.assertEqual(parse.result_summary(self.rows("result")), "LOST node 2-7 streak x0 HP 78 gold 60")

    def test_rank_line(self):
        line = parse.rank_line(self.rows("rankprogress"))
        self.assertIn("SSS", line)
        self.assertIn("Кобальтовое серебро 4", line)

    def test_unit_panel(self):
        info = parse.unit_panel(self.rows("unitpanel"))
        self.assertEqual((info.name, info.cost, info.position), ("Кирена", 5, "На поле"))
        self.assertIn("Полубоги дня", info.bonds)

    def test_find_button(self):
        self.assertTrue(parse.find(self.rows("notfull"), "Подтвердить"))


if __name__ == "__main__":
    unittest.main()
