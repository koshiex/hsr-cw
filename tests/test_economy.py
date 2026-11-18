"""Spending, shop identities and chest decisions on saved or simulated screens. No ADB input."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

import board
import hsr
import ocr
import parse
from tests.fixtures_env import fixture
from tests.test_ocr_fixtures import HAS_OCR


class ShopIdentityTest(unittest.TestCase):
    def test_base_and_variant_are_distinct_in_either_order(self):
        for base, variant in (("Химеко", "Химеко: Нова"), ("Блэйд", "Мортенакс Блэйд"),
                              ("Дань Хэн", "Дань Хэн: Пожиратель Луны"),
                              ("Серебряный Волк", "Серебряный Волк ур. 999")):
            with self.subTest(variant=variant):
                self.assertIsNone(ocr.matches(variant, [base]))
                self.assertIsNone(ocr.matches(base, [variant]))
                self.assertEqual(ocr.matches(variant, [base, variant]), variant)

    def test_unqualified_truncated_variant_does_not_select_base(self):
        self.assertIsNone(ocr.matches("Химеко: Но...", ["Химеко"]))


class EconomyTest(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.stack.enter_context(patch.dict(os.environ, {"HSR_FLOOR": "50"}))
        self.stack.enter_context(patch("device.adb", side_effect=AssertionError("offline test")))
        self.stack.enter_context(patch("board.ensure_shop"))
        self.stack.enter_context(patch("board.report"))
        self.stack.enter_context(patch("board.time.sleep"))
        self.stack.enter_context(patch("board.d.grab", return_value=fixture("shop")))
        self.stack.enter_context(patch("board.grab_view", return_value=fixture("board47")))
        self.stack.enter_context(patch("ocr.view_text", return_value=[]))
        self.stack.enter_context(patch("board.ocr.shop_cards", return_value=[("Фуга", "1")] * 5))
        self.stack.enter_context(patch("board.ocr.free_refreshes", return_value=0))
        self.stack.enter_context(patch("board.read_gold", side_effect=lambda *args: self.gold))
        self.stack.enter_context(patch("board.ocr.gold", side_effect=lambda *args: self.gold))
        self.stack.enter_context(patch("board.ocr.refresh_price", return_value=3, create=True))
        self.stack.enter_context(patch("board.ocr.xp_price", return_value=4, create=True))
        self.stack.enter_context(patch("board.saved_affixes", return_value=["Growing Pains"], create=True))
        self.stack.enter_context(patch("board.status", side_effect=lambda *args: parse.BoardStatus(
            gold=self.gold, level=self.level, xp=f"{self.xp}/48")))
        self.stack.enter_context(patch("board.d.run", side_effect=self.apply_input))
        self.gold, self.level, self.xp, self.inputs = 0, 8, 0, 0
        self.lost_input = False

    def apply_input(self, script):
        self.inputs += script.count("tap ")
        if not self.lost_input:
            self.gold -= script.count("tap refresh") * 3
            bought = script.count("tap buy_xp")
            self.gold -= bought * (5 if self.level >= 8 else 4)
            self.xp += bought * 4

    def test_roll_obeys_three_coin_price_with_funding_crisis(self):
        self.gold = 52
        board.cmd_roll("1", "Кафка", brief=True)
        self.assertEqual((self.gold, self.inputs), (52, 0))

    def test_xp_and_level_include_hidden_surcharge_at_level_eight(self):
        for command, arg in ((board.cmd_xp, "2"), (board.cmd_level, "9")):
            with self.subTest(command=command.__name__):
                self.gold, self.inputs = 54, 0
                command(arg)
                self.assertEqual((self.gold, self.inputs), (54, 0))

    def test_xp_verifies_each_purchase_and_respects_the_surcharge(self):
        self.gold = 59
        board.cmd_xp("3")
        self.assertEqual((self.gold, self.xp, self.inputs), (54, 4, 1))

    def test_xp_uses_button_price_before_the_surcharge_applies(self):
        self.gold, self.level = 54, 7
        board.cmd_xp("1")
        self.assertEqual((self.gold, self.xp), (50, 4))

    def test_zero_price_xp_can_progress_without_spending_below_the_floor(self):
        self.gold, self.level = 10, 7
        def free_xp(script):
            self.inputs += script.count("tap buy_xp")
            self.xp += 4
        with patch("board.ocr.xp_price", return_value=0), patch("board.d.run", side_effect=free_xp):
            board.cmd_xp("1")
        self.assertEqual((self.gold, self.xp, self.inputs), (10, 4, 1))

    def test_xp_does_not_repeat_an_unconfirmed_purchase(self):
        self.gold, self.lost_input = 80, True
        with self.assertRaises(SystemExit):
            board.cmd_xp("3")
        self.assertEqual(self.inputs, 1)

    def test_unreadable_refresh_price_prevents_input(self):
        self.gold = 100
        with patch("board.ocr.refresh_price", return_value=None, create=True), self.assertRaises(SystemExit):
            board.cmd_roll("1", "Кафка", brief=True)
        self.assertEqual(self.inputs, 0)

    def test_manual_refresh_without_floor_can_spend_below_interest_threshold(self):
        os.environ.pop("HSR_FLOOR")
        self.gold = 8
        board.cmd_refresh("3")
        self.assertEqual((self.gold, self.inputs), (2, 2))

    def test_manual_refresh_stops_at_custom_floor(self):
        self.gold = 13
        with patch.dict(os.environ, {"HSR_FLOOR": "7"}):
            board.cmd_refresh("3")
        self.assertEqual((self.gold, self.inputs), (7, 2))

    def test_manual_refresh_can_spend_to_zero_with_explicit_zero_floor(self):
        self.gold = 6
        with patch.dict(os.environ, {"HSR_FLOOR": "0"}):
            board.cmd_refresh("3")
        self.assertEqual((self.gold, self.inputs), (0, 2))

    def test_manual_refresh_below_floor_uses_free_roll_then_stops(self):
        self.gold = 8
        with patch("board.ocr.refresh_price", side_effect=[0, 3]), \
                patch("board.ocr.free_refreshes", side_effect=[1, 0]), patch("board.d.run") as gesture:
            board.cmd_refresh("2")
        gesture.assert_called_once_with("tap refresh; wait 1.2")
        self.assertEqual(self.gold, 8)

    def test_free_reroll_below_floor_must_change_the_row_or_free_counter(self):
        self.gold = 3
        with patch("board.ocr.refresh_price", return_value=0), patch("board.d.run"), self.assertRaises(SystemExit):
            board.cmd_roll("1", "Кафка", brief=True)

    def test_empty_whole_shop_without_any_gold_delta_proves_no_purchases(self):
        before = [("Фуга", "1"), ("Кафка", "2")]
        with patch("board.ocr.shop_cards", return_value=[("", ""), ("", "")]), patch("board.d.run"):
            bought, _, blocked = board.buy_cards([1, 2], before)
        self.assertEqual(bought, [])
        self.assertTrue(blocked)

    def test_free_card_needs_its_slot_to_clear_on_an_otherwise_readable_row(self):
        before = [("Фуга", "0"), ("Кафка", "2")]
        with patch("board.ocr.shop_cards", return_value=[("", ""), before[1]]), patch("board.d.run"):
            bought, _, blocked = board.buy_cards([1], before)
        self.assertEqual(bought, ["Фуга"])
        self.assertFalse(blocked)

    def test_inconclusive_purchase_is_reported_as_unconfirmed_in_buy_and_roll(self):
        cards = [("Гисиленса", "2"), ("Фуга", "1")]
        for command in (lambda: board.cmd_buy("1"), lambda: board.cmd_roll("0", "Гисиленса", brief=True)):
            with self.subTest(command=command):
                out = io.StringIO()
                with patch("board.ocr.shop_cards", return_value=cards), patch("board.d.run") as gesture, \
                        patch("board.read_gold", side_effect=[16, 19]), contextlib.redirect_stdout(out):
                    command()
                gesture.assert_called_once()
                self.assertIn("bought: unconfirmed", out.getvalue())
                self.assertNotIn("bought: nothing", out.getvalue())

    def test_two_coin_reroll_cannot_be_attributed_to_a_two_coin_card(self):
        # Two actual rows at node 3-7. The entire row changed on a paid refresh, balance 11 -> 9.
        before = [("Искорка", "2"), ("Зарянка", "2"), ("Георгина", "3"),
                  ("Блэйд", "4"), ("Мортенакс Блэйд", "4")]
        rerolled = [("Анакса", "1"), ("Авантюрин", "4"), ("Трибби", "4"), ("Байлу", "2"), ("Светлячок", "2")]
        for row in (rerolled, [("", ""), *rerolled[1:]], [("", "")] * 5, [("", "2"), *before[1:]], before):
            with self.subTest(row=row), patch("board.ocr.shop_cards", return_value=row), \
                    patch("board.read_gold", side_effect=[11, 9]), patch("board.d.run"):
                self.assertEqual(board.buy_cards([1], before), ([], 9, True))

    def test_a_cleared_paid_slot_and_matching_neighbors_confirm_the_purchase(self):
        before = [("Гисиленса", "2"), ("Искорка", "2")]
        after = [("", ""), before[1]]
        with patch("board.ocr.shop_cards", return_value=after), patch("board.d.run"), \
                patch("board.read_gold", side_effect=[16, 14]):
            self.assertEqual(board.buy_cards([1], before), (["Гисиленса"], 14, False))
        # A simultaneous reward can exceed the price. A single OCR disappearance cannot prove this spend.
        with patch("board.ocr.shop_cards", return_value=after), patch("board.d.run"), \
                patch("board.read_gold", side_effect=[16, 19]):
            self.assertEqual(board.buy_cards([1], before), ([], 19, True))

    def test_several_unreadable_shop_names_do_not_consume_one_reroll(self):
        self.gold = 60
        with patch("board.ocr.shop_cards", return_value=[("", "")] * 5):
            board.cmd_roll("2", "Кафка", brief=True)
        self.assertEqual((self.gold, self.inputs), (60, 0))


class AffixLogTest(unittest.TestCase):
    def test_same_device_and_match_share_previews_and_resume_does_not_duplicate_them(self):
        with tempfile.TemporaryDirectory() as folder, patch("device.WORK", Path(folder)):
            with patch("device.serial", return_value="tablet-a"):
                board.record_affixes("Усиления: Growing Pains")
                board.record_affixes("Усиления: Growing Pains")
                self.assertTrue(board.growing_pains(board.saved_affixes()))
                self.assertEqual(len(board.saved_affixes()), 1)
            with patch("device.serial", return_value="tablet-b"):
                self.assertEqual(board.saved_affixes(), [])
            with patch("device.serial", return_value="tablet-a"):
                board.reset_affixes()
                self.assertEqual(board.saved_affixes(), [])


class ChestTest(unittest.TestCase):
    def test_default_chest_has_no_implicit_build(self):
        with patch.dict(os.environ, {"HSR_ITEMS": ""}):
            self.assertEqual(board.item_prefs(()), [])

    def test_without_a_matching_preference_preserve_the_open_choice(self):
        frames = [fixture("board47"), fixture("chest"), fixture("board47")]
        inputs = []
        labels = [[(220, 801, 40, 12, "Открыть")], [], []]
        with patch("board.ensure_shop"), patch("board.grab_view", side_effect=frames), \
                patch("board.ocr.view_text", side_effect=labels), patch("board.state", return_value="chest"), \
                patch("board.parse.chest_names", return_value=["Один", "Два", "Три", "Четыре"]), \
                patch("board.d.run", side_effect=inputs.append), self.assertRaises(SystemExit):
            board.open_chests(("Пистолет мира",))
        self.assertEqual(len(inputs), 1)  # open the chest, leave its contents untouched

    def test_abbreviated_item_preference_requires_a_unique_title(self):
        names = ["Пистолет мира", "Перочинный нож", "Боевой нож", "Меч"]
        self.assertEqual(board.preferred_chest_card(names, ["пистолет"]), 1)
        self.assertIsNone(board.preferred_chest_card(names, ["нож"]))
        self.assertEqual(board.preferred_chest_card(names, ["нож", "меч"]), 4)
        self.assertEqual(board.preferred_chest_card(["Нож", "Боевой нож"], ["нож"]), 1)
        self.assertEqual(board.preferred_chest_card(["Боевой нож"] * 2, ["нож"]), 1)


class TextRegionTest(unittest.TestCase):
    def test_cli_recognizes_only_the_crop_at_full_resolution_and_reports_global_coordinates(self):
        frame = Image.new("RGB", (1400, 934))
        seen = []
        def recognize(path):
            with Image.open(path) as crop:
                seen.append(crop.size)
            return [(2, 4, 10, 7, "слово")]
        with tempfile.TemporaryDirectory() as scratch, patch("device.WORK", Path(scratch)), \
                patch("hsr.screen.view_from", return_value=(["100", "200", "80", "40"], frame)), \
                patch("ocr.boxes", side_effect=recognize), contextlib.redirect_stdout(io.StringIO()) as output:
            hsr.cmd_text("100", "200", "80", "40")
        self.assertEqual(seen, [(1000, 667), (80, 40)])
        self.assertIn("102 204 10 7\tслово", output.getvalue())


@unittest.skipUnless(HAS_OCR, "requires macOS Vision")
class PriceFixtureTest(unittest.TestCase):
    def test_prices_on_existing_screens(self):
        self.assertEqual(ocr.refresh_price(fixture("shop")), 2)
        for name in ("shop", "board47", "orbs47", "orb_blocked47"):
            with self.subTest(frame=name):
                self.assertEqual(ocr.xp_price(fixture(name)), 4)

    def test_ocr_reads_changed_button_digits_on_the_same_layout(self):
        view = fixture("shop").copy()
        draw = ImageDraw.Draw(view)
        font = ImageFont.truetype(ocr.LABEL_FONT, 25)
        draw.rectangle((1304, 464, 1333, 492), fill="white")
        draw.text((1306, 466), "3", fill="black", font=font, anchor="lt")
        draw.rectangle((105, 846, 132, 873), fill="#383e50")
        draw.text((107, 850), "5", fill="white", font=font, anchor="lt")
        self.assertEqual(ocr.refresh_price(view), 3)
        self.assertEqual(ocr.xp_price(view), 5)
