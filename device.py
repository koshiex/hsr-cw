"""Device layer: adb screenshots, input batches, named points and screen templates."""
import contextlib
from contextvars import ContextVar
import fcntl
import gzip
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

VIEW_W = 1400
# Same path inside and outside the Claude Code sandbox; HSR_WORK overrides it.
WORK = Path(os.environ.get("HSR_WORK", "/tmp/claude-501/hsr"))
SCREEN_FILE = WORK / "screen.json"
PROFILES = Path(__file__).resolve().with_name("profiles")
GAME_PACKAGE = "com.HoYoverse.hkrpgoversea"
DEFAULT_DRAG_MS = 500
DEFAULT_HOLD_MS = 800
TEMPLATE_MAX_DIFF = 15.0
ADB_TIMEOUT_S = 60  # single calls; input batches add their waits and gestures on top
BATCH_SECONDS_PER_ACTION = 1.0


_serial: list[str] = []


def serial() -> str | None:
    """Target device: HSR_SERIAL or ANDROID_SERIAL; else the only physical (non-emulator) device."""
    if _serial:
        return _serial[0] or None
    chosen = os.environ.get("HSR_SERIAL") or os.environ.get("ANDROID_SERIAL")
    if not chosen:
        out = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=ADB_TIMEOUT_S).stdout
        devices = [line.split()[0] for line in out.splitlines()[1:] if line.strip().endswith("device")]
        real = [s for s in devices if not s.startswith("emulator-")]
        # Never fall back to an emulator on its own: it is usually another project's device, not the game.
        if not real:
            sys.exit(f"no physical device connected (adb sees: {', '.join(devices) or 'nothing'}); "
                     "reconnect the device (hsr wifi IP:PORT CODE), or set HSR_SERIAL to use an emulator")
        if len(real) > 1:
            sys.exit(f"several devices connected ({', '.join(real)}): set HSR_SERIAL")
        chosen = real[0]
    _serial.append(chosen or "")
    return chosen or None


def adb(*args: str, timeout: float = ADB_TIMEOUT_S) -> bytes:
    """Run adb; a dropped Wi-Fi link hangs adb, so every call has a timeout (long batches pass their own)."""
    target = [] if args and args[0] in ("devices", "pair", "connect") else (["-s", serial()] if serial() else [])
    try:
        result = subprocess.run(["adb", *target, *args], capture_output=True, timeout=timeout)
    except FileNotFoundError:
        sys.exit("adb not found in PATH")
    except subprocess.TimeoutExpired:
        sys.exit(f"adb {' '.join(args)[:60]} timed out after {timeout:.0f} s: device disconnected? check `adb devices`")
    if result.returncode != 0:
        sys.exit(f"adb {' '.join(args)[:60]} failed: {result.stderr.decode().strip()}")
    return result.stdout


def to_float(value: str, name: str, low: float = 0, high: float = 10_000) -> float:
    try:
        number = float(value)
    except ValueError:
        sys.exit(f"{name} must be a number {low:g}-{high:g}, got {value!r}")
    if not low <= number <= high:
        sys.exit(f"{name} must be a number {low:g}-{high:g}, got {value!r}")
    return number


def to_int(value: str, name: str, low: int = 0, high: int = 10_000) -> int:
    """Command-line integer with a range check, so a typo exits with a message instead of a traceback."""
    if not value.lstrip("-").isdigit() or not low <= int(value) <= high:
        sys.exit(f"{name} must be an integer {low}-{high}, got {value!r}")
    return int(value)


_frame: dict[tuple[str, float], Image.Image] = {}
_last_input = [0.0]


def invalidate() -> None:
    """Discard the local frame (also used after passive transitions)."""
    _frame.clear()
    _last_input[0] = time.monotonic()


def input_marker() -> Path:
    key = hashlib.sha256(serial().encode()).hexdigest()[:16]
    return work_path(f"input-{key}.time")


def input_epoch() -> float:
    """Last completed input, including other hsr CLI processes controlling this device."""
    try:
        with input_marker().open("r") as marker:
            fcntl.flock(marker, fcntl.LOCK_SH)
            stamp = float(marker.read())
            return max(_last_input[0], stamp if 0 <= stamp <= time.monotonic() else 0)
    except (FileNotFoundError, ValueError):
        return _last_input[0]


@contextlib.contextmanager
def input_batch():
    """A reader waiting on an input batch must see its completion time, including the final gesture."""
    with input_marker().open("a+") as marker:
        fcntl.flock(marker, fcntl.LOCK_EX)
        def mark():
            invalidate()
            marker.seek(0)
            marker.truncate()
            marker.write(str(_last_input[0]))
            marker.flush()
        mark()
        try:
            yield
        finally:
            mark()


def grab(fresh: bool = False) -> Image.Image:
    """Current screen. A frame taken after the last input is reused (polling loops pass fresh=True).

    With `hsr stream start` running, frames come from the live h264 stream (~0.5 s); otherwise from
    screencap, gzipped on the device (~1.5 s over USB, ~6 s over Wi-Fi). Stream frames are smaller than
    the device: every caller scales by img.width / VIEW_W, and input scaling uses the recorded device size.
    """
    for _ in range(3):
        epoch = input_epoch()
        key = (serial(), epoch)
        if not fresh and key in _frame:
            return _frame[key]
        img = None
        if not os.environ.get("HSR_NO_STREAM"):
            import stream
            minimum = epoch + stream.SETTLE_AFTER_INPUT_S
            if fresh:
                minimum = max(minimum, time.monotonic())
            img = stream.latest(after=minimum)
            if img is not None and not fresh:
                img = stream.settled(img)
        streamed = img is not None
        if img is None:
            img = screencap()
        if input_epoch() == epoch:
            _frame.clear()
            if not streamed or not fresh:
                _frame[key] = img
            return img
    sys.exit("device input changed during three captures: wait for the active command to finish")


def screencap() -> Image.Image:
    """Capture the native screen directly and atomically publish the dimensions for this device."""
    started = time.monotonic()
    raw = adb("exec-out", "screencap | gzip -1")
    try:
        data = gzip.decompress(raw)
        width, height = struct.unpack("<II", data[:8])
    except (OSError, EOFError, struct.error):
        sys.exit(f"no screenshot from the device ({len(raw)} bytes): check `adb devices` and that the screen is on")
    header = len(data) - width * height * 4
    if not width or not height or header not in (12, 16):
        sys.exit(f"bad screenshot from the device ({width}x{height}, {len(data)} bytes): check `adb devices`")
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = SCREEN_FILE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"serial": serial(), "width": width, "height": height}))
    os.replace(tmp, SCREEN_FILE)
    img = Image.frombuffer("RGBA", (width, height), data[header:], "raw", "RGBA", 0, 1).convert("RGB")
    img.info.update(capture_source="screencap", capture_serial=serial(), capture_monotonic=started)
    return img


def to_view(img: Image.Image) -> Image.Image:
    k = img.width / VIEW_W
    return img.resize((VIEW_W, round(img.height / k)), Image.LANCZOS)


def work_path(name: str) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    return WORK / name


def save_view(img: Image.Image, name: str = "s") -> Path:
    path = work_path(f"{name}.png")
    (img if img.width == VIEW_W else to_view(img)).save(path)
    return path


_saved_dimensions = ContextVar("hsr_saved_dimensions", default=None)


def image_profile(filename: str) -> str:
    with Image.open(filename) as image:
        width, height = image.size
    exact = f'{width}x{height}'
    profiles = [p.parent.name for p in PROFILES.glob('*/points.json')]
    if exact in profiles:
        return exact
    matches = []
    for name in profiles:
        w, h = map(int, name.split('x'))
        # An 800px archive may already have been rounded before it was scaled back to view width.
        if abs(height - width * h / w) <= max(1, width / 800):
            matches.append(name)
    if len(matches) == 1:
        return matches[0]
    raise SystemExit('Не удалось определить профиль изображения. Укажите HSR_PROFILE=ШИРИНАxВЫСОТА.')


@contextlib.contextmanager
def saved_profile(filename: str | None):
    """Use the archive's calibration for this operation, without consulting a connected device."""
    if filename is None or os.environ.get("HSR_PROFILE"):
        yield
        return
    dimensions = tuple(map(int, image_profile(filename).split("x")))
    previous = _saved_dimensions.set(dimensions)
    try:
        yield
    finally:
        _saved_dimensions.reset(previous)


def screen_size() -> tuple[int, int]:
    """Device resolution: HSR_PROFILE=WxH (offline work, tests), else the last screenshot, else a new one."""
    if dimensions := _saved_dimensions.get():
        return dimensions
    profile = os.environ.get("HSR_PROFILE")
    if profile:
        width, height = profile.lower().split("x")
        return int(width), int(height)
    try:
        size = json.loads(SCREEN_FILE.read_text())
        if (size["serial"] == serial() and type(size["width"]) is int and type(size["height"]) is int
                and min(size["width"], size["height"]) > 0):
            return size["width"], size["height"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return screencap().size


def profile_dir() -> Path:
    width, height = screen_size()
    return PROFILES / f"{width}x{height}"


def load_points() -> dict:
    path = profile_dir() / "points.json"
    return json.loads(path.read_text()) if path.exists() else {}


def save_point(name: str, x: float, y: float) -> None:
    path = profile_dir() / "points.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    points = {**load_points(), name: [x, y]}
    path.write_text(json.dumps(points, indent=1, ensure_ascii=False) + "\n")


def resolve(token: str, points: dict) -> tuple[float, float]:
    if token in points:
        return tuple(points[token])
    if "," not in token:
        sys.exit(f"unknown point: {token}")
    x, y = token.split(",", 1)
    return to_float(x, f"x of {token}"), to_float(y, f"y of {token}")


def pixel(view: Image.Image, x: float, y: float) -> tuple[int, int, int]:
    return view.getpixel((round(x), round(y)))


def run(script: str) -> None:
    """Run a batch: tap P | drag P P [MS] | hold P [MS] | wait SEC | shot [NAME]."""
    points = load_points()
    k = screen_size()[0] / VIEW_W
    pending: list[str] = []

    def device(p: tuple[float, float]) -> str:
        return f"{round(p[0] * k)} {round(p[1] * k)}"

    def flush() -> None:
        if pending:
            waits = sum(float(cmd.split()[1]) for cmd in pending if cmd.startswith("sleep "))
            gestures = sum(int(cmd.split()[-1]) / 1000 for cmd in pending if cmd.startswith("input swipe"))
            with input_batch():
                adb("shell", "; ".join(pending), timeout=ADB_TIMEOUT_S + waits + gestures + BATCH_SECONDS_PER_ACTION * len(pending))
            pending.clear()

    arity = {"tap": (1, 1), "drag": (2, 3), "hold": (1, 2), "wait": (1, 1), "shot": (0, 1)}
    for raw in script.split(";"):
        parts = raw.split()
        if not parts:
            continue
        op, args = parts[0], parts[1:]
        if op not in arity:
            sys.exit(f"unknown action: {op} (tap P | drag P P [MS] | hold P [MS] | wait SEC | shot [NAME])")
        low, high = arity[op]
        if not low <= len(args) <= high:
            sys.exit(f"wrong arguments for {op}: {raw.strip()!r}")
        if op == "tap":
            pending.append(f"input tap {device(resolve(args[0], points))}")
        elif op == "drag":
            ms = to_int(args[2], "drag MS", 1, 10_000) if len(args) > 2 else DEFAULT_DRAG_MS
            pending.append(f"input swipe {device(resolve(args[0], points))} {device(resolve(args[1], points))} {ms}")
        elif op == "hold":
            ms = to_int(args[1], "hold MS", 1, 10_000) if len(args) > 1 else DEFAULT_HOLD_MS
            p = device(resolve(args[0], points))
            pending.append(f"input swipe {p} {p} {ms}")
        elif op == "wait":
            pending.append(f"sleep {to_float(args[0], 'wait SEC', 0, 600):g}")
        elif op == "shot":
            flush()
            print(save_view(grab(), args[0] if args else "s"))
    flush()


def tap(name: str, wait: float = 0.0) -> None:
    run(f"tap {name}" + (f"; wait {wait}" if wait else ""))


def back(wait: float = 1.0) -> None:
    """Android BACK closes the top in-game layer (unit panel, tooltip). On a bare screen it opens a menu."""
    with input_batch():
        adb("shell", f"input keyevent 4; sleep {wait}")


# Screen templates: a crop of a known screen, matched by mean absolute difference.

def templates_dir() -> Path:
    return profile_dir() / "templates"


def save_template(name: str, view: Image.Image, box: tuple[int, int, int, int]) -> None:
    folder = templates_dir()
    folder.mkdir(parents=True, exist_ok=True)
    x, y, w, h = box
    view.crop((x, y, x + w, y + h)).save(folder / f"{name}.png")
    index_path = folder / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    index[name] = [x, y, w, h]
    index_path.write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n")


_template_cache: dict[str, tuple[float, list[tuple[str, tuple[int, int, int, int], np.ndarray]]]] = {}


def load_templates() -> list[tuple[str, tuple[int, int, int, int], np.ndarray]]:
    """Templates of the current profile, cached until index.json changes (state() runs several times a second)."""
    index_path = templates_dir() / "index.json"
    if not index_path.exists():
        return []
    key, mtime = str(index_path), index_path.stat().st_mtime
    cached = _template_cache.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    loaded = [(name, tuple(box), np.asarray(Image.open(templates_dir() / f"{name}.png").convert("RGB"), dtype=np.int16))
              for name, box in json.loads(index_path.read_text()).items()]
    _template_cache[key] = (mtime, loaded)
    return loaded


def match_templates(view: Image.Image) -> list[tuple[float, str]]:
    scores = []
    for name, (x, y, w, h), ref in load_templates():
        cur = np.asarray(view.crop((x, y, x + w, y + h)), dtype=np.int16)
        scores.append((float(np.abs(ref - cur).mean()), name))
    return sorted(scores)


def wait_until(predicate, timeout: float, interval: float = 1.0) -> Image.Image | None:
    """Poll screenshots until predicate(view) is true; return the matching view or None."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = to_view(grab(fresh=True))
        if predicate(view):
            return view
        time.sleep(interval)
    return None
