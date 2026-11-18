import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import dialogs
import hsr
import parse
import roster_cache
import run_history
from tests.fixtures_env import fixture


class AgentCliTest(unittest.TestCase):
    def test_look_file_neither_contacts_a_device_nor_replaces_the_last_live_frame(self):
        image_path = Path(__file__).with_name("fixtures") / "board47.jpg"
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ), \
                patch("device.WORK", Path(temp)), patch("device.adb", side_effect=AssertionError("offline")), \
                patch("device.serial", side_effect=AssertionError("offline serial")), \
                patch("board.board_report", return_value=[]), patch("readiness.row_advice", return_value=[]):
            os.environ.pop("HSR_PROFILE", None)
            live = Path(temp) / "s.png"
            live.write_bytes(b"last live capture")
            out = StringIO()
            with redirect_stdout(out):
                hsr.main(["hsr", "look", "--png", str(image_path)])
            self.assertIn("board " + str(image_path), out.getvalue())
            self.assertEqual(live.read_bytes(), b"last live capture")
            self.assertNotIn("HSR_PROFILE", os.environ)

    def test_800_by_533_archive_uses_its_profile_without_an_adb_query(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ), \
                patch("device.serial", side_effect=AssertionError("offline serial")), \
                patch("board.full_status", return_value=parse.BoardStatus()), \
                patch("ocr.view_text", return_value=[]):
            os.environ.pop("HSR_PROFILE", None)
            for width, height in ((800, 533), (1400, 933)):
                with self.subTest(size=(width, height)):
                    archived = Path(temp) / "review.jpg"
                    fixture("board47").resize((width, height)).save(archived, quality=95)
                    out = StringIO()
                    with redirect_stdout(out):
                        hsr.cmd_observe("--png", str(archived))
                    self.assertEqual(json.loads(out.getvalue())["state"], "board")
            self.assertNotIn("HSR_PROFILE", os.environ)

    def test_observe_kafka_without_device_or_input(self):
        frame = Path(__file__).with_name("readiness") / "kafka47.jpg"
        out = StringIO()
        status = parse.BoardStatus(node="3-7", hp=11)
        with patch.dict(os.environ), patch("device.adb", side_effect=AssertionError("offline")), \
                patch("board.full_status", return_value=status), patch("ocr.view_text", return_value=[]), \
                redirect_stdout(out):
            os.environ.pop("HSR_PROFILE", None)
            hsr.main(["hsr", "observe", "--png", str(frame)])
            self.assertNotIn("HSR_PROFILE", os.environ)
        data = json.loads(out.getvalue())
        self.assertEqual(data["units"]["f2"], {"name": "Светлячок", "stars": 2})
        self.assertEqual(data["promotions"][0][:3], ["f2", 8, 9])
        self.assertEqual(data["hp"], 11)
        self.assertEqual(data["units"]["o2"]["stars"], 3)

    def test_observe_marks_an_unreadable_rank_as_null(self):
        frame = Path(__file__).with_name("fixtures") / "board7.jpg"
        output = StringIO()
        with patch("device.adb", side_effect=AssertionError("offline")), \
                patch("ocr.view_text", return_value=[]), patch("board.full_status", return_value=parse.BoardStatus()), \
                redirect_stdout(output):
            hsr.cmd_observe("--png", str(frame))
        self.assertIsNone(json.loads(output.getvalue())["units"]["o7"]["stars"])

    def test_observe_clears_blocked_when_a_selection_is_resolved(self):
        normal = Path(__file__).with_name("fixtures") / "board47.jpg"
        with tempfile.TemporaryDirectory() as temp:
            prior = Path(temp) / "previous.json"
            prior.write_text('{"state":"board","blocked":"protagonist"}')
            output = StringIO()
            with patch("ocr.view_text", return_value=[]), patch("board.full_status", return_value=parse.BoardStatus()), \
                    redirect_stdout(output):
                hsr.cmd_observe("--png", str(normal), "--since", str(prior))
        self.assertIsNone(json.loads(output.getvalue())["changed"]["blocked"])

    def test_supply_transient_frame_settles_before_input(self):
        transition, supply = fixture("battle_cutscene"), fixture("supply")
        with patch("dialogs.grab_view", return_value=transition), \
                patch("dialogs.state", side_effect=["unknown", "supply"]), \
                patch("device.wait_until", return_value=supply), patch("device.tap") as tap:
            self.assertIs(dialogs.require("supply"), supply)
            tap.assert_not_called()

    def test_strategy_reroll_stops_on_unreadable_or_exhausted_card(self):
        frame = fixture("choice")
        for rows in ([], [(250, 700, 100, 18, "Сбросы: 0")]):
            with patch("dialogs.require", return_value=frame), patch("ocr.view_text", return_value=rows), \
                    patch("device.run") as gesture, self.assertRaises(SystemExit):
                dialogs.cmd_strategy_reroll("1")
            gesture.assert_not_called()

    def test_strategy_reroll_reads_the_selected_columns_counter(self):
        frame = fixture("choice")
        before = [(245, 710, 90, 18, "Сбросы: 1"), (648, 710, 90, 18, "Сбросы: 1")]
        after = [before[0], (648, 710, 90, 18, "Сбросы: 0")]
        with patch("dialogs.require", return_value=frame), patch("ocr.view_text", side_effect=[[], before, [], after]), \
                patch("dialogs.card_texts", return_value=[["A"], ["B"], ["C"]]), \
                patch("device.run") as gesture, redirect_stdout(StringIO()):
            dialogs.cmd_strategy_reroll("2")
        gesture.assert_called_once_with("tap 632,714; wait 1")

    def test_live_boss_frame_blocks_fight_even_with_override(self):
        frame = fixture("lead_pending47")
        with patch.dict(os.environ, {"HSR_PROFILE": "3200x2136", "HSR_FORCE": "1"}), \
                patch("flow.grab_view", return_value=frame), patch("flow.ensure_shop"), \
                patch("board.find_orbs", return_value=[]), patch("track.confirm_hints", return_value=0), \
                patch("ocr.view_text", return_value=[]), patch("device.tap") as tap, \
                self.assertRaisesRegex(SystemExit, "lead-open"):
            hsr.flow.cmd_fight()
        tap.assert_not_called()

    def test_lead_open_accepts_selection_and_rejects_a_normal_launch_button(self):
        board = fixture("lead_pending47")
        panel = fixture("protagonist47")
        with patch.dict(os.environ, {"HSR_PROFILE": "3200x2136"}), \
                patch("flow.grab_view", return_value=board), patch("device.wait_until", return_value=panel), \
                patch("flow.look") as look, patch("device.tap") as tap:
            hsr.flow.cmd_lead_open()
            tap.assert_called_once()
            look.assert_called_once_with(panel)
        with patch("flow.grab_view", return_value=fixture("board47")), patch("device.tap") as tap, \
                self.assertRaisesRegex(SystemExit, "not confirmed"):
            hsr.flow.cmd_lead_open()
        tap.assert_not_called()

    def test_two_fresh_reads_cannot_reuse_a_stalled_stream_packet(self):
        from PIL import Image
        import device
        old = Image.new("RGB", (1, 1), "red")
        current = Image.new("RGB", (1, 1), "blue")
        with patch.dict(os.environ), patch("device.input_epoch", return_value=1), \
                patch("device.serial", return_value="test"), patch("device._frame", {}), \
                patch("device.time.monotonic", side_effect=[10, 11]), \
                patch("stream.latest", side_effect=lambda after: old if after <= 2 else None) as latest, \
                patch("device.screencap", return_value=current) as capture:
            os.environ.pop("HSR_NO_STREAM", None)
            self.assertIs(device.grab(fresh=True), current)
            self.assertIs(device.grab(fresh=True), current)
            self.assertEqual([call.kwargs["after"] for call in latest.call_args_list], [10, 11])
            self.assertEqual(capture.call_count, 2)

    def test_portraits_change_after_a_bench_swap(self):
        with tempfile.TemporaryDirectory() as folder, patch("device.WORK", Path(folder)), \
                patch.dict(os.environ, {"HSR_PROFILE": "3200x2136"}):
            view = fixture("board47")
            key = roster_cache.portrait_key(view, "f1")
            roster_cache.remember(key, parse.UnitInfo(name="Тест", position="На поле"))
            self.assertEqual(roster_cache.cached(key), "Тест")
            self.assertIsNone(roster_cache.cached(roster_cache.portrait_key(view, "f2")))

    def test_repeated_requests_preserved_and_reattached_result_deduplicated(self):
        with tempfile.TemporaryDirectory() as folder, patch("run_history.path", return_value=Path(folder) / "history"):
            for _ in range(2):
                run_history.record("request", ["lead-reroll", "1"])
            for _ in range(2):
                run_history.record("result", "WON node 1-1")
            rows = [json.loads(line) for line in run_history.path().read_text().splitlines()]
            self.assertEqual([r[0] for r in rows], ["request", "request", "result"])
