"""Read actionable preparation choices from one board frame, without opening panels."""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

import board
import device as d
from device import image_profile as image_profile
import parse
from screen import game_text, slot_xy, state, view_from


ITEM_NAMES = {
    'victory-banner': 'Знамя победы',
    'disarming-privilege': 'Обезоруживающий удар: Привилегия',
}
HERO_NAMES = {'boothill': 'Бутхилл', 'firefly': 'Светлячок'}
# Same artwork has different size and vertical alignment in the three rows.
PORTRAIT_CROPS = {'b': (35, -9), 'f': (31, -4), 'o': (31, -12)}
# The coloured price band at the foot of a bench card, ordered by base cost.
COST_COLORS = np.array([(136, 136, 146), (79, 130, 119), (103, 115, 207),
                        (140, 115, 232), (192, 158, 88)], dtype=np.int16)


def signature(view, x, y, half_width, half_height, size):
    box = tuple(round(v) for v in (x - half_width, y - half_height, x + half_width, y + half_height))
    return np.asarray(view.crop(box).resize((size, size), Image.Resampling.LANCZOS), dtype=np.int16)


@lru_cache(maxsize=32)
def reference(folder: Path, name: str):
    path = folder / 'readiness' / f'{name}.png'
    if path.is_file():
        with Image.open(path) as image:
            return np.asarray(image.convert('RGB'), dtype=np.int16)
    return None


def distance(a, b):
    return np.abs(a - b).mean() if b is not None else float('inf')


def recognize(icon, folder, names, threshold):
    score, label = min((distance(icon, reference(folder, key)), label) for key, label in names.items())
    return label if score < threshold else ''


def projector_position(view):
    ref = reference(d.profile_dir(), 'staff-projector')
    if ref is None:
        return None
    # The consumables grow left of the wrench and do not have fixed slot indices.
    score, x = min((distance(signature(view, x, 141, 21, 21, 20), ref), x)
                   for x in range(440, 1342, 4))
    return (x, 141) if score < 20 else None


def framed_item(pixels, x, y):
    # Every side of an inventory square has a straight edge. Grey pixels alone also match the scenery.
    for axis in (pixels, pixels.swapaxes(0, 1)):
        for sign in (-1, 1):
            offsets = x + sign * np.arange(26, 38)
            inside = axis[y - 20:y + 20, offsets - 2]
            outside = axis[y - 20:y + 20, offsets + 2]
            if np.abs(outside - inside).mean(axis=(0, 2)).max() < 48:
                return False
        x, y = y, x
    return True


def inventory(view):
    items = {}
    pixels = np.asarray(view, dtype=np.int16)
    folder = d.profile_dir()
    for i in range(1, board.ITEM_SLOTS + 1):
        token = f'e{i}'
        x, y = map(round, slot_xy(token, view))
        if framed_item(pixels, x, y):
            icon = signature(view, x, y, 29, 29, 20)
            items[token] = recognize(icon, folder, ITEM_NAMES, 15)
    return items


def equipped_count(pixels, x, y):
    # One, two or three small icons are centred together under the portrait.
    def contrast(dx):
        return pixels[y - 9:y + 9, x + dx - 4:x + dx + 4].std(axis=(0, 1)).mean()

    for count, dx in ((3, 42), (2, 24)):
        if min(contrast(-dx), contrast(dx)) > 16:
            return count
    return int(contrast(0) > 15)


def portrait(view, token):
    x, y = slot_xy(token, view)
    width, dy = PORTRAIT_CROPS[token[0]]
    return signature(view, x, y + dy, width, round(width * 30 / 35), 16)


def card_cost(pixels, view, token):
    x, y = map(round, slot_xy(token, view))
    y += {'b': 52, 'f': 48, 'o': 37}[token[0]]
    stripe = np.median(pixels[y - 1:y + 2, x - 20:x + 20], axis=(0, 1))
    scores = np.abs(COST_COLORS - stripe).sum(axis=1)
    return int(scores.argmin()) + 1 if scores.min() < 45 else None


@dataclass
class Readiness:
    projector: tuple[int, int] | None
    promotions: list[tuple[str, int, int, tuple[str, ...]]]
    names: dict[str, str]
    items: dict[str, str]
    equipped: dict[str, int]
    free_bench: int
    unreadable_copies: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def lines(self):
        lines = []
        if self.projector:
            x, y = self.projector
            lines.append(f'Проектор сотрудника ({x},{y}) · даёт 1 копию героя стоимостью до 3')
            for token, owned, needed, bench in self.promotions:
                label = self.names.get(token, 'Герой')
                destination = 3 if needed == 9 else 2
                slots = ', '.join((token, *bench))
                lines.append(f'  {label} [{slots}] {owned}/{needed} → {destination}★ · hsr place {x},{y}:{token}')
            for token, unknown in self.unreadable_copies.items():
                lines.append(f"  {token}: видны копии, звёзды не читаются у {', '.join(unknown)}. Повышение не подтверждено.")
        if self.items:
            gear = ', '.join(f'{slot} {name}'.rstrip() for slot, name in self.items.items())
            free = ', '.join(f'{slot} ({count}/3)' for slot, count in self.equipped.items() if count < 3)
            lines.append(f'В инвентаре — {gear}. Место под предметы — {free or "свободных слотов не видно"}.')
        return lines


def inspect_board(view: Image.Image, rows: list[parse.Row]) -> Readiness:
    pixels = np.asarray(view, dtype=np.int16)
    chests = board.chest_slots(view, rows)
    deployed = [t for side in ('f', 'o') for t in board.slot_tokens(side, view) if board.occupied(view, t)]
    bench = [t for t in board.slot_tokens('b', view) if board.occupied(view, t) and t not in chests]
    equipped = {}
    for token in deployed:
        x, y = map(round, slot_xy(token, view))
        equipped[token] = equipped_count(pixels, x, y + (65 if token.startswith('f') else 60))
    free_bench = board.BENCH_SLOTS - len(bench) - len(chests)
    report = Readiness(projector_position(view), [], {}, inventory(view), equipped, free_bench)
    if not report.projector or not deployed:
        return report
    costs = {t: card_cost(pixels, view, t) for t in deployed}
    portraits = {t: portrait(view, t) for t in deployed if costs[t] not in (4, 5)}
    if not portraits:
        return report
    copies = {t: [] for t in deployed}
    for token in bench:
        cost = card_cost(pixels, view, token)
        if cost in (4, 5):
            continue
        face = portrait(view, token)
        scores = sorted((distance(face, other), t) for t, other in portraits.items())
        best, target = scores[0]
        if best < 25 and (len(scores) == 1 or scores[1][0] - best > 6):
            copies[target].append((token, board.stars(view, token)))
            if costs[target] is None and cost in (1, 2, 3):
                costs[target] = cost
    for token, matches in copies.items():
        if not matches or costs[token] not in (1, 2, 3):
            continue
        stars = board.stars(view, token)
        unknown = tuple(slot for slot, rank in [(token, stars), *matches] if rank is None)
        if stars != 3 and unknown:
            report.unreadable_copies[token] = unknown
        elif stars in (1, 2) and all(rank in (1, 2) for _, rank in matches):
            owned = 3 ** (stars - 1) + sum(3 ** (s - 1) for _, s in matches)
            needed = 3 ** stars
            if owned + 1 == needed:
                report.promotions.append((token, owned, needed, tuple(t for t, _ in matches)))
                name = recognize(portraits[token], d.profile_dir(), HERO_NAMES, 17)
                if name:
                    report.names[token] = name
    return report


def row_advice(view: Image.Image) -> list[str]:
    """Offer an empty slot across the board only for deployed units with the red position marker."""
    occupied = {}
    empty = {}
    for side in ('f', 'o'):
        tokens = board.slot_tokens(side, view)
        occupied[side] = [token for token in tokens if board.occupied(view, token)]
        empty[side] = [token for token in tokens if token not in occupied[side]]
    lines = []
    for side, opposite in (('f', 'o'), ('o', 'f')):
        for token in occupied[side]:
            if board.misplaced(view, token):
                action = f'hsr place {token}:{empty[opposite].pop(0)}' if empty[opposite] else 'hsr board для выбора обмена'
                lines.append(f'{token} · красный значок позиции. Проверьте hsr info {token}. '
                             f'Если панель указывает другой ряд, используйте {action}.')
    return lines


def cmd_ready(*args: str) -> None:
    """Inspect a live board or a saved frame; reading a file never contacts adb."""
    if args and (len(args) != 2 or args[0] != '--png'):
        raise SystemExit('usage: hsr ready [--png FILE]')
    with d.saved_profile(args[1] if args else None):
        _, view = view_from(args)
        current = state(view)
        if current != 'board':
            raise SystemExit(f'hsr ready: требуется открытое поле, текущий экран {current}')
        rows = game_text(view, 'ocr_ready')
        from screen import launch_button
        if launch_button(view, rows) == "lead":
            print("fight blocked: выберите протагониста — hsr lead-open")
        report = inspect_board(view, rows)
        print(f'Узел {parse.board_status(rows).node or "?"}. Свободных мест на скамейке {report.free_bench}.')
        print('\n'.join(row_advice(view) + report.lines()) or 'Проектор и свободная экипировка не обнаружены.')
