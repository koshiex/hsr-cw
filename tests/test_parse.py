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

    def test_counter_with_stray_text_around(self):
        self.assertEqual(parse.parse_counter("8 6/7"), (6, 7))
        self.assertEqual(parse.parse_counter("6/7 8"), (6, 7))


class BoardStatusTest(unittest.TestCase):
    def test_full_status(self):
        rows = [row(612, 208, "8717", 139, 52), row(52, 758, "Ур. 6"), row(71, 809, "4/36"), row(1304, 777, "›49")]
        status = parse.board_status(rows)
        self.assertEqual((status.placed, status.limit, status.level, status.xp, status.gold), (7, 7, 6, "4/36", 49))

    def test_missing_fields_print_question_marks(self):
        self.assertEqual(str(parse.board_status([])),
                         "node ? | HP ? | gold ? (+? interest) | level ? (xp ?) | units ?/? | enemy difficulty ?")

    def test_level_and_xp_in_one_row(self):
        status = parse.board_status([row(52, 760, "Ур.7 0/48")])
        self.assertEqual((status.level, status.xp), (7, "0/48"))

    def test_level_never_reads_the_xp_numerator(self):
        status = parse.board_status([row(52, 760, "Ур. 2/36")])  # the big level digit was lost
        self.assertEqual((status.level, status.xp), (6, "2/36"))  # inferred from XP to next level, not "2"

    def test_top_bar(self):
        rows = [row(350, 52, "2-5"), row(758, 73, "Встреча", 52, 16), row(1001, 50, "100"), row(106, 59, "30 +"),
                row(1290, 732, "G 4", 34)]
        status = parse.board_status(rows)
        self.assertEqual((status.node, status.node_type, status.hp, status.difficulty, status.interest),
                         ("2-5", "Встреча", 100, 30, 4))


class BondRowsTest(unittest.TestCase):
    def test_unique_bond_then_bond_with_stray_digit(self):
        rows = [row(97, 131, "Навигатор"), row(86, 202, "/Экипаж экспресса", 184), row(97, 236, "12/4/6"),
                row(95, 349, "Межзвёздные"), row(99, 370, "путешественники"), row(99, 388, "1/2/3/4/5/6/7")]
        bonds = parse.bond_rows(rows)
        self.assertEqual([(b.name, b.thresholds) for b in bonds], [
            ("Навигатор", ""), ("Экипаж экспресса", "2/4/6"), ("Межзвёздные путешественники", "1/2/3/4/5/6/7")])

    def test_threshold_line_without_name_is_kept(self):
        rows = [row(97, 283, "Энергия"), row(95, 313, "3/5/7/10"), row(99, 463, "2/3")]
        bonds = parse.bond_rows(rows)
        self.assertEqual([(b.name, b.thresholds) for b in bonds], [("Энергия", "3/5/7/10"), ("?", "2/3")])

    def test_clean_thresholds_keeps_rising_lists(self):
        self.assertEqual(parse.clean_thresholds("2/4/6/9"), "2/4/6/9")
        self.assertEqual(parse.clean_thresholds("1/3"), "1/3")
        self.assertEqual(parse.clean_thresholds("12/4/6"), "2/4/6")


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

    def test_supply_counts_cards_when_an_item_name_is_missing(self):
        names = [row(x, 475, "name") for x in (60, 330, 600, 870, 1140)]
        items = [row(x, 577, "item") for x in (110, 380, 650, 920)]
        self.assertEqual(len(parse.supply_centers(names + items)), 5)

    def test_supply_picked(self):
        self.assertFalse(parse.supply_picked([row(1129, 788, "Выбрано 0/1")]))
        self.assertTrue(parse.supply_picked([row(1129, 788, "Выбрано 1/1")]))

    def test_select_cards_mark_the_pick(self):
        rows = [row(594, 152, "Выбрано"), row(579, 325, "* Очки навыков", 170), row(821, 330, "Энергия", 90),
                row(606, 404, "а Подробнее", 124), row(823, 403, "Q Подробнее", 124)]
        self.assertEqual(parse.select_cards(rows), [["Очки навыков", "[picked]"], ["Энергия"]])


class ChestAndItemsTest(unittest.TestCase):
    def test_chest_names_in_47_layout(self):
        rows = [
            (286, 280, 152, 20, "Броня массового"),
            (553, 290, 150, 22, "Цветок жизни"),
            (805, 290, 175, 26, "Эфирное сверло"),
            (1078, 290, 159, 23, "Пистолет мира"),
            (302, 304, 122, 20, "производства"),
        ]
        self.assertEqual(
            parse.chest_names(rows),
            ["Броня массового производства", "Цветок жизни", "Эфирное сверло", "Пистолет мира"],
        )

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
    def test_result_summary_of_a_win(self):
        rows = [row(500, 200, "Испытание завершено 2-7"), row(600, 260, "×10"), row(100, 400, "НР команды 78"),
                row(1200, 40, "60")]
        self.assertEqual(parse.result_summary(rows), "WON node 2-7 streak x10 HP 78 gold 60")

    def test_result_summary_of_a_loss(self):
        rows = [row(500, 200, "Испытание окончено 2-7"), row(600, 260, "×0")]
        self.assertTrue(parse.result_summary(rows).startswith("LOST node 2-7 streak x0"))

    def test_missions_split_by_gaps_even_without_a_status(self):
        rows = [row(451, 135, "Одержите победу с командой"), row(451, 161, "ценностью в 100 золотых монет"),
                row(1206, 151, "Получено"), row(443, 490, "Одержите победу, достигнув уровня 10"),
                row(431, 594, "Одержите победу, заработав 400"), row(451, 628, "золотых монет"),
                row(1198, 611, "В процессе")]
        self.assertEqual(parse.mission_rows(rows), [
            ("Получено", "Одержите победу с командой ценностью в 100 золотых монет"),
            ("?", "Одержите победу, достигнув уровня 10"),
            ("В процессе", "Одержите победу, заработав 400 золотых монет")])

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
