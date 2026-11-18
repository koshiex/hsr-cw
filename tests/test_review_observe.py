import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

import hsr
import parse
import roster_cache
from tests.fixtures_env import fixture


class ObserveReviewTest(unittest.TestCase):
    def observe(self, state, view):
        output = io.StringIO()
        with patch("screen.state", return_value=state), patch("screen.view_from", return_value=([], view)), redirect_stdout(output):
            hsr.cmd_observe()
        return json.loads(output.getvalue())

    def test_final_distinguishes_outcomes(self):
        with patch("screen.check_notification") as check:
            for name, expected in [("final47", "WON"), ("final_lost", "LOST")]:
                self.assertEqual(self.observe("final", fixture(name))["outcome"], expected)
            self.assertEqual(check.call_count, 2)

    def test_resettable_columns_only(self):
        rows = [(200, 700, 70, 25, "Сбросы: 1"), (600, 700, 70, 25, "Сбросы: 0")]
        with patch("screen.game_text", return_value=rows) as read:
            result = self.observe("choice", fixture("choice"))
        self.assertEqual(result["strategy_resets"], [1, 0, None])
        self.assertTrue(result["next"].endswith("strategy-reroll 1"))
        read.assert_called_once()

    def test_shop_price_and_free_count_share_button_read(self):
        for text, expected in [("обновить 3", (3, 0)), ("бесплатное 2", (0, 2)),
                               ("бесплатное", (0, None)), ("?", (None, None))]:
            with self.subTest(text=text), patch("screen.game_shop_cards", return_value=[]), \
                    patch("ocr.gold", return_value=12), patch("ocr.refresh_button_text", return_value=text) as read:
                result = self.observe("shop", fixture("shop"))
                self.assertEqual((result["refresh_price"], result["free_refreshes"]), expected)
                read.assert_called_once()

    def test_cache_tolerates_noise_and_rejects_ambiguous_matches(self):
        face = np.full((16, 16, 3), 50, dtype=np.uint8)
        def key(value):
            with patch("readiness.portrait", return_value=value):
                return roster_cache.portrait_key(None, "f1")

        with tempfile.TemporaryDirectory() as folder, patch("device.WORK", Path(folder)):
            roster_cache.remember(key(face), parse.UnitInfo(name="A", position="На поле"))
            self.assertEqual(roster_cache.cached(key(face + 1)), "A")
            roster_cache.remember(key(face + 2), parse.UnitInfo(name="B", position="На поле"))
            self.assertIsNone(roster_cache.cached(key(face + 1)))
            self.assertIsNone(roster_cache.cached(key(face + 25)))
            self.assertEqual(roster_cache.cached(key(face + 2)), "B")
