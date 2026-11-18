import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.fixtures_env import fixture
import flow
import parse
import readiness
import run_history


def result(node, hp):
    return [(485, 205, 120, 15, f'Испытание окончено {node}'), (650, 355, 150, 15, f'HP команды {hp}')]


class FightHpTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.history = Path(folder.name) / 'history.jsonl'
        mocked = patch('run_history.path', return_value=self.history)
        mocked.start()
        self.addCleanup(mocked.stop)
        self.frame = fixture('result')

    def finish(self, node, hp):
        with patch('ocr.view_text', return_value=result(node, hp)) as read:
            text = run_history.record_result(self.frame)
        read.assert_called_once()
        return text

    def test_heal_before_boss_is_included_in_the_baseline_across_processes(self):
        run_history.record('result', 'LOST node 1-7 streak x0 HP 64 gold 26')
        run_history.record_preflight(parse.BoardStatus(node='1-9', hp=84))
        run_history.record('request', ['fight'])
        first = self.finish('1-9', '71')
        self.assertIn('ΔHP -13 (84 → 71)', first)
        run_history.record('request', ['cont'])
        self.assertEqual(self.finish('1-9', '71'), first)
        self.assertEqual(self.history.read_text().count('ΔHP -13'), 1)

    def test_new_preparation_supersedes_earlier_hp_and_heavy_loss_shows_next_commands(self):
        for hp in (51, 55, 55):
            run_history.record_preflight(parse.BoardStatus(node='3-4', hp=hp))
        text = self.finish('3-4', '30')
        self.assertIn('ΔHP -25 (55 → 30)', text)
        self.assertIn('hsr last-damage', text)
        self.assertIn('hsr ready', text)

    def test_attachment_without_matching_preparation_and_new_run_are_unknown(self):
        self.assertIn('ΔHP unknown', self.finish('2-7', '51'))
        run_history.record_preflight(parse.BoardStatus(node='3-4', hp=55))
        self.assertIn('ΔHP unknown', self.finish('3-5', '9'))
        run_history.record('start', 'new run')
        self.assertIn('ΔHP unknown', self.finish('3-4', '30'))

    def test_unknown_hp_never_becomes_zero_and_signed_result_is_preserved(self):
        run_history.record_preflight(parse.BoardStatus(node='3-7', hp=11))
        self.assertIn('ΔHP unknown', self.finish('3-7', '?'))
        self.assertIn('ΔHP -24 (11 → -13)', self.finish('3-7', '−13'))

    def test_retry_keeps_same_node_reading_but_a_fresh_unreadable_preparation_invalidates_it(self):
        run_history.record_preflight(parse.BoardStatus(node='2-7', hp=69))
        run_history.record_preflight(parse.BoardStatus(node='2-7'), retry=True)
        self.assertIn('ΔHP -18', self.finish('2-7', '51'))
        run_history.record_preflight(parse.BoardStatus(node='2-7'))
        self.assertIn('ΔHP unknown', self.finish('2-7', '51'))

    def test_real_early_board_flags_o3_and_the_free_front_position(self):
        advice = '\n'.join(readiness.row_advice(fixture('board47')))
        self.assertIn('hsr place o3:f1', advice)

    def test_live_result_look_reuses_history_and_offline_image_cannot_inherit_it(self):
        run_history.record_preflight(parse.BoardStatus(node='3-4', hp=55))
        rows = result('3-4', '30')
        with patch('ocr.view_text', return_value=rows) as read:
            self.assertIn('ΔHP -25', ' '.join(flow.describe('result', self.frame, live=True)))
            self.assertEqual(read.call_count, 1)
            self.assertIn('ΔHP unknown', ' '.join(flow.describe('result', self.frame)))

    def test_row_warnings_only_cover_deployed_units_and_offer_a_checked_slot(self):
        view = fixture('board47')
        occupied = {'f1', 'o1', 'b1'}
        with patch('board.occupied', side_effect=lambda _, t: t in occupied), \
                patch('board.misplaced', side_effect=lambda _, t: t in ('o1', 'b1')):
            advice = '\n'.join(readiness.row_advice(view))
        self.assertIn('hsr info o1', advice)
        self.assertIn('hsr place o1:f2', advice)
        self.assertNotIn('b1', advice)

    def test_board_warning_reuses_the_existing_preflight_ocr_before_the_gesture(self):
        view = fixture('board47')
        rows = [(350, 48, 36, 16, '3-4'), (1003, 52, 30, 16, '55')]
        with patch('flow.grab_view', return_value=view), patch('flow.ensure_shop'), patch('board.find_orbs', return_value=[]), \
                patch('track.confirm_hints', return_value=False), patch('ocr.view_text', return_value=rows) as read, \
                patch.dict(os.environ, {'HSR_FORCE': '1'}), patch('device.tap') as tap:
            flow.begin_fight()
        tap.assert_called_once_with('to_battle', 4)
        read.assert_called_once()
        self.assertIn('ΔHP -25', self.finish('3-4', '30'))
