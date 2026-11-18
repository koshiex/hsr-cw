"""Heads-up notifications are private even when the game template remains visible."""
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

import dialogs
import ocr
from PIL import ImageDraw, ImageFont
from tests.test_ocr_fixtures import HAS_OCR
import flow
import hsr
import screen
from tests.fixtures_env import fixture


PRIVATE = [(630, 192, 105, 19, "PRIVATE_MOCK"), (640, 239, 85, 18, "Ответить")]
GAME = (630, 200, 95, 18, "Ячейка памяти")


class NotificationTest(unittest.TestCase):
    def setUp(self):
        self.frame = fixture("choice")

    def test_no_game_description_contains_notification_text_or_controls(self):
        with patch("ocr.view_text", return_value=[*PRIVATE, GAME]):
            for state in ("choice", "supply", "rail_shop", "chest", "privilege", "protagonist", "unitpanel",
                          "shop", "tea_meal", "battle"):
                with self.subTest(state=state):
                    details = str(flow.describe(state, self.frame))
                    self.assertNotIn("PRIVATE_MOCK", details)
                    self.assertNotIn("Ответить", details)

    def test_observe_returns_a_blocked_readonly_state_without_decision_details(self):
        with patch("screen.view_from", return_value=([], self.frame)), patch("screen.state", return_value="choice"), \
                patch("ocr.view_text", return_value=PRIVATE), redirect_stdout(StringIO()) as out:
            hsr.cmd_observe()
        data = json.loads(out.getvalue())
        self.assertEqual(data["blocked"], "notification")
        self.assertEqual(data["next"], "hsr look")
        self.assertNotIn("PRIVATE_MOCK", out.getvalue())

    def test_read_and_raw_text_hide_the_whole_overlay_including_an_explicit_crop(self):
        def read(view, name="ocr_view", region=None):
            return PRIVATE if region is None else [PRIVATE[0]]
        for command in (dialogs.cmd_read, hsr.cmd_text, lambda: hsr.cmd_text("610","180","150","40"),
                        lambda: hsr.cmd_text("610","180","150","40","--confidence")):
            with self.subTest(command=command), patch("dialogs.grab_view", return_value=self.frame), \
                    patch("dialogs.state", return_value="choice"), patch("screen.grab_view", return_value=self.frame), \
                    patch("ocr.view_text", side_effect=read), \
                    patch("ocr.view_text_scored", return_value=[(*PRIVATE[0], .99)]), redirect_stdout(StringIO()) as out:
                command()
                self.assertNotIn("PRIVATE_MOCK", out.getvalue())
                self.assertNotIn("Ответить", out.getvalue())

    def test_card_commands_and_automatic_companion_pick_do_not_tap_a_notification(self):
        actions = (("choice", lambda: dialogs.cmd_pick("1")), ("supply", lambda: dialogs.cmd_supply("1")),
                   ("rail_shop", lambda: dialogs.cmd_rail_buy("unlock")), ("wish", lambda: dialogs.cmd_choose("1")),
                   ("companion", lambda: screen.resolve_select_dialog("companion")))
        for state, action in actions:
            with self.subTest(state=state), patch("dialogs.grab_view", return_value=self.frame), \
                    patch("screen.grab_view", return_value=self.frame), patch("dialogs.state", return_value=state), \
                    patch("ocr.view_text", return_value=PRIVATE), patch("device.run") as run, patch("device.tap") as tap:
                with self.assertRaisesRegex(SystemExit, "уведомлен"):
                    action()
                run.assert_not_called()
                tap.assert_not_called()

    def test_clean_dialogs_keep_game_rows_without_system_chrome_or_split_uid(self):
        rows = [GAME, (630, 4, 80, 14, "PRIVATE_STATUS"), (630, 202, 110, 17, "U I D : 123 456 789")]
        with patch("ocr.view_text", return_value=rows):
            for state in ("choice", "rail_shop"):
                text = " ".join(flow.describe(state, self.frame))
                self.assertIn(GAME[4], text)
                self.assertNotIn("PRIVATE_STATUS", text)
                self.assertNotIn("123", text)

    @unittest.skipUnless(HAS_OCR, "requires macOS Vision")
    def test_native_vision_sees_the_heads_up_controls_outside_the_requested_crop(self):
        self.assertTrue(any(" | " in line for line in flow.describe("choice", self.frame)))
        draw = ImageDraw.Draw(self.frame)
        font = ImageFont.truetype(ocr.LABEL_FONT, 29)
        draw.rounded_rectangle((615, 160, 860, 265), radius=13, fill="white")
        draw.text((632, 175), "PRIVATE_MOCK", font=font, fill="black")
        draw.text((640, 221), "Ответить", font=font, fill="black")
        self.assertTrue(screen.notification_visible(ocr.view_text(self.frame)))
        with self.assertRaises(screen.NotificationVisible):
            screen.game_text(self.frame, "ocr_text", (620, 170, 850, 215))
        self.assertEqual(flow.describe("choice", self.frame), [screen.NOTIFICATION_NOTICE])

    def test_eight_digit_damage_is_public_only_in_the_damage_slot_of_a_result(self):
        frame = fixture("result")
        rows = [(925, 550, 83, 17, "123456789"), (4, 902, 120, 20, "UID: 987654321")]
        with patch("ocr.view_text", return_value=rows):
            self.assertEqual(screen.game_text(frame, "ocr_result"), rows[:1])
            self.assertEqual(screen.game_text(frame, "ocr_text"), [])
