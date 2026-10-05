"""Shop card names through the macOS Vision OCR helper (./ocr, built from ocr.swift)."""
import difflib
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import device as d

OCR_BIN = Path(__file__).resolve().with_name("ocr")
SHOP_CARD_STEP = 245
SHOP_NAME_BOX = (168, 258, 150, 32)  # first card, view coordinates: x, y, w, h (name only, cost excluded)
SHOP_COST_BOX = (330, 258, 40, 32)
WHITE_TEXT_MIN = 185
OCR_TARGET_K = 3200 / 1400  # crop scale that worked with full-resolution screencaps
ROW_PAD_PX = 24
# 0.8 let "Искра" match "Искорка" (0.83); real OCR slips score higher once lookalikes are normalized.
MATCH_CUTOFF = 0.88
PARTIAL_MIN_LEN = 6  # short names ("Искра") must not match inside longer ones ("Искорка")


def white_text(crop: Image.Image, ink_min: int = WHITE_TEXT_MIN) -> Image.Image:
    """Card names are white on a coloured bar: keep near-white pixels as black ink on white paper."""
    a = np.asarray(crop.convert("RGB"), dtype=np.int16)
    ink = a.min(axis=2) > ink_min
    return Image.fromarray(np.where(ink, 0, 255).astype(np.uint8))


def boxes(path: Path) -> list[tuple[int, int, int, int, str]]:
    """All text boxes of an image: (x, y, w, h, text) in image pixels."""
    if not OCR_BIN.exists():
        sys.exit(f"OCR helper missing: swiftc -O {OCR_BIN.with_suffix('.swift')} -o {OCR_BIN}")
    result = subprocess.run([str(OCR_BIN), str(path)], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"OCR failed on {path}: {result.stderr.strip()[:200]} "
                 "(inside the Claude Code sandbox Vision cannot load its model: run without the sandbox)")
    out = result.stdout
    found = []
    for line in out.splitlines():
        box, _, text = line.partition("\t")
        x, y, w, h = (int(v) for v in box.split())
        found.append((x, y, w, h, text.strip()))
    return found


def run_ocr(path: Path) -> list[tuple[int, str]]:
    return [(y, text) for _, y, _, _, text in boxes(path)]


def view_text(view: Image.Image, name: str = "ocr_view") -> list[tuple[int, int, int, int, str]]:
    """Text boxes of a view-size screenshot, in view coordinates."""
    path = d.work_path(f"{name}.png")
    view.save(path)
    return boxes(path)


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
    path = d.work_path(f"{name}.png")
    sheet.save(path)
    texts = [""] * len(crops)
    for y, text in run_ocr(path):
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
    path = d.work_path(f"{name}.png")
    sheet.save(path)
    found = [""] * len(tiles)
    for bx, by, bw, bh, text in boxes(path):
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
FREE_REFRESH_BUTTON = (1235, 410, 130, 95)  # round «Обновить» button of the open shop  # big black level digit in «Покупка опыта»


def gold(img: Image.Image) -> int | None:
    for ink_min in GOLD_INK_MINS:
        digits = "".join(ch for ch in read_rows(img, [GOLD_BOX], "ocr_gold", ink_min)[0] if ch.isdigit())
        if digits:
            return int(digits)
    digits = labelled_digits(img, GOLD_DIGITS_BOX, "ocr_gold_digit")
    return int(digits) if digits else None


def free_refreshes(img: Image.Image) -> int:
    """Free shop rerolls left: the open shop's refresh button reads «Бесплатное обновление N» instead of a price."""
    k = img.width / d.VIEW_W
    x, y, w, h = FREE_REFRESH_BUTTON
    crop = img.crop(tuple(round(v * k) for v in (x, y, x + w, y + h)))
    path = d.work_path("ocr_free.png")
    crop.resize((round(crop.width * OCR_TARGET_K / k), round(crop.height * OCR_TARGET_K / k)), Image.LANCZOS).save(path)
    text = " ".join(t for *_, t in boxes(path))
    if "есплат" not in text:
        return 0
    digits = "".join(ch for ch in text if ch.isdigit())
    return int(digits) if digits else 1


def dark_text(crop: Image.Image) -> Image.Image:
    """Black digits on a light panel (the level box): keep dark pixels as ink."""
    a = np.asarray(crop.convert("RGB"), dtype=np.int16)
    return Image.fromarray(np.where(a.max(axis=2) < DARK_TEXT_MAX, 0, 255).astype(np.uint8))


def labelled_digits(img: Image.Image, box: tuple[int, int, int, int], name: str, dark: bool = False,
                    ink_min: int = GOLD_INK_MINS[-1]) -> str:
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
    path = d.work_path(f"{name}.png")
    sheet.save(path)
    return "".join(ch for _, _, _, _, text in boxes(path) for ch in text.removeprefix("Gold") if ch.isdigit())


def normalize(text: str) -> str:
    text = text.strip()
    # Vision reads a leading "Г" as "І", "ı" or "l" ("І еоргина", "l епард").
    if text[:1] in GAMMA_LOOKALIKES:
        text = "г" + text[1:]
    text = text.lower().replace("ё", "е").translate(LATIN_LOOKALIKES)
    return "".join(ch for ch in text if ch.isalnum())


def matches(card_name: str, wanted: list[str]) -> str | None:
    """Fuzzy match; Vision sometimes returns a short Cyrillic word scrambled ("нонаеф"), so anagrams count too."""
    got = normalize(card_name)
    if not got:
        return None
    for target in wanted:
        want = normalize(target)
        if not want:
            continue  # ":" or "★" would otherwise match every card
        if sorted(got) == sorted(want):
            return target
        for candidate in (got, got[::-1]):
            if want in candidate or difflib.SequenceMatcher(None, candidate, want).ratio() >= MATCH_CUTOFF:
                return target
            # A partial name ("Пожиратель Луны") inside a longer, misread card name ("Пожирагель луны")
            windows = (candidate[i:i + len(want)] for i in range(len(candidate) - len(want) + 1))
            if len(want) >= PARTIAL_MIN_LEN and any(
                    difflib.SequenceMatcher(None, window, want).ratio() >= MATCH_CUTOFF for window in windows):
                return target
    return None
