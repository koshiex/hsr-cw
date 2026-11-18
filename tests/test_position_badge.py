import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import board
import device as d
import parse
import readiness
import roster_cache
from tests.fixtures_env import fixture


class PositionBadgeTest(unittest.TestCase):
    def test_guinaifen_has_two_white_squares_above_red_hair(self):
        path = Path(__file__).parent / 'season47' / 'guinaifen31.png'
        with Image.open(path) as source:
            self.assertIsNone(source.crop((0, 0, source.width, 155)).getbbox())
            self.assertIsNone(source.crop((0, 376, source.width, source.height)).getbbox())
            view = d.to_view(source.convert('RGB'))
        self.assertFalse(board.misplaced(view, 'o3'))
        self.assertFalse(any('hsr info o3' in message for message in readiness.row_advice(view)))

    def test_hollow_neighbour_and_red_square_survive_across_both_rows_and_layouts(self):
        for name, token in [('board6', 'f2'), ('board7', 'o2'), ('board47', 'o3'), ('orbs47', 'f3')]:
            with self.subTest(name=name):
                self.assertTrue(board.misplaced(fixture(name), token))

    def test_verified_dual_role_overrides_conflicting_pixels_and_old_names_still_read(self):
        with tempfile.TemporaryDirectory() as folder, patch('device.WORK', Path(folder)):
            view = fixture('board47')
            key = roster_cache.portrait_key(view, 'o3')
            path = Path(folder) / 'portraits' / (key + '.json')
            path.parent.mkdir()
            path.write_text(json.dumps('Персонаж'))
            self.assertEqual(roster_cache.cached(key), 'Персонаж')
            self.assertIsNone(roster_cache.cached_position(key))
            self.assertTrue(board.misplaced(view, 'o3'))
            roster_cache.remember(key, parse.UnitInfo(name='Персонаж', position='На поле/вне поля'))
            self.assertEqual(roster_cache.cached(key), 'Персонаж')
            self.assertEqual(roster_cache.cached_position(key), 'На поле/вне поля')
            self.assertFalse(board.misplaced(view, 'o3'))
            roster_cache.remember(key, parse.UnitInfo(name='Персонаж', position='На поле'))
            self.assertTrue(board.misplaced(view, 'o3'))

    def test_info_records_the_position_on_the_portrait_that_was_tapped(self):
        view = fixture('board47')
        rows = [(1050, 160, 110, 24, 'Гуйнайфэнь'), (1044, 216, 125, 21, 'На поле/вне поля')]
        with tempfile.TemporaryDirectory() as folder, patch('device.WORK', Path(folder)), \
                patch('board.grab_view', side_effect=[view, fixture('unitpanel')]), patch('board.ensure_shop'), \
                patch('screen.grab_view', return_value=view), patch('device.adb', side_effect=AssertionError('offline')), \
                patch('board.close_layers'), patch('device.run'), patch('ocr.view_text', return_value=rows):
            board.cmd_info('o3')
            key = roster_cache.portrait_key(view, 'o3')
            self.assertEqual(roster_cache.cached_position(key), 'На поле/вне поля')
