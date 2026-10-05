"""Unit tests for shop name matching (pure functions, no device needed). Run: .venv/bin/python -m unittest"""
import unittest

import ocr


class MatchesTest(unittest.TestCase):
    def test_names_without_letters_match_nothing(self):
        for wanted in (":", " ", "★", "-"):
            self.assertIsNone(ocr.matches("Фуга", [wanted]), wanted)

    def test_partial_name_inside_misread_card_name(self):
        self.assertEqual(ocr.matches("Дань Хэн: Пожирагель луны", ["Пожиратель Луны"]), "Пожиратель Луны")
        self.assertIsNone(ocr.matches("Дань Хэн: Освободитель Пус...", ["Пожиратель Луны"]))

    def test_exact_name_matches(self):
        self.assertEqual(ocr.matches("Керидра", ["Керидра"]), "Керидра")

    def test_lowercase_ocr_output_matches(self):
        self.assertEqual(ocr.matches("керидра", ["Керидра"]), "Керидра")

    def test_similar_but_different_character_does_not_match(self):
        self.assertIsNone(ocr.matches("кирена", ["Керидра"]))

    def test_reversed_word_from_vision_matches(self):
        self.assertEqual(ocr.matches("нонаеф", ["Фаенон"]), "Фаенон")

    def test_latin_lookalike_letters_match(self):
        self.assertEqual(ocr.matches("Хoxo", ["Хохо"]), "Хохо")

    def test_partial_wanted_name_matches_long_card_name(self):
        self.assertEqual(ocr.matches("Дань Хэн: Пожиратель Луны", ["Пожиратель Луны"]), "Пожиратель Луны")

    def test_spark_does_not_match_sparkle(self):
        self.assertIsNone(ocr.matches("Искра", ["Искорка"]))

    def test_misread_leading_ge_matches(self):
        self.assertEqual(ocr.matches("І еоргина", ["Георгина"]), "Георгина")
        self.assertEqual(ocr.matches("l епард", ["Гепард"]), "Гепард")

    def test_empty_slot_never_matches(self):
        self.assertIsNone(ocr.matches("", ["Химеко: Нова"]))


class NormalizeTest(unittest.TestCase):
    def test_strips_punctuation_and_yo(self):
        self.assertEqual(ocr.normalize("Химеко: Нова"), "химеконова")
        self.assertEqual(ocr.normalize("Ёлка"), "елка")


if __name__ == "__main__":
    unittest.main()
