"""Verify the evidence used by preparation commands when input is lost or the board changes."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

import board
from tests.fixtures_env import fixture


def copy_square(source, source_slot, destination, target_slot, radius=50):
    x, y = map(round, board.slot_xy(source_slot, source))
    dx, dy = map(round, board.slot_xy(target_slot, destination))
    box = (x - radius, y - radius, x + radius, y + radius)
    destination.paste(source.crop(box), (dx - radius, dy - radius))


class BoardReceiptsTest(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict('os.environ', {'HSR_PROFILE': '3200x2136'}))
        self.out = self.stack.enter_context(redirect_stdout(StringIO()))
        self.before = fixture('board47')
        self.current = self.before
        self.after = self.before
        self.inputs = []
        self.stack.enter_context(patch('board.grab_view', side_effect=lambda **_: self.current))
        self.stack.enter_context(patch('board.ensure_shop'))
        self.stack.enter_context(patch('board.close_layers'))
        self.stack.enter_context(patch('board.report'))
        self.stack.enter_context(patch('board.board_report', return_value=['board']))
        self.stack.enter_context(patch('board.game_text', return_value=[]))
        self.stack.enter_context(patch('board.ocr.gold', return_value=None))
        self.stack.enter_context(patch('board.d.invalidate'))
        self.stack.enter_context(patch('board.time.sleep'))
        self.stack.enter_context(patch('board.d.adb', side_effect=AssertionError('offline test')))
        self.stack.enter_context(patch('board.d.run', side_effect=self.gesture))

    def gesture(self, script):
        self.inputs.append(script)
        if 'sell_btn' in script or script.startswith('drag'):
            self.current = self.after
        elif script.startswith('tap '):
            self.current = fixture('unitpanel')

    def test_lost_unit_move_or_a_change_at_one_end_stops_batch(self):
        incomplete = self.before.copy()
        copy_square(self.before, 'f2', incomplete, 'f3')
        wrong_target = self.before.copy()
        copy_square(self.before, 'f3', wrong_target, 'f2')
        copy_square(self.before, 'o3', wrong_target, 'f3')
        for result in (self.before, incomplete, wrong_target, fixture('shop')):
            with self.subTest(result=result):
                self.current, self.after, self.inputs = self.before, result, []
                with self.assertRaisesRegex(SystemExit, 'unknown|unconfirmed'):
                    board.cmd_place('f2:f3', 'f3:f1')
                self.assertEqual(len(self.inputs), 1)

    def test_swapped_heroes_in_both_occupied_slots_are_confirmed(self):
        self.after = self.before.copy()
        copy_square(self.before, 'f2', self.after, 'f3')
        copy_square(self.before, 'f3', self.after, 'f2')
        board.cmd_place('f2:f3')
        self.assertIn('moved', self.out.getvalue())

    def test_same_portrait_in_two_slots_is_not_a_swap_receipt(self):
        same = self.before.copy()
        copy_square(self.before, 'f2', same, 'f3')
        self.current = self.after = same
        with self.assertRaisesRegex(SystemExit, 'unknown|unconfirmed'):
            board.cmd_place('f2:f3', 'f3:f1')
        self.assertEqual(len(self.inputs), 1)

    def test_cross_row_move_uses_real_bench_and_field_artwork(self):
        with Image.open(Path(__file__).parent / 'readiness' / 'plane2.jpg') as original:
            real = original.convert('RGB')
        before = real.copy()
        copy_square(real, 'f4', before, 'f1')
        self.current, self.after = before, before.copy()
        copy_square(real, 'b4', self.after, 'b1')
        copy_square(real, 'f1', self.after, 'f4')
        board.cmd_place('b1:f4')
        self.assertIn('moved', self.out.getvalue())

    def test_lost_sale_stops_before_opening_the_next_panel(self):
        with self.assertRaisesRegex(SystemExit, 'unknown|unconfirmed'):
            board.cmd_sell('b4', 'f2')
        self.assertEqual(len(self.inputs), 2)

    def test_sale_requires_the_original_slot_to_be_cleared(self):
        self.after = self.before.copy()
        copy_square(self.before, 'b3', self.after, 'b4')
        board.cmd_sell('b4')
        self.assertIn('sold', self.out.getvalue())

    def test_new_ore_hero_in_the_sold_slot_requires_a_balance_increase(self):
        self.after = self.before.copy()
        copy_square(self.before, 'f2', self.after, 'b4')
        with self.assertRaisesRegex(SystemExit, 'unconfirmed'):
            board.cmd_sell('b4')
        self.current = self.before
        with patch('board.ocr.gold', side_effect=lambda view: 30 if view is self.before else 32):
            board.cmd_sell('b4')
        self.assertIn('sold', self.out.getvalue())

    def test_a_changed_second_sale_target_is_preserved(self):
        self.after = self.before.copy()
        copy_square(self.before, 'b3', self.after, 'b4')
        copy_square(self.before, 'f3', self.after, 'f2')
        with self.assertRaisesRegex(SystemExit, 'target changed'):
            board.cmd_sell('b4', 'f2')
        self.assertEqual(len(self.inputs), 2)

    def test_unknown_consumable_effect_stops_a_chained_move(self):
        with self.assertRaisesRegex(SystemExit, 'batch stopped'):
            board.cmd_place('1188,141:f2', 'f2:f1')
        self.assertEqual(len(self.inputs), 1)

    def test_sale_of_an_empty_slot_never_sends_input(self):
        with self.assertRaises(SystemExit):
            board.cmd_sell('b3')
        self.assertFalse(self.inputs)

    def test_craft_requires_both_ingredients_to_be_replaced_by_a_product(self):
        with Image.open(Path(__file__).parent / 'readiness' / 'kafka47.jpg') as file:
            inventory = file.convert('RGB')
        missing_one = inventory.copy()
        copy_square(inventory, 'e3', missing_one, 'e2', radius=36)
        product = missing_one.copy()
        copy_square(fixture('board7'), 'e3', product, 'e1', radius=24)
        for observed in (inventory, missing_one):
            with self.subTest(observed=observed):
                self.current, self.after = inventory, observed
                with self.assertRaisesRegex(SystemExit, 'unknown|unconfirmed'):
                    board.cmd_craft('e1', 'e2')
        self.current, self.after = inventory, product
        board.cmd_craft('e1', 'e2')
        self.assertIn('crafted', self.out.getvalue())

    def test_craft_allows_reordering_but_preserves_an_unrelated_item(self):
        donor = fixture('board7')
        with Image.open(Path(__file__).parent / 'readiness' / 'kafka47.jpg') as file:
            before = file.convert('RGB')
        copy_square(donor, 'e3', before, 'e3', radius=36)
        result = before.copy()
        copy_square(before, 'e4', result, 'e3', radius=36)
        copy_square(before, 'e3', result, 'e1', radius=24)
        copy_square(donor, 'e4', result, 'e2', radius=24)
        lost_other = result.copy()
        copy_square(donor, 'e5', lost_other, 'e1', radius=24)
        self.current, self.after = before, lost_other
        with self.assertRaisesRegex(SystemExit, 'unconfirmed'):
            board.cmd_craft('e1', 'e2')
        self.current, self.after = before, result
        board.cmd_craft('e1', 'e2')
        self.assertIn('crafted in e2', self.out.getvalue())

    def test_two_copies_of_one_component_can_be_crafted(self):
        with Image.open(Path(__file__).parent / 'readiness' / 'kafka47.jpg') as file:
            before = file.convert('RGB')
        copy_square(before, 'e1', before, 'e2', radius=24)
        self.current, self.after = before, before.copy()
        copy_square(before, 'e3', self.after, 'e2', radius=36)
        copy_square(fixture('board7'), 'e3', self.after, 'e1', radius=24)
        board.cmd_craft('e1', 'e2')
        self.assertIn('crafted in e1', self.out.getvalue())
