import os
import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from tests.fixtures_env import fixture
import readiness
import flow


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.final = Image.open(Path(__file__).parent / 'readiness' / 'kafka47.jpg').convert('RGB')

    def test_projector_completes_three_star_firefly_on_final_board(self):
        report = readiness.inspect_board(self.final, [])
        self.assertIsNotNone(report.projector)
        self.assertEqual(report.promotions, [('f2', 8, 9, ('b4', 'b5', 'b9'))])
        self.assertIn('Светлячок', '\n'.join(report.lines()))

    def test_two_newly_selected_items_remain_in_inventory(self):
        report = readiness.inspect_board(self.final, [])
        self.assertEqual(report.items, {'e1': 'Знамя победы', 'e2': 'Обезоруживающий удар: Привилегия'})
        self.assertEqual(report.equipped['o2'], 0)
        self.assertEqual(report.equipped['o5'], 2)
        self.assertEqual(report.equipped['f2'], 3)

    def test_one_early_projector_can_promote_either_eligible_pair(self):
        view = Image.open(Path(__file__).parent / 'readiness' / 'plane2.jpg').convert('RGB')
        report = readiness.inspect_board(view, [])
        self.assertEqual(report.promotions, [('f1', 2, 3, ('b1',)), ('f2', 2, 3, ('b2',))])
        self.assertEqual(report.names, {'f1': 'Бутхилл', 'f2': 'Светлячок'})

    def test_four_cost_hero_and_full_strength_portrait_have_no_false_offer(self):
        view = self.final.copy()
        view.paste((80, 130, 119), (775, 836, 814, 840))  # same rarity as Firefly, different portrait
        view.paste((140, 115, 232), (545, 836, 586, 840))  # actual duplicate would cost four
        self.assertFalse(readiness.inspect_board(view, []).promotions)

    def test_cli_reads_an_image_without_a_device_or_configured_profile(self):
        output = StringIO()
        png = Path(__file__).parent / 'readiness' / 'kafka47.jpg'
        rows = [(350, 48, 36, 16, '3-7')]
        with patch.dict(os.environ), patch('device.grab', side_effect=AssertionError('unexpected device capture')), \
                patch('ocr.view_text', return_value=rows), redirect_stdout(output):
            os.environ.pop('HSR_PROFILE', None)
            flow.COMMANDS['ready']('--png', str(png))
            self.assertNotIn('HSR_PROFILE', os.environ)
        self.assertIn('8/9', output.getvalue())
        self.assertIn('Светлячок', output.getvalue())

    def run_fight(self, frame, force, *, should_stop):
        output = StringIO()
        with ExitStack() as stack:
            stack.enter_context(redirect_stdout(output))
            stack.enter_context(patch.dict(os.environ, {'HSR_FORCE': force}))
            stack.enter_context(patch('flow.grab_view', return_value=frame))
            stack.enter_context(patch('flow.ensure_shop'))
            stack.enter_context(patch('board.find_orbs', return_value=[]))
            stack.enter_context(patch('track.confirm_hints', return_value=0))
            stack.enter_context(patch('run_history.record_preflight'))
            stack.enter_context(patch('ocr.view_text', return_value=[]))
            tap = stack.enter_context(patch('device.tap'))
            if should_stop:
                with self.assertRaises(SystemExit) as stop:
                    flow.begin_fight()
                self.assertIn('hsr place 1188,141:f2', str(stop.exception))
                self.assertIn('HSR_FORCE=1 hsr fight', str(stop.exception))
                tap.assert_not_called()
            else:
                flow.begin_fight()
                tap.assert_called_once_with('to_battle', 4)
        return output.getvalue()

    def test_fight_stops_before_spending_confirmed_three_star_opportunity(self):
        self.assertIn('8/9', self.run_fight(self.final, '', should_stop=True))

    def test_unknown_name_keeps_the_same_verified_three_star_opportunity(self):
        with patch("readiness.recognize", return_value=""):
            self.run_fight(self.final, "", should_stop=True)

    def test_force_starts_fight_and_preserves_promotion_advice(self):
        self.assertIn('8/9', self.run_fight(self.final, '1', should_stop=False))

    def test_early_two_star_promotion_is_advisory(self):
        frame = Image.open(Path(__file__).parent / 'readiness' / 'plane2.jpg').convert('RGB')
        self.assertIn('2/3', self.run_fight(frame, '', should_stop=False))

    def test_hiding_projector_or_one_copy_removes_immediate_upgrade(self):
        for box in [(1150, 102, 1228, 181), (1080, 705, 1192, 856)]:
            with self.subTest(box=box):
                view = self.final.copy()
                view.paste((40, 35, 120), box)
                self.assertEqual(readiness.inspect_board(view, []).promotions, [])

    def test_empty_equipment_column_is_not_confused_with_the_orb(self):
        self.assertEqual(readiness.inventory(fixture('orbs47')), {})

    def test_basic_equipment_and_second_column_still_count(self):
        self.assertEqual(list(readiness.inventory(fixture('board7'))), [f'e{i}' for i in range(1, 8)])
