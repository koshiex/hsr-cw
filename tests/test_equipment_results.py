import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import board
import dialogs
from tests.fixtures_env import fixture


class EquipmentResultsTest(unittest.TestCase):
    def setUp(self):
        self.final = Image.open(Path(__file__).parent / 'readiness' / 'kafka47.jpg').convert('RGB')

    def test_coloured_frames_and_orb_background_are_distinguished(self):
        self.assertEqual(board.item_slots(self.final), ['e1', 'e2'])
        self.assertEqual(board.item_slots(fixture('orbs47')), [])
        self.assertEqual(len(board.item_slots(fixture('board7'))), 7)

    def equip_banner(self, change_gear=True):
        # Simulate the observed board transition: equip e1, then e2 slides into e1.
        after = self.final.copy()
        after.paste(self.final.crop((1295, 255, 1369, 329)), (1295, 185))
        after.paste(self.final.crop((1295, 327, 1369, 400)), (1295, 255))
        if change_gear:
            icon = self.final.crop((1303, 193, 1361, 251)).resize((36, 36))
            after.paste(icon, (518, 608))  # o2, formerly empty
        return after

    def test_equip_requires_inventory_removal_and_the_same_hero_gaining_an_item(self):
        equipped = self.equip_banner()
        self.assertIn('equipped', board.equipment_result(self.final, equipped, 'e1', 'o2'))
        for after in (self.equip_banner(False), fixture('shop')):
            message = board.equipment_result(self.final, after, 'e1', 'o2')
            self.assertIn('unknown', message)
            self.assertIn('hsr ready', message)
        changed_owner = equipped.copy()
        changed_owner.paste(self.final.crop((828, 530, 900, 602)), (500, 530))
        self.assertIn('unknown', board.equipment_result(self.final, changed_owner, 'e1', 'o2'))

    def test_unchanged_inventory_is_reported_after_the_actual_drag(self):
        out = StringIO()
        with patch('board.grab_view', return_value=self.final), patch('board.ensure_shop'), \
                patch('device.run'), patch('board.report'), redirect_stdout(out):
            board.cmd_equip('e1', 'o2')
        self.assertIn('inventory', out.getvalue())
        self.assertIn('e1', out.getvalue())
        self.assertIn('0/3', out.getvalue())

    def test_place_accepts_the_same_coordinates_as_the_existing_drag_command(self):
        out = StringIO()
        with patch('board.grab_view', side_effect=[self.final, self.equip_banner()]), \
                patch('board.ensure_shop'), patch('device.run'), redirect_stdout(out):
            board.drag_unit('1332,222:536,566')
        self.assertIn('equipped', out.getvalue())
        self.assertIn('o2', out.getvalue())

    def test_known_chest_and_privilege_rewards_are_still_in_the_returned_inventory(self):
        for entry, slot, title in ((dialogs.cmd_chest, 'e1', 'Знамя победы'),
                                   (dialogs.cmd_choose, 'e2', 'Обезоруживающий удар: Привилегия')):
            with self.subTest(entry=entry.__name__):
                out = StringIO()
                state = 'chest' if entry is dialogs.cmd_chest else 'privilege'
                x = 390 if state == 'chest' else 580
                rows = [(x, 248, 100, 22, title)]
                with patch('dialogs.grab_view', side_effect=[fixture('chest'), self.final]), \
                        patch('dialogs.state', return_value=state), patch('ocr.view_text', return_value=rows), \
                        patch('device.run'), patch('dialogs.report'), patch('dialogs.settle_and_look'), redirect_stdout(out):
                    entry('1')
                self.assertIn('inventory', out.getvalue())
                self.assertIn(title, out.getvalue())
                self.assertIn(slot, out.getvalue())

    def test_reward_without_recognizable_name_or_visible_inventory_is_explicitly_unknown(self):
        message = board.reward_result(fixture('shop'), 'Знамя победы')
        self.assertIn('unknown', message)
        self.assertIn('hsr ready', message)

    def test_new_inventory_tile_is_reported_from_before_and_after_opening_a_chest(self):
        before = self.final.copy()
        before.paste(self.final.crop((1295, 327, 1369, 400)), (1295, 255))
        message = board.reward_result(self.final, 'Новый предмет', before)
        self.assertIn('inventory', message)
        self.assertIn('e2', message)
        self.assertIn('1 → 2', message)

    def test_generic_chest_item_is_checked_against_tooltip_on_the_visible_board(self):
        out = StringIO()
        board_view = fixture('board6')
        with patch('dialogs.grab_view', side_effect=[fixture('chest'), board_view]), \
                patch('ocr.view_text', return_value=[(390, 248, 100, 22, 'Эфирное сверло')]), \
                patch('device.run'), patch('board.list_items', return_value=[('e3', 'Эфирное сверло / Простая экипировка')]), \
                patch('dialogs.report'), redirect_stdout(out):
            dialogs.cmd_chest('1')
        self.assertIn('inventory', out.getvalue())
        self.assertIn('Эфирное сверло (e3)', out.getvalue())

    def test_missing_ocr_keeps_explicit_chest_choice_available(self):
        out = StringIO()
        with patch('dialogs.grab_view', side_effect=[fixture('chest'), self.final]), \
                patch('ocr.view_text', side_effect=SystemExit('OCR unavailable')), \
                patch('device.run') as gesture, patch('dialogs.report'), redirect_stdout(out):
            dialogs.cmd_chest('1')
        gesture.assert_called_once()
        self.assertIn('unknown', out.getvalue())
        self.assertIn('e1 Знамя победы', out.getvalue())


if __name__ == '__main__':
    unittest.main()
