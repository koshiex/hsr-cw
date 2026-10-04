"""Shop card names through the macOS Vision OCR helper (./ocr, built from ocr.swift)."""
import difflib
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

import device as d

OCR_BIN = Path(__file__).resolve().with_name("ocr")
SHOP_CARD_STEP = 245
SHOP_NAME_BOX = (168, 258, 150, 32)  # first card, view coordinates: x, y, w, h (name only, cost excluded)
SHOP_COST_BOX = (330, 258, 40, 32)
WHITE_TEXT_MIN = 185
ROW_PAD_PX = 24
# 0.8 let "Искра" match "Искорка" (0.83); real OCR slips score higher once lookalikes are normalized.
MATCH_CUTOFF = 0.88


def white_text(crop: Image.Image) -> Image.Image:
    """Card names are white on a coloured bar: keep near-white pixels as black ink on white paper."""
    a = np.asarray(crop.convert("RGB"), dtype=np.int16)
    ink = a.min(axis=2) > WHITE_TEXT_MIN
    return Image.fromarray(np.where(ink, 0, 255).astype(np.uint8))


def boxes(path: Path) -> list[tuple[int, int, int, int, str]]:
    """All text boxes of an image: (x, y, w, h, text) in image pixels."""
    out = subprocess.run([str(OCR_BIN), str(path)], capture_output=True, text=True, check=True).stdout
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


def read_rows(img: Image.Image, boxes: list[tuple[float, float, float, float]], name: str) -> list[str]:
    """OCR several view-space boxes of a full-resolution screenshot in one Vision call."""
    k = img.width / d.VIEW_W
    crops = [white_text(img.crop(tuple(round(v * k) for v in (x, y, x + w, y + h)))) for x, y, w, h in boxes]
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


def shop_cards(img: Image.Image) -> list[tuple[str, str]]:
    """(name, cost) for shop cards 1-5; empty name for a bought slot."""
    def shifted(box: tuple[int, int, int, int], i: int) -> tuple[int, int, int, int]:
        return (box[0] + i * SHOP_CARD_STEP, *box[1:])

    names = read_rows(img, [shifted(SHOP_NAME_BOX, i) for i in range(5)], "ocr_names")
    costs = read_rows(img, [shifted(SHOP_COST_BOX, i) for i in range(5)], "ocr_costs")
    return list(zip(names, costs))


LATIN_LOOKALIKES = str.maketrans("aceopxyk", "асеорхук")
GAMMA_LOOKALIKES = ("І", "ı", "l", "|", "I")
GOLD_BOX = (1275, 770, 85, 45)


def gold(img: Image.Image) -> int | None:
    digits = "".join(ch for ch in read_rows(img, [GOLD_BOX], "ocr_gold")[0] if ch.isdigit())
    return int(digits) if digits else None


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
        if sorted(got) == sorted(want):
            return target
        for candidate in (got, got[::-1]):
            if want in candidate or difflib.SequenceMatcher(None, candidate, want).ratio() >= MATCH_CUTOFF:
                return target
    return None
