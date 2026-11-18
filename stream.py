"""Live RGB frames from screenrecord/ffmpeg. A single atomic packet contains its origin and pixels."""
import contextlib
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image

import device as d

STREAM_W = 1600
BIT_RATE = 8_000_000
TIME_LIMIT_S = 180
WRITE_EVERY_S = 0.2
SETTLE_AFTER_INPUT_S = 0.35
WAIT_FRESH_S = 1.5
STALE_S = 20
STABLE_GAP_S = 0.3
STABLE_DIFF = 1.5
STABLE_TILE_DIFF = 18  # mean absolute difference inside an 8x8 tile of the thumbnail
STABLE_MAX_S = 3.0
PID_FILE = d.WORK / "stream.pid"
FRAME_FILE = d.WORK / "live.frame"
LOG_FILE = d.WORK / "stream.log"


def session() -> dict | None:
    """A running daemon's PID, target and generation. Old PID-only daemons can still be stopped."""
    try:
        owner = json.loads(PID_FILE.read_text())
        if type(owner) is int:
            owner = {"pid": owner, "epoch": "", "serial": None}
        if (not isinstance(owner, dict) or type(owner.get("pid")) is not int or owner["pid"] <= 1
                or not isinstance(owner.get("epoch"), str)):
            return None
        os.kill(owner["pid"], 0)
        return owner
    except (OSError, ValueError, OverflowError):
        return None


def running() -> int | None:
    owner = session()
    return owner["pid"] if owner else None


def is_daemon(owner: dict) -> bool:
    """Verify the process group before signalling it: an old PID can belong to an unrelated program."""
    pid = owner["pid"]
    command = f"{Path(__file__).with_name('hsr.py')} stream daemon"
    if owner["epoch"]:
        command += f" {owner['epoch']}"
    try:
        line = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True)
        return os.getpgid(pid) == pid and line.stdout.strip().endswith(command)
    except OSError:
        return False


@contextlib.contextmanager
def manager_lock():
    with d.work_path("stream.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_frame(frame: bytes, serial: str, epoch: str, size: tuple[int, int]) -> None:
    w, h = size
    if len(frame) != w * h * 3:
        raise ValueError("incomplete RGB frame")
    header = {"w": w, "h": h, "t": time.monotonic(), "serial": serial, "epoch": epoch}
    tmp = FRAME_FILE.with_suffix(f".{os.getpid()}.tmp")
    with tmp.open("wb") as out:
        out.write(json.dumps(header).encode() + b"\n")
        out.write(frame)
    os.replace(tmp, FRAME_FILE)


def packet(owner: dict, after: float, pixels: bool = True):
    """Inspect metadata and optional pixels through the same open file descriptor."""
    try:
        with FRAME_FILE.open("rb") as src:
            line = src.readline(4096)
            if not line.endswith(b"\n"):
                return None
            meta = json.loads(line)
            w, h, stamp = meta["w"], meta["h"], meta["t"]
            if (meta["epoch"] != owner["epoch"] or meta["serial"] != owner["serial"] or
                    type(w) is not int or type(h) is not int or min(w, h) <= 0 or
                    not after <= stamp <= time.monotonic() or time.monotonic() - stamp > STALE_S or
                    os.fstat(src.fileno()).st_size != len(line) + w * h * 3):
                return None
            if not pixels:
                return meta
            image = Image.frombytes("RGB", (w, h), src.read())
            image.info.update(capture_source="stream", capture_serial=meta["serial"],
                              capture_epoch=meta["epoch"], capture_monotonic=stamp)
            return image
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return None


def daemon(epoch: str) -> None:
    serial = d.serial()
    width, height = d.screen_size()
    scale = min(1.0, STREAM_W / max(width, height))
    w, h = (max(2, round(v * scale / 2) * 2) for v in (width, height))
    frame_size = w * h * 3
    while True:
        record = subprocess.Popen(
            ["adb", "-s", serial, "exec-out", "screenrecord", "--output-format=h264", f"--size={w}x{h}",
             f"--bit-rate={BIT_RATE}", f"--time-limit={TIME_LIMIT_S}", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        decode = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-flags", "low_delay", "-f", "h264", "-i", "-",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdin=record.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        record.stdout.close()
        last_write = 0.0
        try:
            while len(frame := decode.stdout.read(frame_size)) == frame_size:
                if time.monotonic() - last_write >= WRITE_EVERY_S:
                    write_frame(frame, serial, epoch, (w, h))
                    last_write = time.monotonic()
        finally:
            decode.stdout.close()
            for proc in (decode, record):
                proc.kill()
                proc.wait()
        time.sleep(0.5)


def start() -> None:
    with manager_lock():
        owner = session()
        target = d.serial()
        if owner and is_daemon(owner):
            if owner.get("serial") != target or not owner["epoch"]:
                sys.exit("another or older stream is running: hsr stream stop, then hsr stream start")
            print(f"stream already running (pid {owner['pid']})")
            return
        d.screencap()  # record this device's native resolution even when old stream data exists
        epoch = uuid.uuid4().hex
        with LOG_FILE.open("ab") as log:
            proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("hsr.py")), "stream", "daemon", epoch],
                                    stdout=log, stderr=log, start_new_session=True,
                                    env={**os.environ, "HSR_SERIAL": target})
        owner = {"pid": proc.pid, "epoch": epoch, "serial": target}
        tmp = PID_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(owner))
        os.replace(tmp, PID_FILE)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and proc.poll() is None:
        meta = packet(owner, 0, pixels=False)
        if meta:
            print(f"stream running (pid {proc.pid}), {meta['w']}x{meta['h']}")
            return
        time.sleep(0.5)
    if proc.poll() is not None:
        sys.exit(f"stream exited without a frame: see {LOG_FILE}")
    print(f"stream started (pid {proc.pid}) but no frame yet: see {LOG_FILE}")


def stop() -> None:
    with manager_lock():
        owner = session()
        if not owner or not is_daemon(owner):
            print("stream not running")
            return
        os.killpg(owner["pid"], signal.SIGTERM)
        PID_FILE.unlink(missing_ok=True)
        print("stream stopped")


def latest(after: float) -> Image.Image | None:
    """A recent frame from the selected device/daemon following the monotonic input timestamp."""
    owner = session()
    if not owner or not owner["epoch"] or owner.get("serial") != d.serial():
        return None
    deadline = time.monotonic() + WAIT_FRESH_S
    while True:
        frame = packet(owner, after)
        if frame is not None:
            return frame if session() == owner else None
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.05)


def thumb(img: Image.Image) -> np.ndarray:
    return np.asarray(img.resize((256, 160), Image.BILINEAR), dtype=np.int16)


def settled(img: Image.Image) -> Image.Image | None:
    """Two consecutive quiet intervals, including local UI panels. A stalled stream gets a screencap."""
    deadline = time.monotonic() + STABLE_MAX_S
    previous = thumb(img)
    quiet = 0
    while time.monotonic() < deadline:
        observed = time.monotonic()
        time.sleep(STABLE_GAP_S)
        current_img = latest(after=observed)
        if current_img is None or current_img.info.get("capture_epoch") != img.info.get("capture_epoch"):
            return None
        current = thumb(current_img)
        diff = np.abs(current - previous).mean(axis=2)
        tiles = diff.reshape(20, 8, 32, 8).mean(axis=(1, 3))
        quiet = quiet + 1 if diff.mean() < STABLE_DIFF and tiles.max() < STABLE_TILE_DIFF else 0
        if quiet >= 2:
            return current_img
        previous = current
    return None


def cmd_stream(action: str = "status", epoch: str | None = None) -> None:
    """hsr stream start|stop|status: live h264 frames instead of screencap."""
    if action == "daemon" and epoch and len(epoch) == 32 and all(ch in "0123456789abcdef" for ch in epoch):
        daemon(epoch)
    elif action == "start" and epoch is None:
        start()
    elif action == "stop" and epoch is None:
        stop()
    elif action == "status" and epoch is None:
        owner = session()
        if not owner or not is_daemon(owner):
            print("stream stopped")
            return
        meta = packet(owner, 0, pixels=False)
        age = f", newest frame {time.monotonic() - meta['t']:.1f} s old" if meta else ", no current frame"
        print(f"stream running pid {owner['pid']}, target {owner.get('serial') or '?'}{age}")
    else:
        sys.exit("usage: hsr stream start|stop|status")


COMMANDS = {"stream": cmd_stream}
