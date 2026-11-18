"""Shop card names through the macOS Vision OCR helper (./ocr, built from ocr.swift)."""
import contextlib
import difflib
import fcntl
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import device as d

OCR_BIN = Path(__file__).resolve().with_name("ocr")
OCR_LOCK = Path("/tmp") / f"hsr-vision-{os.getuid()}.lock"
OCR_ACCEL_TIMEOUT_S = 6
OCR_TIMEOUT_S = 30
OCR_CPU_RETRY_S = 120
MIN_PRICE_CONFIDENCE = 0.5
SHOP_CARD_STEP = 245
SHOP_NAME_BOX = (168, 258, 150, 32)  # first card, view coordinates: x, y, w, h (name only, cost excluded)
SHOP_COST_BOX = (330, 258, 40, 32)
WHITE_TEXT_MIN = 185
OCR_TARGET_K = 3200 / 1400  # crop scale that worked with full-resolution screencaps
ROW_PAD_PX = 24
# 0.8 let "Искра" match "Искорка" (0.83); real OCR slips score higher once lookalikes are normalized.
MATCH_CUTOFF = 0.88
PARTIAL_MIN_LEN = 6  # minimum length for a variant alias after a colon


def white_text(crop: Image.Image, ink_min: int = WHITE_TEXT_MIN) -> Image.Image:
    """Card names are white on a coloured bar: keep near-white pixels as black ink on white paper."""
    a = np.asarray(crop.convert("RGB"), dtype=np.int16)
    ink = a.min(axis=2) > ink_min
    return Image.fromarray(np.where(ink, 0, 255).astype(np.uint8))


def helper_lines(path: Path, *flags: str) -> list[str]:
    if not OCR_BIN.exists():
        sys.exit(f"OCR helper missing: swiftc -O {OCR_BIN.with_suffix('.swift')} -o {OCR_BIN}")
    # Independent HSR_WORK folders still share the same Apple Vision engine. Keep one native worker
    # alive at a time, including when a caller exits while its worker still holds the descriptor.
    descriptor = os.open(OCR_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            retry_until = float(lock.read())
        except ValueError:
            retry_until = 0
        now = time.monotonic()
        cpu = os.environ.get("HSR_OCR_CPU") == "1" or now < retry_until <= now + OCR_CPU_RETRY_S
        for use_cpu in ([True] if cpu else [False, True]):
            env = {**os.environ, "HSR_OCR_CPU": "1" if use_cpu else ""}
            timeout = OCR_TIMEOUT_S if use_cpu else OCR_ACCEL_TIMEOUT_S
            try:
                result = subprocess.run([str(OCR_BIN), *flags, str(path)], capture_output=True, text=True,
                                        env=env, timeout=timeout, pass_fds=(descriptor,))
            except subprocess.TimeoutExpired:
                if use_cpu:
                    sys.exit(f"OCR timed out after {timeout}s on {path.name}")
                result = None
            if not use_cpu and (result is None or result.returncode or "HSR_OCR_CPU_FALLBACK" in result.stderr):
                lock.seek(0)
                lock.truncate()
                lock.write(str(time.monotonic() + OCR_CPU_RETRY_S))
                lock.flush()
            if result is not None and result.returncode == 0:
                return result.stdout.splitlines()
    sys.exit(f"OCR failed on {path.name}: {result.stderr.strip()[:200]}")


def boxes(path: Path) -> list[tuple[int, int, int, int, str]]:
    """All text boxes of an image: (x, y, w, h, text) in image pixels."""
    found = []
    for line in helper_lines(path):
        box, _, text = line.partition("\t")
        x, y, w, h = (int(v) for v in box.split())
        found.append((x, y, w, h, text.strip()))
    return found


def scored_boxes(path: Path) -> list[tuple[int, int, int, int, str, float]]:
    """Vision's best candidate and its confidence, in the same coordinate system as boxes()."""
    found = []
    for line in helper_lines(path, "--confidence"):
        fields, _, text = line.partition("\t")
        x, y, w, h, confidence = fields.split()
        found.append((int(x), int(y), int(w), int(h), text.strip(), float(confidence)))
    return found


@contextlib.contextmanager
def ocr_image(image: Image.Image, name: str):
    """Keep the input pathname unique until Vision finishes reading this particular image."""
    with tempfile.NamedTemporaryFile(prefix=name + "-", suffix=".png", dir=d.work_path(name).parent) as file:
        image.save(file, format="PNG")
        file.flush()
        yield Path(file.name)


def run_ocr(path: Path) -> list[tuple[int, str]]:
    return [(y, text) for _, y, _, _, text in boxes(path)]


def view_rows(view: Image.Image, name: str, region: tuple[int, int, int, int] | None, read):
    left, top = 0, 0
    if region is not None:
        x0, y0, x1, y1 = region
        left, top = max(0, x0), max(0, y0)
        right, bottom = min(view.width, x1), min(view.height, y1)
        if left >= right or top >= bottom:
            return []
        view = view.crop((left, top, right, bottom))
    with ocr_image(view, name) as path:
        return [(x + left, y + top, *fields) for x, y, *fields in read(path)]


def view_text(view: Image.Image, name: str = "ocr_view", region: tuple[int, int, int, int] | None = None
              ) -> list[tuple[int, int, int, int, str]]:
    """Read only the specified left/top/right/bottom region. Return boxes in global view coordinates."""
    return view_rows(view, name, region, boxes)


def view_text_scored(view: Image.Image, name: str = "ocr_view", region: tuple[int, int, int, int] | None = None
                     ) -> list[tuple[int, int, int, int, str, float]]:
    """Return (x, y, w, h, text, confidence) for the same optional region as view_text()."""
    return view_rows(view, name, region, scored_boxes)


def read_rows(img: Image.Image, boxes: list[tuple[float, float, float, float]], name: str,
              ink_min: int = WHITE_TEXT_MIN) -> list[str]:
    """OCR several view-space boxes of a full-resolution screenshot in one Vision call."""
    k = img.width / d.VIEW_W
    # Stream frames are half the device size: upscale small crops so Vision sees ~device-size glyphs.
    up = max(1.0, OCR_TARGET_K / k)
    crops = []
    for x, y, w, h in boxes:
        crop = img.crop(tuple(round(v * k) for v in (x, y, x + w, y + h)))
        if up > 1:
            crop = crop.resize((round(crop.width * up), round(crop.height * up)), Image.LANCZOS)
        crops.append(white_text(crop, ink_min))
    row_h = max(c.height for c in crops) + ROW_PAD_PX
    sheet = Image.new("L", (max(c.width for c in crops) + 2 * ROW_PAD_PX, row_h * len(crops)), 255)
    for i, crop in enumerate(crops):
        sheet.paste(crop, (ROW_PAD_PX, i * row_h + ROW_PAD_PX // 2))
    texts = [""] * len(crops)
    with ocr_image(sheet, name) as path:
        rows = run_ocr(path)
    for y, text in rows:
        row = min(y // row_h, len(crops) - 1)
        texts[row] = f"{texts[row]} {text}".strip()
    return texts


LABEL_FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
LABEL_SCALE = 4


def small_numbers(crops: list[Image.Image], name: str = "ocr_digits") -> list[str]:
    """Read lone numbers (streak flame, badges). Vision skips a single isolated digit, so each crop is
    enlarged and put after a drawn label ("K0:") to look like a line of text."""
    try:
        font = ImageFont.truetype(LABEL_FONT, 60)
    except OSError:
        font = ImageFont.load_default()
    tiles = [c.resize((c.width * LABEL_SCALE, c.height * LABEL_SCALE), Image.LANCZOS) for c in crops]
    height = max(t.height for t in tiles) + 40
    sheet = Image.new("RGB", (sum(t.width + 230 for t in tiles) + 40, height), "black")
    draw = ImageDraw.Draw(sheet)
    x, spans = 20, []
    for i, tile in enumerate(tiles):
        draw.text((x, (height - 66) // 2), f"K{i}:", font=font, fill="white")
        spans.append((x, x + 130 + tile.width))
        sheet.paste(tile, (x + 130, 20))
        x += 130 + tile.width + 100
    found = [""] * len(tiles)
    with ocr_image(sheet, name) as path:
        rows = boxes(path)
    for bx, by, bw, bh, text in rows:
        cx = bx + bw / 2
        for i, (a, b) in enumerate(spans):
            digits = "".join(ch for ch in text.split(":")[-1] if ch.isdigit())
            if a <= cx <= b and digits and not found[i]:
                found[i] = digits
    return found


def shop_cards(img: Image.Image) -> list[tuple[str, str]]:
    """(name, cost) for shop cards 1-5; empty name for a bought slot."""
    def shifted(box: tuple[int, int, int, int], i: int) -> tuple[int, int, int, int]:
        return (box[0] + i * SHOP_CARD_STEP, *box[1:])

    names = read_rows(img, [shifted(SHOP_NAME_BOX, i) for i in range(5)], "ocr_names")
    costs = read_rows(img, [shifted(SHOP_COST_BOX, i) for i in range(5)], "ocr_costs")
    return list(zip(names, costs))


LATIN_LOOKALIKES = str.maketrans("aceopxykhmtb", "асеорхукнмтв")  # after lower(): Latin H, M, T, B too
GAMMA_LOOKALIKES = ("І", "ı", "l", "|", "I")
GOLD_BOX = (1275, 770, 85, 45)
GOLD_INK_MINS = (WHITE_TEXT_MIN, 140)  # the counter is light grey: compressed stream frames can dim it
GOLD_DIGITS_BOX = (1315, 770, 45, 45)  # digits only, without the coin
LABELLED_FONT_PX = 110
LABELLED_TEXT_W = 300
LABELLED_CROP_H = 130
DARK_TEXT_MAX = 90
LEVEL_DIGIT_BOX = (97, 760, 52, 46)
FREE_REFRESH_BUTTON = (1235, 410, 130, 95)  # round «Обновить» button of the open shop
REFRESH_DIGITS_BOX = (1304, 464, 30, 29)
XP_PRICE_DIGITS_BOX = (105, 846, 27, 28)


def gold(img: Image.Image) -> int | None:
    for ink_min in GOLD_INK_MINS:
        digits = "".join(ch for ch in read_rows(img, [GOLD_BOX], "ocr_gold", ink_min)[0] if ch.isdigit())
        if digits:
            return int(digits)
    digits = labelled_digits(img, GOLD_DIGITS_BOX, "ocr_gold_digit")
    return int(digits) if digits else None


def refresh_button_text(img: Image.Image) -> str:
    k = img.width / d.VIEW_W
    x, y, w, h = FREE_REFRESH_BUTTON
    crop = img.crop(tuple(round(v * k) for v in (x, y, x + w, y + h)))
    crop = crop.resize((round(crop.width * OCR_TARGET_K / k), round(crop.height * OCR_TARGET_K / k)), Image.LANCZOS)
    with ocr_image(crop, "ocr_free") as path:
        return " ".join(text for *_, text, score in scored_boxes(path) if score >= MIN_PRICE_CONFIDENCE).casefold()


def free_refreshes(img: Image.Image) -> int:
    text = refresh_button_text(img)
    if "есплат" not in text:
        return 0
    digits = "".join(ch for ch in text if ch.isdigit())
    return int(digits) if digits else 1


def refresh_price(img: Image.Image, text: str | None = None) -> int | None:
    """Price displayed by the current refresh button. The number beside «Бесплатное» is a count."""
    if text is None:
        text = refresh_button_text(img)
    if "есплат" in text:
        return 0
    if "обнов" not in text:
        return None
    values = re.findall(r"\d+", text)
    if len(values) == 1 and int(values[0]) > 0:
        return int(values[0])
    digits = labelled_digits(img, REFRESH_DIGITS_BOX, "ocr_refresh_price", dark=True, min_confidence=MIN_PRICE_CONFIDENCE)
    return int(digits) if digits and int(digits) > 0 else None


def xp_price(img: Image.Image) -> int | None:
    """Base price printed below «Покупка опыта». Affix surcharges are accounted for separately."""
    digits = labelled_digits(img, XP_PRICE_DIGITS_BOX, "ocr_xp_price", ink_min=178, min_confidence=MIN_PRICE_CONFIDENCE)
    return int(digits) if digits else None


def dark_text(crop: Image.Image) -> Image.Image:
    """Black digits on a light panel (the level box): keep dark pixels as ink."""
    a = np.asarray(crop.convert("RGB"), dtype=np.int16)
    return Image.fromarray(np.where(a.max(axis=2) < DARK_TEXT_MAX, 0, 255).astype(np.uint8))


def labelled_digits(img: Image.Image, box: tuple[int, int, int, int], name: str, dark: bool = False,
                    ink_min: int = GOLD_INK_MINS[-1], min_confidence: float = 0.0) -> str:
    """Vision skips a lone digit ("9"): print "Gold" before the binarized crop so it reads as one text line."""
    k = img.width / d.VIEW_W
    x, y, w, h = box
    crop = img.crop(tuple(round(v * k) for v in (x, y, x + w, y + h)))
    up = max(OCR_TARGET_K / k, LABELLED_CROP_H / crop.height)  # digits about as tall as the drawn label
    crop = crop.resize((round(crop.width * up), round(crop.height * up)), Image.LANCZOS)
    ink = dark_text(crop) if dark else white_text(crop, ink_min)
    font = ImageFont.truetype(LABEL_FONT, LABELLED_FONT_PX)
    sheet = Image.new("L", (ink.width + LABELLED_TEXT_W + 40, ink.height + 40), 255)
    ImageDraw.Draw(sheet).text((20, (sheet.height - LABELLED_FONT_PX) // 2), "Gold", font=font, fill=0)
    sheet.paste(ink, (LABELLED_TEXT_W, 20))
    with ocr_image(sheet, name) as path:
        if min_confidence:
            texts = [text for *_, text, score in scored_boxes(path) if score >= min_confidence]
        else:
            texts = [text for *_, text in boxes(path)]
    return "".join(ch for text in texts for ch in text.removeprefix("Gold") if ch.isdigit())


def normalize(text: str) -> str:
    text = text.strip()
    # Vision reads a leading "Г" as "І", "ı" or "l" ("І еоргина", "l епард").
    if text[:1] in GAMMA_LOOKALIKES:
        text = "г" + text[1:]
    text = text.lower().replace("ё", "е").translate(LATIN_LOOKALIKES)
    return "".join(ch for ch in text if ch.isalnum())


def matches(card_name: str, wanted: list[str]) -> str | None:
    """Match the full client name or the qualified variant after a colon, with bounded tolerance for OCR."""
    got = normalize(card_name)
    if not got:
        return None
    targets = [(normalize(target), target) for target in wanted if normalize(target)]
    for want, target in targets:
        if got == want:
            return target
    candidates = [got]
    variant = normalize(card_name.partition(":")[2])
    if len(variant) >= PARTIAL_MIN_LEN:
        candidates.append(variant)
    possible = set()
    for candidate in candidates:
        for want, target in targets:
            if want == candidate:
                return target
            if want in candidate or candidate in want:
                continue  # a shorter base, e.g. «Химеко», is a different card
            if (sorted(candidate) == sorted(want)
                    or difflib.SequenceMatcher(None, candidate, want).ratio() >= MATCH_CUTOFF):
                possible.add(target)
    return possible.pop() if len(possible) == 1 else None
