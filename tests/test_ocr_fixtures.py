"""Parsers on real Vision OCR output of saved screenshots. Needs macOS and the built ./ocr helper."""
import sys
import unittest

from tests.fixtures_env import fixture
import ocr
import parse

HAS_OCR = sys.platform == "darwin" and ocr.OCR_BIN.exists()


@unittest.skipUnless(HAS_OCR, "needs macOS Vision and ./ocr (swiftc -O ocr.swift -o ocr)")
class OcrFixtureTest(unittest.TestCase):
    def rows(self, name):
        return ocr.view_text(fixture(name), f"test_{name}")

    def test_board_status_with_plain_counter(self):
        status = parse.board_status(self.rows("board6"))
        self.assertEqual((status.placed, status.limit, status.level, status.gold), (6, 7, 7, 47))

    def test_board_status_with_garbled_counter(self):
        status = parse.board_status(self.rows("board7"))
        self.assertEqual((status.placed, status.limit, status.level, status.gold), (7, 7, 6, 49))

    def test_supply_cards(self):
        cards = parse.dialog_cards("supply", self.rows("supply"))
        self.assertEqual(len(cards), 4)
        self.assertTrue(all(cards))

    def test_choice_has_three_cards_with_titles(self):
        cards = parse.dialog_cards("choice", self.rows("choice"))
        self.assertEqual(len(cards), 3)
        self.assertTrue(all(len(texts) >= 2 for texts in cards))

    def test_expert_first_card_has_no_bond_panel_text(self):
        cards = parse.dialog_cards("expert", self.rows("expert"))
        self.assertLess(len(cards[0]), 8)

    def test_result_summary(self):
        self.assertEqual(parse.result_summary(self.rows("result")), "node 2-7 streak x0 HP 78 gold 60")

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
