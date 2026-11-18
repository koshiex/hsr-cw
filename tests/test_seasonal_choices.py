import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import dialogs
import screen
from tests.test_ocr_fixtures import HAS_OCR
import device as d
from tests.fixtures_env import fixture


def seasonal(name):
    with Image.open(Path(__file__).parent / 'season47' / f'{name}.jpg') as image:
        return d.to_view(image.convert('RGB'))


def row(x, y, text):
    return (x, y, 40, 16, text)


class SeasonalChoiceTest(unittest.TestCase):
    def test_rail_free_unlock_replaces_one_card_with_four_at_zero_balance(self):
        start, end = seasonal('rail27-before'), seasonal('rail27-after')
        out = StringIO()
        with patch('dialogs.grab_view', side_effect=[start, end]), patch('ocr.view_text', return_value=[]), \
                patch('device.run'), patch('flow.look'), redirect_stdout(out):
            dialogs.cmd_rail_buy('unlock')
        self.assertIn('1 → 4', out.getvalue())
        with patch('dialogs.grab_view', return_value=end), patch('ocr.view_text', return_value=[]), patch('device.run') as tap:
            with self.assertRaises(SystemExit):
                dialogs.cmd_rail_buy('unlock')
            tap.assert_not_called()

    def test_purchase_requires_a_provable_currency_difference(self):
        shop = seasonal('rail27-after')
        old = [row(376, 86, '60'), row(245, 329, 'Сила вне поля I'), row(381, 332, '15')]
        new = [row(376, 86, '45'), row(245, 329, 'Обновить всё'), row(381, 332, '15')]
        for after, expected in ((new, '60 → 45'), (old, 'unknown'), ([], 'unknown')):
            out = StringIO()
            with patch('dialogs.grab_view', return_value=shop), patch('ocr.view_text', side_effect=[old, after]), \
                    patch('device.run'), patch('flow.look'), redirect_stdout(out):
                dialogs.cmd_rail_buy('1')
            self.assertIn(expected, out.getvalue())

    def test_reroll_requires_a_disclosed_price_balance_and_explicit_spend_cap(self):
        modal = fixture('protagonist47')
        rows = [(*row(1110, 365, 'Мгновенное продвижение'), 1.0)]
        for price, gold, cap in ((1, 13, None), (2, 13, '1'), (2, 1, '2'), (None, 13, '2'), (1, None, '2')):
            with self.subTest(price=price, gold=gold, cap=cap), patch('dialogs.require', return_value=modal), \
                    patch('dialogs.game_text', return_value=rows), \
                    patch('dialogs.lead_balance', return_value=gold, create=True), \
                    patch('dialogs.reroll_button', return_value=(price, (1192, 677)), create=True), \
                    patch('device.run') as tap, redirect_stdout(StringIO()) as out:
                if cap is None:
                    dialogs.cmd_lead_reroll('2')
                    self.assertIn('hsr lead-reroll 2 1', out.getvalue())
                else:
                    with self.assertRaises(SystemExit):
                        dialogs.cmd_lead_reroll('2', cap)
                tap.assert_not_called()

    def test_refresh_receipt_requires_the_requested_title_and_exact_debit(self):
        modal = fixture('protagonist47')
        before = [(*row(1110, 365, 'Мгновенное продвижение'), 1.0)]
        for title, remaining, expected in (('Гормон усиления', 12, 'lead-reroll confirmed'),
                                           ('Гормон усиления', 13, 'lead-reroll unconfirmed'),
                                           ('Гормон усиления', 10, 'lead-reroll unconfirmed'),
                                           ('Гормон усиления', 15, 'lead-reroll unconfirmed'),
                                           ('Гормон усиления', None, 'lead-reroll unconfirmed'),
                                           ('Мгновенное продвиженме', 12, 'lead-reroll unconfirmed')):
            after = [(*row(1110, 365, title), 1.0)]
            with self.subTest(remaining=remaining, title=title), patch('dialogs.grab_view', return_value=modal), \
                    patch('dialogs.game_text', side_effect=[before, before, after]), \
                    patch('dialogs.lead_balance', side_effect=[13, 13, remaining], create=True), \
                    patch('dialogs.reroll_button', return_value=(1, (1192, 677)), create=True), \
                    patch('device.run') as tap, patch('flow.look'), redirect_stdout(StringIO()) as out:
                dialogs.cmd_lead_reroll('2', '1')
                tap.assert_called_once_with("tap 1192,677; wait 1.5")
                self.assertIn(expected, out.getvalue())
                if remaining is not None:
                    self.assertIn(f'13 → {remaining}', out.getvalue())
                    if expected.endswith(' confirmed'):
                        self.assertIn(f'списано {13 - remaining}', out.getvalue())
                    else:
                        self.assertIn(f'изменение баланса {remaining - 13:+d}', out.getvalue())

    def test_offer_becoming_unaffordable_before_input_is_not_refreshed(self):
        modal = fixture('protagonist47')
        rows = [(*row(1110, 365, 'Мгновенное продвижение'), 1.0)]
        for cost, coins in ((2, 13), (1, 0)):
            with self.subTest(cost=cost, coins=coins), patch('dialogs.grab_view', return_value=modal), \
                    patch('dialogs.game_text', return_value=rows), patch('dialogs.lead_balance', side_effect=[13, coins]), \
                    patch('dialogs.reroll_button', side_effect=[(1, (1192, 677)), (cost, (1192, 677))]), \
                    patch('device.run') as inputs, self.assertRaises(SystemExit):
                dialogs.cmd_lead_reroll('2', '1')
            inputs.assert_not_called()

    def test_free_card_change_has_a_zero_spend_receipt(self):
        modal = fixture('protagonist47')
        before, after = [(*row(1110, 365, 'Мгновенное продвижение'), 1.0)], [(*row(1110, 365, 'Гормон усиления'), 1.0)]
        with patch('dialogs.grab_view', return_value=modal), patch('dialogs.game_text', side_effect=[before, before, after]), \
                patch('dialogs.lead_balance', return_value=0), patch('dialogs.reroll_button', return_value=(0, (1192, 677))), \
                patch('device.run') as gesture, patch('flow.look'), redirect_stdout(StringIO()) as out:
            dialogs.cmd_lead_reroll('2', '0')
        gesture.assert_called_once()
        self.assertIn('lead-reroll confirmed', out.getvalue())
        self.assertIn('списано 0', out.getvalue())

    def test_wrong_carrier_or_wrong_armor_sends_no_confirmation(self):
        before, ready = fixture('protagonist47'), seasonal('lead-ready')
        for slot, side in (('f1', '1'), ('f3', '2')):
            with self.subTest(slot=slot, side=side), patch('dialogs.grab_view', side_effect=[before, ready]), \
                    patch('ocr.view_text', return_value=[]), patch('device.run') as inputs, \
                    patch('dialogs.settle_and_look') as settle:
                with self.assertRaisesRegex(SystemExit, 'lead unconfirmed'):
                    dialogs.cmd_lead(slot, side)
                self.assertEqual(inputs.call_count, 1)
                self.assertIn('drag', inputs.call_args.args[0])
                self.assertNotIn('692,830', inputs.call_args.args[0])
                settle.assert_not_called()

    def test_lead_distinguishes_the_selected_portrait_and_indirect_confirmation(self):
        start, ready = fixture('protagonist47'), seasonal('lead-ready')
        self.assertTrue(dialogs.lead_ready(start, ready, (740, 545), 0))
        self.assertFalse(dialogs.lead_ready(start, ready, (580, 545), 0))
        self.assertFalse(dialogs.lead_ready(start, ready, (740, 545), 1))
        out = StringIO()
        with patch('dialogs.grab_view', side_effect=[start, ready, fixture('board47')]), \
                patch('ocr.view_text', return_value=[row(140, 366, 'Обновление обзора')]), \
                patch('device.run'), patch('dialogs.settle_and_look'), redirect_stdout(out):
            dialogs.cmd_lead('f3', '1')
        self.assertIn('косвенно', out.getvalue())
        self.assertIn('Обновление обзора', out.getvalue())

    def test_selection_without_visible_card_count_leaves_the_dialog_open(self):
        dialog = fixture('companion')
        with patch('dialogs.grab_view', return_value=dialog), patch('ocr.view_text', return_value=[]), patch('device.run') as tap:
            with self.assertRaisesRegex(SystemExit, 'hsr select N M'):
                dialogs.cmd_select('1')
            tap.assert_not_called()

    def test_talisman_and_privilege_have_distinct_real_card_counts(self):
        rows = [row(x, 326, 'Подробнее') for x in (345, 610, 875, 1140)]
        self.assertEqual(dialogs.chest_centers(rows), [365, 630, 895, 1160])
        # The archived figures are previews. Their OCR anchors and names establish the client layout.
        for name, kind, command, invalid in (('talisman', 'chest', dialogs.cmd_chest, '5'),
                                             ('privilege', 'privilege', dialogs.cmd_choose, '3')):
            with self.subTest(kind=kind), patch('dialogs.grab_view', return_value=seasonal(name)), \
                    patch('dialogs.state', return_value=kind), patch('ocr.view_text', return_value=rows), patch('device.run') as tap:
                with self.assertRaises(SystemExit):
                    command(invalid)
                tap.assert_not_called()

@unittest.skipUnless(HAS_OCR, "requires macOS Vision")
class RerollPriceFixtureTest(unittest.TestCase):
    def test_both_real_buttons_and_the_moved_selected_button_show_one_coin(self):
        before = fixture("protagonist47")
        selected = seasonal("lead-ready")
        positions = []
        for frame in (before, selected):
            rows = screen.game_text(frame, "lead_prices", scored=True)
            self.assertEqual(dialogs.lead_balance(frame, rows), 13)
            left, right = [dialogs.reroll_button(frame, rows, x) for x in dialogs.ARMOR_CENTERS]
            self.assertEqual([left[0], right[0]], [1, 1])
            self.assertLess(left[1][0], 340)
            self.assertGreater(right[1][0], 1000)
            positions.append(left[1][1])
        self.assertGreater(positions[1] - positions[0], 20)

    def test_full_page_digits_without_matching_price_or_wallet_ink_do_not_authorize_a_reroll(self):
        frame = fixture("protagonist47")
        rows = screen.game_text(frame, "lead_prices", scored=True)
        frame.paste((235, 235, 235), (164, 659, 196, 696))
        frame.paste((30, 27, 40), (1052, 807, 1105, 852))
        self.assertIsNone(dialogs.reroll_button(frame, rows, dialogs.ARMOR_CENTERS[0])[0])
        self.assertIsNone(dialogs.lead_balance(frame, rows))
