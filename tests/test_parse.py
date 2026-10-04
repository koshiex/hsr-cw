"""Parsers on synthetic OCR rows (x, y, w, h, text in view coordinates). No device, no OCR binary."""
import unittest

import parse


def row(x, y, text, w=60, h=20):
    return (x, y, w, h, text)


class CounterTest(unittest.TestCase):
    def test_plain_counter(self):
        self.assertEqual(parse.parse_counter("6/7"), (6, 7))

    def test_icon_read_as_leading_digit(self):
        self.assertEqual(parse.parse_counter("85/5"), (5, 5))

    def test_slash_read_as_one_with_icon(self):
        self.assertEqual(parse.parse_counter("8717"), (7, 7))

    def test_two_digit_limit(self):
        self.assertEqual(parse.parse_counter("10/10"), (10, 10))

    def test_garbage_is_none(self):
        self.assertIsNone(parse.parse_counter("abc"))


class BoardStatusTest(unittest.TestCase):
    def test_full_status(self):
        rows = [row(612, 208, "8717", 139, 52), row(52, 758, "Ур. 6"), row(71, 809, "4/36"), row(1304, 777, "›49")]
        status = parse.board_status(rows)
        self.assertEqual((status.placed, status.limit, status.level, status.xp, status.gold), (7, 7, 6, "4/36", 49))

    def test_missing_fields_print_question_marks(self):
        self.assertEqual(str(parse.board_status([])), "units ?/? | level ? (xp ?) | gold ?")

    def test_level_and_xp_in_one_row(self):
        status = parse.board_status([row(52, 760, "Ур.7 0/48")])
        self.assertEqual((status.level, status.xp), (7, "0/48"))


class DialogCardsTest(unittest.TestCase):
    def test_choice_rows_go_to_nearest_card(self):
        rows = [row(250, 300, "Кешбэк"), row(660, 300, "Окончательный платёж"), row(1070, 300, "Звезда к звезде"),
                row(250, 800, "below the cards")]
        self.assertEqual(parse.dialog_cards("choice", rows), [["Кешбэк"], ["Окончательный платёж"], ["Звезда к звезде"]])

    def test_expert_ignores_left_bond_panel(self):
        rows = [row(97, 207, "Про"), row(101, 238, "1/2"), row(206, 270, "Бонус-атака", 117), row(166, 334, "Моцзэ")]
        self.assertEqual(parse.dialog_cards("expert", rows)[0], ["Бонус-атака", "Моцзэ"])

    def test_unknown_screen_has_no_cards(self):
        self.assertIsNone(parse.dialog_cards("board", []))

    def test_supply_counts_five_cards(self):
        rows = [row(x, 590, "item") for x in (110, 380, 650, 920, 1190)]
        self.assertEqual(len(parse.supply_centers(rows)), 5)

    def test_supply_defaults_to_four(self):
        self.assertEqual(len(parse.supply_centers([])), 4)


class ChestAndItemsTest(unittest.TestCase):
    def test_two_line_chest_name_is_joined(self):
        rows = [row(337, 250, "Перочинный нож", 183), row(889, 241, "Броня массового", 138),
                row(903, 266, "производства", 111), row(364, 297, "Подробнее")]
        names = parse.chest_names(rows)
        self.assertEqual(names[0], "Перочинный нож")
        self.assertEqual(names[2], "Броня массового производства")

    def test_item_title(self):
        rows = [row(927, 132, "Фотонная ячейка", 201), row(927, 166, "Простая экипировка", 193), row(1003, 52, "100")]
        self.assertEqual(parse.item_title(rows), ["Фотонная ячейка", "Простая экипировка"])


class ScreensTest(unittest.TestCase):
    def test_result_summary(self):
        rows = [row(500, 200, "Испытание завершено 2-7"), row(600, 260, "×10"), row(100, 400, "НР команды 78"),
                row(1200, 40, "60")]
        self.assertEqual(parse.result_summary(rows), "node 2-7 streak x10 HP 78 gold 60")

    def test_mission_rows_pair_text_with_status(self):
        rows = [row(451, 135, "Одержите победу с командой"), row(451, 161, "ценностью в 100 золотых монет"),
                row(1206, 151, "Получить"), row(443, 490, "Одержите победу, достигнув уровня 10"),
                row(1198, 497, "В процессе")]
        self.assertEqual(parse.mission_rows(rows), [
            ("Получить", "Одержите победу с командой ценностью в 100 золотых монет"),
            ("В процессе", "Одержите победу, достигнув уровня 10")])

    def test_unit_panel(self):
        rows = [row(1328, 156, "5", 12, 18), row(1012, 177, "Кирена", 78, 22), row(1041, 213, "На поле", 79, 18),
                row(1169, 213, "Поддержка", 108), row(933, 251, "• Полубоги дня", 159), row(1113, 253, "• Полубоги ночи"),
                row(935, 284, ")* Периодический урон")]
        info = parse.unit_panel(rows)
        self.assertEqual((info.name, info.cost, info.position), ("Кирена", 5, "На поле"))
        self.assertEqual(info.bonds, ["Полубоги дня", "Полубоги ночи", "Периодический урон"])
        self.assertEqual(info.roles, ["Поддержка"])

    def test_find_is_case_insensitive_and_ordered(self):
        rows = [row(10, 300, "Получить"), row(10, 100, "получить"), row(10, 200, "Далее")]
        self.assertEqual([r[1] for r in parse.find(rows, "ПОЛУЧИТЬ")], [100, 300])


if __name__ == "__main__":
    unittest.main()
