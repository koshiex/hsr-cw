"""Protagonist armor on the anonymized 2-1 detail screen. No device or currency is used."""
import contextlib
import io
import unittest
from unittest.mock import patch

from PIL import Image

import armor
import flow
import screen
from tests.fixtures_env import fixture
from tests.test_ocr_fixtures import HAS_OCR


class ArmorActionsTest(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.stack.enter_context(patch("device.adb", side_effect=AssertionError("offline")))
        self.slot = armor.ArmorSlot(title="Броня", price=1, button=(580, 622))
        self.details = armor.Details("2-1", 2, [self.slot, armor.ArmorSlot(unlock="2-7")], "")
        self.open_details = armor.open_details
        self.stack.enter_context(patch("armor.open_details", return_value=object()))
        self.stack.enter_context(patch("armor.grab_view", return_value=object()))
        self.stack.enter_context(patch("armor.state", return_value="armor_details"))
        self.stack.enter_context(patch("armor.inspect", side_effect=lambda view, **kwargs: self.details))
        self.inputs = self.stack.enter_context(patch("armor.d.tap"))

    def test_locked_unaffordable_and_mismatching_price_do_not_press(self):
        for slot, budget, price, balance in (("2", None, 1, 1), ("1", "2", 1, 3),
                                             ("1", None, 2, 1), ("1", None, None, 2), ("1", None, 1, None)):
            with self.subTest((slot, budget, price, balance)):
                self.details.balance = balance
                self.slot.price = price
                with self.assertRaises(SystemExit):
                    armor.cmd_armor_reselect(slot, budget)
                self.inputs.assert_not_called()

    def test_explicit_reselection_taps_only_the_read_button_and_hands_off(self):
        with patch("armor.d.wait_until", return_value=Image.new("RGB", (1400, 934))) as wait, \
                patch("armor.state", side_effect=["armor_details", "protagonist"]), patch("flow.look") as look:
            armor.cmd_armor_reselect("1", "1")
        self.inputs.assert_called_once_with("580,622", 1)
        self.assertTrue(wait.called)
        self.assertTrue(look.called)

    def test_offer_changing_between_observation_and_input_is_not_pressed(self):
        changed = armor.Details("2-1", 2, [armor.ArmorSlot(title="Броня", price=2, button=(580, 622))], "")
        with patch("armor.inspect", side_effect=[self.details, changed]), self.assertRaises(SystemExit):
            armor.cmd_armor_reselect("1")
        self.inputs.assert_not_called()

    def test_unchanged_paid_screen_gets_no_retry(self):
        with patch("armor.d.wait_until", return_value=None), patch("armor.grab_view", return_value=object()), \
                patch("armor.state", return_value="armor_details"), self.assertRaises(SystemExit):
            armor.cmd_armor_reselect("1")
        self.assertEqual(self.inputs.call_count, 1)

    def test_unknown_screen_is_not_given_a_blind_board_tap(self):
        with patch("armor.grab_view", return_value=fixture("menu")), patch("armor.state", return_value="menu"), \
                self.assertRaises(SystemExit):
            self.open_details()
        self.inputs.assert_not_called()

    def test_board_without_the_armor_control_does_not_receive_the_open_tap(self):
        with patch("armor.grab_view", return_value=fixture("board6")), patch("armor.state", return_value="board"), \
                self.assertRaises(SystemExit):
            self.open_details()
        self.inputs.assert_not_called()
        self.assertTrue(screen.armor_entry_visible(screen.d.match_templates(fixture("board47"))))

    def test_handle_explicit_tutorial_only_with_armor_specific_instructions(self):
        with patch("armor.ocr.view_text", return_value=[(250, 250, 50, 20, "Нажмите, чтобы открыть Броню протагониста")]):
            self.assertTrue(armor.tutorial_prompt(fixture("board47")))
        with patch("armor.ocr.view_text", return_value=[(250, 250, 50, 20, "Нажмите, чтобы продолжить")]):
            self.assertFalse(armor.tutorial_prompt(fixture("board47")))


@unittest.skipUnless(HAS_OCR, "requires macOS Vision")
class ArmorFixtureTest(unittest.TestCase):
    def test_live_layout_identifies_price_wolf_task_portrait_and_locked_slot(self):
        view = fixture("armor_details47")
        self.assertEqual(screen.state(view), "armor_details")
        info = armor.inspect(view)
        self.assertEqual((info.node, info.balance), ("2-1", 1))
        first, second = info.slots
        self.assertEqual((first.title, first.carrier, first.price), ("Хрупкий убийца", "Гисиленса", 1))
        self.assertIn("40%", first.effect)
        self.assertTrue(first.button)
        self.assertEqual(second.unlock, "2-7")
        self.assertIsNone(second.button)
        self.assertIn("магазина 6", info.task)
        self.assertIn("прогресс 1/1", info.task)
        with patch("armor.d.tap", side_effect=AssertionError("offline --png")):
            self.assertTrue(flow.describe("armor_details", view))

    def test_unregistered_portrait_remains_unknown(self):
        view = fixture("armor_details47")
        view.paste((30, 30, 30), (508, 252, 572, 308))
        self.assertIsNone(armor.carrier(view, 540))
