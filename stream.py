"""Live frames from `screenrecord` (h264, decoded by ffmpeg) instead of `screencap`.

Over Wi-Fi a full screencap costs ~6 s; the h264 stream delivers a frame in well under a second.
A background daemon keeps the newest frame in WORK/live.rgb (+ live.json); device.grab() reads it.
screenrecord only emits frames when the picture changes, so the newest frame is the current screen.
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

import device as d

STREAM_W, STREAM_H = 1600, 1068  # 1/2 of 3200x2136; text stays readable for OCR at view size
BIT_RATE = 8_000_000
TIME_LIMIT_S = 180  # screenrecord's maximum; the daemon restarts it
WRITE_EVERY_S = 0.2
SETTLE_AFTER_INPUT_S = 0.35  # encoder + decoder latency: frames older than input + this are stale
WAIT_FRESH_S = 1.5  # a static screen produces no new frames: then the newest frame is still current
STALE_S = 20  # older frames are never used: device gone or screenrecord dead (falls back to screencap)
STABLE_GAP_S = 0.3
STABLE_DIFF = 1.5  # mean abs difference of 160x107 thumbnails; idle board sparkles stay below ~1
STABLE_MAX_S = 3.0
PID_FILE = d.WORK / "stream.pid"
META_FILE = d.WORK / "live.json"
FRAME_FILE = d.WORK / "live.rgb"
LOG_FILE = d.WORK / "stream.log"


def running() -> int | None:
    if not PID_FILE.exists():
        return None
    pid = int(PID_FILE.read_text() or 0)
    try:
        os.kill(pid, 0)
    except (OSError, ProcessLookupError):
        return None
    return pid


def write_frame(frame: bytes) -> None:
    tmp = FRAME_FILE.with_suffix(".tmp")
    tmp.write_bytes(frame)
    os.replace(tmp, FRAME_FILE)
    meta_tmp = META_FILE.with_suffix(".tmp")
    meta_tmp.write_text(json.dumps({"w": STREAM_W, "h": STREAM_H, "t": time.time()}))
    os.replace(meta_tmp, META_FILE)


def daemon() -> None:
    """Restart screenrecord every TIME_LIMIT_S; decode with ffmpeg; keep the newest frame on disk."""
    serial = d.serial()
    target = ["-s", serial] if serial else []
    frame_size = STREAM_W * STREAM_H * 3
    while True:
        record = subprocess.Popen(
            ["adb", *target, "exec-out", "screenrecord", "--output-format=h264", f"--size={STREAM_W}x{STREAM_H}",
             f"--bit-rate={BIT_RATE}", f"--time-limit={TIME_LIMIT_S}", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        decode = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-flags", "low_delay",  # "-fflags nobuffer" yields no frames
             "-f", "h264", "-i", "-", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdin=record.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        record.stdout.close()
        last_write = 0.0
        while True:
            frame = decode.stdout.read(frame_size)
            if len(frame) < frame_size:
                break
            if time.time() - last_write >= WRITE_EVERY_S:
                write_frame(frame)
                last_write = time.time()
        for proc in (decode, record):
            proc.kill()
        time.sleep(0.5)


def start() -> None:
    if running():
        print(f"stream already running (pid {running()})")
        return
    d.grab(fresh=True)  # one real screenshot: records the device resolution for input scaling
    d.WORK.mkdir(parents=True, exist_ok=True)
    log = open(LOG_FILE, "ab")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("hsr.py")), "stream", "daemon"],
                            stdout=log, stderr=log, start_new_session=True)
    PID_FILE.write_text(str(proc.pid))
    deadline = time.time() + 15
    while time.time() < deadline:
        if META_FILE.exists() and json.loads(META_FILE.read_text())["t"] > time.time() - 5:
            print(f"stream running (pid {proc.pid}), {STREAM_W}x{STREAM_H}")
            return
        time.sleep(0.5)
    print(f"stream started (pid {proc.pid}) but no frame yet: see {LOG_FILE}")


def stop() -> None:
    pid = running()
    if not pid:
        print("stream not running")
        return
    os.killpg(os.getpgid(pid), signal.SIGTERM)
    PID_FILE.unlink(missing_ok=True)
    print("stream stopped")


def latest(after: float) -> Image.Image | None:
    """Newest frame, waiting briefly for one newer than AFTER; None when the daemon is not running."""
    if not running() or not META_FILE.exists():
        return None
    deadline = time.time() + WAIT_FRESH_S
    while True:
        meta = json.loads(META_FILE.read_text())
        if meta["t"] >= after or time.time() > deadline:
            break
        time.sleep(0.05)
    if time.time() - meta["t"] > STALE_S:
        return None  # the game always animates: no frames for this long means the recording died
    data = FRAME_FILE.read_bytes()
    if len(data) != meta["w"] * meta["h"] * 3:
        return None
    return Image.fromarray(np.frombuffer(data, dtype=np.uint8).reshape(meta["h"], meta["w"], 3))


def thumb(img: Image.Image) -> np.ndarray:
    return np.asarray(img.resize((160, 107), Image.BILINEAR), dtype=np.int16)


def settled(img: Image.Image) -> Image.Image:
    """Poll until two frames STABLE_GAP_S apart look the same (or STABLE_MAX_S passes)."""
    deadline = time.time() + STABLE_MAX_S
    previous = thumb(img)
    while time.time() < deadline:
        time.sleep(STABLE_GAP_S)
        current_img = latest(after=0)
        if current_img is None:
            return img
        current = thumb(current_img)
        if float(np.abs(current - previous).mean()) < STABLE_DIFF:
            return current_img
        img, previous = current_img, current
    return img


def cmd_stream(action: str = "status") -> None:
    """hsr stream start|stop|status: live h264 frames instead of screencap (much faster over Wi-Fi)."""
    if action == "daemon":
        daemon()
    elif action == "start":
        start()
    elif action == "stop":
        stop()
    elif action == "status":
        pid = running()
        age = time.time() - json.loads(META_FILE.read_text())["t"] if META_FILE.exists() else None
        print(f"stream {'running pid ' + str(pid) if pid else 'stopped'}"
              + (f", newest frame {age:.1f} s old" if pid and age is not None else ""))
    else:
        sys.exit("usage: hsr stream start|stop|status")


COMMANDS = {"stream": cmd_stream}
