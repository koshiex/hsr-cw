"""Capture generations, device-local input, fight transitions and OCR on local frames."""
import contextlib
import concurrent.futures
import gzip
import io
import json
import os
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import board
import device as d
import flow
import ocr
import screen
import stream
from tests.fixtures_env import fixture
from tests.test_ocr_fixtures import HAS_OCR


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for name, path in (("PID_FILE", "stream.pid"), ("FRAME_FILE", "live.frame")):
            self.stack.enter_context(patch.object(stream, name, folder / path))
        self.stack.enter_context(patch("device.serial", return_value="one"))
        self.stack.enter_context(patch.object(stream, "WAIT_FRESH_S", 0))
        self.stack.enter_context(patch("device.adb", side_effect=AssertionError("offline")))
        self.owner("one", "new")

    def owner(self, serial, epoch):
        stream.PID_FILE.write_text(json.dumps({"pid": os.getpid(), "serial": serial, "epoch": epoch}))

    def test_frame_bytes_and_header_have_one_generation(self):
        for color, serial, epoch in (("red", "one", "new"), ("blue", "one", "old"), ("green", "two", "new")):
            frame = Image.new("RGB", (4, 3), color)
            stream.write_frame(frame.tobytes(), serial, epoch, frame.size)
            read = stream.latest(0)
            if serial == "one" and epoch == "new":
                self.assertEqual(read.tobytes(), frame.tobytes())
                self.assertEqual((read.info["capture_source"], read.info["capture_serial"], read.info["capture_epoch"]),
                                 ("stream", "one", "new"))
            else:
                self.assertIsNone(read)

    def test_published_file_is_a_snapshot_even_when_writer_replaces_it(self):
        a = Image.new("RGB", (4, 3), "red")
        b = Image.new("RGB", (4, 3), "blue")
        stream.write_frame(a.tobytes(), "one", "new", a.size)
        with stream.FRAME_FILE.open("rb") as first:
            stream.write_frame(b.tobytes(), "one", "new", b.size)
            header = json.loads(first.readline())
            self.assertEqual((header["serial"], header["epoch"], first.read()), ("one", "new", a.tobytes()))
        self.assertEqual(stream.latest(0).tobytes(), b.tobytes())

    def test_corrupt_missing_future_or_preinput_data_falls_back(self):
        self.assertIsNone(stream.latest(0))
        stream.FRAME_FILE.write_bytes(b"{bad packet")
        self.assertIsNone(stream.latest(0))
        img = Image.new("RGB", (4, 3))
        stream.write_frame(img.tobytes(), "one", "new", img.size)
        self.assertIsNone(stream.latest(time.monotonic() + 5))
        data = stream.FRAME_FILE.read_bytes()
        stream.FRAME_FILE.write_bytes(data[:-1])
        self.assertIsNone(stream.latest(0))
        stream.PID_FILE.write_text("not a pid")
        self.assertIsNone(stream.running())

    def test_stability_follows_small_panel_changes_and_needs_fresh_comparisons(self):
        old = Image.new("RGB", (1400, 934))
        new = old.copy()
        ImageDraw.Draw(new).rectangle((100, 100, 165, 130), fill="white")
        self.assertLess(abs(stream.thumb(new) - stream.thumb(old)).mean(), stream.STABLE_DIFF)
        frames = iter([new, old, old, old])
        with patch("stream.latest", side_effect=lambda after: next(frames)), patch("stream.time.sleep"):
            self.assertEqual(stream.settled(old).tobytes(), old.tobytes())
        with patch("stream.latest", return_value=None), patch("stream.time.sleep"):
            self.assertIsNone(stream.settled(old))


class DeviceEpochTest(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.object(d, "WORK", folder))
        self.stack.enter_context(patch.object(d, "SCREEN_FILE", folder / "screen.json"))
        self.stack.enter_context(patch.object(d, "_frame", {}))
        self.stack.enter_context(patch.object(d, "_last_input", [0.0]))
        self.stack.enter_context(patch("device.serial", side_effect=lambda: self.target))
        self.stack.enter_context(patch.dict(os.environ, {"HSR_NO_STREAM": "1", "HSR_PROFILE": ""}))
        self.target = "a"
        self.sizes = {"a": (20, 10), "b": (8, 6)}
        def capture(*args, **kwargs):
            if args[0] == "shell":
                return b""
            width, height = self.sizes[self.target]
            return gzip.compress(struct.pack("<III", width, height, 1) + bytes(width * height * 4))
        self.stack.enter_context(patch("device.adb", side_effect=capture))

    def test_dimensions_and_caches_belong_to_selected_serial(self):
        self.assertEqual(d.grab().size, (20, 10))
        self.assertEqual(d.to_view(d.grab()).info["capture_serial"], "a")
        self.target = "b"
        self.assertEqual(d.screen_size(), (8, 6))
        self.assertEqual(d.grab().size, (8, 6))
        d.SCREEN_FILE.write_text("{bad size")
        self.assertEqual(d.screen_size(), (8, 6))

    def test_an_input_epoch_survives_the_end_of_the_cli_and_is_scoped_to_the_target(self):
        with patch.dict(os.environ, {"HSR_PROFILE": "20x10"}):
            d.run("tap 1,1")
            with patch.object(d, "_last_input", [0.0]):
                self.assertGreater(d.input_epoch(), 0)
                self.target = "b"
                self.assertEqual(d.input_epoch(), 0)
                d.back(wait=0)
                self.assertGreater(d.input_epoch(), 0)


class FightTransitionTest(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.clock = 10.0
        self.stack.enter_context(patch("flow.time.monotonic", side_effect=lambda: self.clock))
        self.stack.enter_context(patch("flow.time.sleep", side_effect=self.delay))
        self.stack.enter_context(patch("flow.d.tap", side_effect=self.tap))
        self.stack.enter_context(patch("flow.d.adb", side_effect=AssertionError("offline")))
        self.stack.enter_context(patch("flow.d.save_view", return_value="saved.png"))
        self.stack.enter_context(patch("flow.ocr.view_text", return_value=[]))
        self.stack.enter_context(patch("flow.look"))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.taps = []

    def delay(self, seconds):
        self.clock += seconds

    def tap(self, target, wait):
        self.taps.append(target)
        self.delay(wait)

    def run_fight(self, states):
        with patch("flow.begin_fight"), patch("flow.grab_view", side_effect=states), \
                patch("flow.state", side_effect=lambda frame: frame), patch("flow.is_auto_on", return_value=True):
            flow.cmd_fight()

    def test_unknown_cannot_prove_a_battle_started(self):
        with self.assertRaises(SystemExit):
            self.run_fight(lambda fresh: "unknown")
        self.assertLess(self.clock, 100)
        self.assertFalse(self.taps)

    def test_after_confirmed_battle_an_unknown_has_a_separate_watchdog(self):
        states = iter(["battle"])
        with self.assertRaises(SystemExit):
            self.run_fight(lambda fresh: next(states, "unknown"))
        self.assertLess(self.clock, 140)
        self.assertFalse(self.taps)

    def test_a_short_cutscene_does_not_retry_the_next_board_or_consume_a_dialog(self):
        for last in ("board", "rail_shop", "choice", "shop"):
            with self.subTest(last=last):
                self.taps.clear()
                states = iter(["battle", "unknown", last])
                self.run_fight(lambda fresh: next(states))
                self.assertFalse(self.taps)

    def test_look_live_waits_and_offline_look_uses_only_the_supplied_frame(self):
        with patch("flow.look") as look, patch("flow.view_from", return_value=([], object())):
            flow.cmd_look()
            look.assert_called_once_with()
            look.reset_mock()
            flow.cmd_look("--png", str(Path(__file__).with_name("fixtures") / "board47.jpg"))
            self.assertEqual(len(look.call_args.args), 1)


class BannerAndOcrTest(unittest.TestCase):
    def test_old_affix_journal_and_new_writes_hide_account_and_notification_text(self):
        with tempfile.TemporaryDirectory() as tmp, patch("device.WORK", Path(tmp)), \
                patch("device.serial", return_value="target"):
            path = board.affix_path()
            path.write_text(json.dumps("Growing Pains UID: 123 456 789") + "\n")
            self.assertEqual(board.saved_affixes(), ["Growing Pains"])
            board.record_affixes("Помехи U I D: 123")
            board.record_affixes("постороннее личное сообщение Ответить")
            self.assertEqual(board.saved_affixes(), ["Growing Pains", "Помехи"])
            newest = path.read_text().splitlines()[-1]
            self.assertNotIn("123", newest)
    def test_accelerator_timeout_is_reaped_then_followup_uses_cpu(self):
        attempts = []
        def answer(command, **options):
            cpu = options.get("env", {}).get("HSR_OCR_CPU")
            attempts.append(cpu)
            if not cpu:
                raise subprocess.TimeoutExpired(command, 5)
            return subprocess.CompletedProcess(command, 0, "0 0 5 8\tok\n", "")
        with tempfile.TemporaryDirectory() as tmp, patch("ocr.OCR_LOCK", Path(tmp) / "lock", create=True), \
                patch.dict(os.environ, {"HSR_OCR_CPU": ""}), patch("ocr.subprocess.run", side_effect=answer):
            rows = [ocr.boxes(Path(tmp) / "shot.png") for _ in range(2)]
        self.assertEqual(rows, [[(0, 0, 5, 8, "ok")]] * 2)
        self.assertEqual([bool(value) for value in attempts], [False, True, True])

    def test_simultaneous_ocr_requests_do_not_run_two_vision_workers(self):
        active = 0
        peak = 0
        def answer(command, **options):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            time.sleep(0.04)
            active -= 1
            return subprocess.CompletedProcess(command, 0, "", "")
        with tempfile.TemporaryDirectory() as tmp, patch("ocr.OCR_LOCK", Path(tmp) / "lock", create=True), \
                patch("ocr.subprocess.run", side_effect=answer), concurrent.futures.ThreadPoolExecutor(2) as pool:
            list(pool.map(ocr.boxes, [Path(tmp) / "a", Path(tmp) / "b"]))
        self.assertEqual(peak, 1)

    def test_resumed_difficulty_keeps_the_old_affixes_until_a_new_run_is_confirmed(self):
        with tempfile.TemporaryDirectory() as tmp, patch("device.WORK", Path(tmp)), \
                patch("device.serial", return_value="target"):
            board.record_affixes("existing run")
            flow.confirm_run_start("difficulty")
            flow.confirm_run_start("unknown")
            self.assertEqual(board.saved_affixes(), ["existing run"])
            flow.confirm_run_start("resume")
            flow.confirm_run_start("board")
            self.assertEqual(board.saved_affixes(), ["existing run"])
            flow.confirm_run_start("difficulty")
            flow.confirm_run_start("preview")
            self.assertEqual(board.saved_affixes(), [])
            board.record_affixes("new run")
            flow.confirm_run_start("preview")
            self.assertEqual(board.saved_affixes(), ["new run"])

    def test_preview_saves_text_of_its_observed_frame_in_reading_order(self):
        seen = Image.new("RGB", (1400, 934))
        rows = [(712, 410, 50, 16, "роста"), (712, 385, 70, 16, "Трудности"),
                (4, 905, 70, 16, "UID: 123"), (710, 425, 100, 16, "U I D : 123"),
                (710, 450, 110, 16, "123 456 789"), (500, 55, 210, 20, "сообщение контакта")]
        with tempfile.TemporaryDirectory() as tmp, patch("device.WORK", Path(tmp)), \
                patch("device.serial", return_value="target"), patch("screen.grab_view", side_effect=AssertionError("recaptured")), \
                patch("screen.ocr.view_text", return_value=rows), patch("board.record_affixes") as record, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            screen.print_banner("invasion", seen)
        record.assert_called_once_with("Трудности роста")
        self.assertEqual(output.getvalue().strip(), "invasion: Трудности роста")

    def test_unknown_describes_only_identified_game_labels(self):
        view = Image.new("RGB", (1400, 934))
        rows = [(640, 325, 90, 20, "сообщение контакта"), (650, 550, 90, 20, "Подтвердить"),
                (100, 720, 100, 20, "UID: 123"), (750, 850, 90, 20, "прочитано")]
        with patch("ocr.view_text", return_value=rows):
            self.assertEqual(flow.describe("unknown", view), ["Подтвердить"])

    def test_notification_controls_hide_unrelated_text_even_over_a_known_banner(self):
        view = Image.new("RGB", (1400, 934))
        rows = [(680, 360, 100, 18, "сообщение контакта"), (680, 397, 90, 18, "Ответить")]
        with patch("ocr.view_text", return_value=rows):
            for state in ("stagemap", "preview", "invasion"):
                with self.subTest(state=state):
                    self.assertEqual(flow.describe(state, view), [])

    def test_scored_crop_clips_before_ocr_and_offsets_to_full_view(self):
        im = Image.new("RGB", (140, 80))
        def read(path):
            with Image.open(path) as crop:
                self.assertEqual(crop.size, (40, 30))
            return [(2, 3, 7, 8, "Текст", 0.875)]
        with tempfile.TemporaryDirectory() as tmp, patch("device.WORK", Path(tmp)), \
                patch("ocr.scored_boxes", side_effect=read, create=True):
            self.assertEqual(ocr.view_text_scored(im, region=(100, 50, 300, 300)),
                             [(102, 53, 7, 8, "Текст", 0.875)])
            self.assertEqual(ocr.view_text_scored(im, region=(160, 100, 200, 300)), [])

    def test_low_confidence_number_cannot_authorize_xp_spending(self):
        view = fixture("board47")
        with tempfile.TemporaryDirectory() as tmp, patch("device.WORK", Path(tmp)), \
                patch("ocr.boxes", return_value=[(1, 1, 2, 2, "Gold 4")]), \
                patch("ocr.scored_boxes", return_value=[(1, 1, 2, 2, "Gold 4", 0.12)]):
            self.assertIsNone(ocr.xp_price(view))

    @unittest.skipUnless(HAS_OCR, "requires native Vision")
    def test_native_helper_keeps_legacy_rows_and_exposes_vision_confidence(self):
        view = fixture("notfull")
        legacy = ocr.view_text(view, "legacy")
        scored = ocr.view_text_scored(view, "scored")
        self.assertEqual(legacy, [row[:5] for row in scored])
        self.assertTrue(scored)
        self.assertTrue(all(0 <= row[5] <= 1 for row in scored))
