import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import board
import flow
import parse
import run_history
from tests.fixtures_env import fixture


class LossShopReviewTest(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.stack.enter_context(patch('device.WORK', Path(folder)))
        self.stack.enter_context(patch('device.serial', return_value='offline-game'))
        self.output = self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.shop = fixture('shop')
        self.cards = [("Светлячок", "2"), ("Бутхилл", "1"), ("", ""), ("Светлячок", "2"), ("", "")]
        self.stack.enter_context(patch('board.ensure_shop'))
        self.stack.enter_context(patch('board.d.grab', return_value=self.shop))
        self.stack.enter_context(patch('board.game_shop_cards', side_effect=lambda _: list(self.cards)))
        self.stack.enter_context(patch('board.ocr.gold', return_value=8))
        self.stack.enter_context(patch('board.ocr.free_refreshes', return_value=0))
        self.stack.enter_context(patch('board.report'))
        self.gesture = self.stack.enter_context(patch('board.d.run'))

    def lose(self, node='3-4', before=55, after=30):
        run_history.record_preflight(parse.BoardStatus(node=node, hp=before))
        rows = [(485, 205, 120, 15, 'Испытание окончено ' + node),
                (650, 355, 150, 15, f'HP команды {after}'), (920, 550, 95, 14, '3,9 млн')]
        run_history.record_result(fixture('result'), rows)

    def test_each_refresh_and_autobuy_wait_for_the_actual_row_after_a_heavy_loss(self):
        self.lose()
        for price in (0, 2):
            with self.subTest(price=price), patch('ocr.refresh_price', return_value=price):
                with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
                    board.cmd_refresh()
                with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
                    board.cmd_roll('3', 'Фуга', 'Раппа', brief=True)
        self.gesture.assert_not_called()
        s = self.output.getvalue()
        for expected in ['3,9 млн', 'ΔHP -25', 'Фуга, Раппа', 'gold 8', '1:Светлячок(2)', '4:Светлячок(2)', 'hsr buy']:
            self.assertIn(expected, s)
        history = run_history.path()
        self.assertIn(str(history.with_suffix('.damage.png')), s)
        crop = history.with_suffix('.shop.png')
        self.assertIn(str(crop), s)
        with Image.open(crop) as image:
            self.assertLess(image.height, self.shop.height // 2)
            self.assertEqual(image.getpixel((0, 0)), self.shop.getpixel((board.SHOP_REVIEW_BOX[0], board.SHOP_REVIEW_BOX[1])))

    def test_fight_opens_shop_with_last_requested_targets_before_launch_even_with_force(self):
        run_history.record('request', ['prep', '4', 'Фуга', 'Раппа'])
        self.lose()
        frame = fixture('board47')
        with patch('flow.grab_view', return_value=frame), patch('flow.ensure_shop'), patch('board.find_orbs', return_value=[]), \
                patch('track.confirm_hints', return_value=False), patch('ocr.view_text', return_value=[]), \
                patch.dict(os.environ, {'HSR_FORCE': '1'}), patch('device.tap') as tap:
            with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
                flow.begin_fight()
        tap.assert_not_called()
        self.assertIn('Фуга, Раппа', self.output.getvalue())
        with patch('flow.grab_view', return_value=frame), patch('flow.state', return_value='notfull'), \
                patch.dict(os.environ, {'HSR_FORCE': '1'}), patch('device.tap') as tap:
            with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
                flow.begin_fight()
        tap.assert_not_called()

    def test_expand_purchases_without_refresh_then_accept_only_this_loss(self):
        self.lose()
        with patch('board.buy_cards', return_value=(['Светлячок', 'Светлячок'], 4, False)) as buy:
            board.cmd_roll('0', 'Светлячок', brief=True)
            buy.assert_called_once_with([1, 4], self.cards)
        board.cmd_shop_review('--accept')
        self.lose()  # Reading the same result twice must not re-arm its review.
        with patch('board.refresh_shop', return_value=True) as refresh:
            board.cmd_refresh()
            refresh.assert_called_once()
        self.lose('3-5', 30, 9)
        with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
            board.cmd_refresh()
        run_history.record('start', 'new run')
        with patch('board.refresh_shop', return_value=True) as refresh:
            board.cmd_refresh()
            refresh.assert_called_once()

    def test_ordinary_loss_with_two_affordable_fireflies_is_also_reviewed(self):
        self.lose('2-4', 75, 65)
        with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
            board.cmd_refresh()
        self.assertIn('ΔHP -10', self.output.getvalue())
        with patch('board.buy_cards', return_value=(['Светлячок', 'Светлячок'], 4, False)) as buy:
            board.cmd_buy('1', '4')
            buy.assert_called_once_with([1, 4], self.cards)
        board.cmd_shop_review('--accept')
        with patch('board.refresh_shop', return_value=True) as refresh:
            board.cmd_refresh()
            refresh.assert_called_once()

    def test_win_final_and_unknown_outcome_do_not_block(self):
        self.lose()
        for event, value in [('result', 'WON node 3-5'), ('result', '? node 3-6'), ('final', 'LOST')]:
            run_history.record(event, value)
            with self.subTest(event=event, value=value), patch('board.refresh_shop', return_value=True) as refresh:
                board.cmd_refresh()
                refresh.assert_called_once()

    def test_stale_or_unconfirmed_shop_does_not_clear_loss(self):
        self.lose('2-5', 18, 8)  # Next equal loss would eliminate the team.
        with patch('board.state', return_value='board'), self.assertRaisesRegex(SystemExit, 'shop'):
            board.cmd_shop_review('--accept')
        with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
            board.cmd_refresh()

    def test_resume_from_legacy_result_and_concurrent_new_loss_keep_the_right_review(self):
        run_history.record('result', 'LOST node 2-4 streak x0 HP 65 gold 17')
        pending = run_history.current_shop_review().pending
        self.assertTrue(pending)
        run_history.record('start', 'new run')
        run_history.record('result', 'LOST node 2-4 streak x0 HP 65 gold 17')
        with self.assertRaisesRegex(SystemExit, 'изменился'):
            run_history.accept_shop_review(pending)
        with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
            board.cmd_refresh()

    def test_weak_repeat_of_the_same_result_keeps_the_confirmed_loss_and_its_receipt(self):
        self.lose('2-4', 75, 65)
        damage = run_history.path().with_suffix('.damage.png')
        before = damage.read_bytes()
        run_history.record_result(Image.new('RGB', self.shop.size), [(485, 205, 120, 15, '2-4')])
        self.assertEqual(damage.read_bytes(), before)
        with self.assertRaisesRegex(SystemExit, 'shop-review --accept'):
            board.cmd_refresh()
        self.assertIn('ΔHP -10', self.output.getvalue())
        board.cmd_shop_review('--accept')
        run_history.record('result', 'LOST node ? streak x? HP 65 gold ? | ΔHP unknown | damage ? / ? / ?')
        self.assertFalse(run_history.current_shop_review().pending)
