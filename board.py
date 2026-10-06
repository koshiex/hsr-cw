"""Preparation-phase commands: board readout, shop, units, items, orbs and chests."""
import dataclasses
import os
import re
import sys
import time
from collections import deque

import numpy as np
from PIL import Image

import device as d
import ocr
import parse
from screen import (SELECT_DIALOGS, TWO_CARD_DIALOGS, close_layers, ensure_shop, grab_view, offfield_slots, report,
                    resolve_select_dialog, slot, slot_xy, state, wait_known)

REFRESH_COST = 2
XP_COST = 4
GOLD_FLOOR = 50  # 50 gold = maximum interest; HSR_FLOOR overrides it for rerolls and XP (purchases ignore it)
MAX_LEVEL = 10
ROLL_BLIND_SLOTS = 3
ROLL_BLIND_LIMIT = 2
BOND_FLASH_S = 2.0
GOLD_READ_RETRIES = 3
LEVEL_MAX_BUYS = 30
LEVEL_CONFIRM_S = 1.0
STATUS_RETRIES = 3
ORB_REGION = (925, 140, 1215, 440)  # orbs float over the whole right half of the board
ORB_STEP = 4
ORB_MIN_CELLS = 6
ORB_PRESS_MS = 120
ORB_GAP_S = 0.8
ORB_MAX_PRESSES = 40
BENCH_SLOTS = 9
ITEM_SLOTS = 18  # three columns of six: right e1-e6, middle e7-e12, left e13-e18
ORB_TILE_HALF = 40
ORB_MERGE_PX = 22
ORB_THIRD_COLUMN_X = 1145
ORB_CONSUMABLES_X, ORB_CONSUMABLES_Y = 1075, 260  # consumables row and the tracked-synthesis hint
ORB_SAME_SPOT_PX = 30  # an orb still there after two presses on its spot does not open (grey ones drift and split)
SLOT_HALF = 28
SLOT_OCCUPIED_STD = 45  # empty bench ~6, empty field/off-field box ~33, any portrait > 50
STAR_BAND = (-34, 25, 34, 41)  # star glyphs under the portrait, relative to the slot centre
POSITION_ICON = (24, -46, 44, -20)  # top-right position icon; red fill = wrong row, empowerment lost
RED_ICON_MIN_PX = 15
ITEM_RING_HALVES = range(28, 36)
ITEM_RING_MIN = 0.25  # share of light-grey pixels on the item tile frame; empty slots score 0
TOOLTIP_BOX = (900, 110, 1220, 200)  # title area of an item tooltip
TOOLTIP_MIN_DIFF = 25
TOOLTIP_RETRY_S = 0.6
TOOLTIP_CLOSE_S = 1.0
BOND_LIT = 200
STREAK_BOX = (1194, 744, 1232, 784)
CHEST_MAX = 8
CHEST_LABEL_MIN_Y = 780
CHEST_LABEL_TO_CARD_DY = 40
CHEST_Y = 200
CRAFT_OK_X, CRAFT_OK_DY = 1310, 70
# Item names as shown in the client; order = preference for the Himeko: Nova build (Firestorm + 2 Chainsaw).
DEFAULT_ITEM_PREFS = ("Счастливая звезда", "Перочинный нож", "Роликовые коньки", "Фотонная ячейка", "Пистолет мира")


def gold_floor() -> int:
    value = os.environ.get("HSR_FLOOR", "")
    return d.to_int(value, "HSR_FLOOR", 0, 999) if value else GOLD_FLOOR


def wanted_names(names: tuple[str, ...], what: str) -> list[str]:
    if not names:
        sys.exit(f"give at least one {what} name")
    empty = [n for n in names if not ocr.normalize(n)]
    if empty:
        sys.exit(f"{what} names without letters or digits match everything: {empty}")
    return list(names)


# Board readout: one screenshot, one OCR call.

def components(mask: np.ndarray, min_cells: int) -> list[list[tuple[int, int]]]:
    seen = np.zeros_like(mask)
    found = []
    for start in zip(*np.nonzero(mask)):
        if seen[start]:
            continue
        cells, queue = [], deque([start])
        seen[start] = True
        while queue:
            cy, cx = queue.popleft()
            cells.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < mask.shape[0] and 0 <= nx < mask.shape[1] and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    queue.append((ny, nx))
        if len(cells) >= min_cells:
            found.append(cells)
    return found


def occupied(view: Image.Image, token: str) -> bool:
    x, y = slot_xy(token, view)
    crop = view.crop((x - SLOT_HALF, y - SLOT_HALF, x + SLOT_HALF, y + SLOT_HALF))
    return float(np.asarray(crop, dtype=np.int16).std()) > SLOT_OCCUPIED_STD


def stars(view: Image.Image, token: str) -> int:
    x, y = slot_xy(token, view)
    dx0, dy0, dx1, dy1 = STAR_BAND
    a = np.asarray(view.crop((int(x + dx0), int(y + dy0), int(x + dx1), int(y + dy1))), dtype=np.int16)
    mask = (a[..., 0] > 225) & (a[..., 1] > 195) & (a[..., 2] > 130) & (a[..., 0] - a[..., 2] > 20)
    return len(components(mask, 5))


def misplaced(view: Image.Image, token: str) -> bool:
    x, y = slot_xy(token, view)
    dx0, dy0, dx1, dy1 = POSITION_ICON
    a = np.asarray(view.crop((int(x + dx0), int(y + dy0), int(x + dx1), int(y + dy1))), dtype=np.int16)
    return int(((a[..., 0] > 170) & (a[..., 1] < 120) & (a[..., 2] < 120)).sum()) >= RED_ICON_MIN_PX


def slot_tokens(where: str, view: Image.Image) -> list[str]:
    groups = {"b": [f"b{i}" for i in range(1, 10)], "f": [f"f{i}" for i in range(1, 5)],
              "o": [f"o{i}" for i in range(1, offfield_slots(view) + 1)]}
    if where == "all":
        return groups["f"] + groups["o"] + groups["b"]
    if where not in groups:
        sys.exit("where must be b, f, o or all")
    return groups[where]


def chest_slots(view: Image.Image, rows: list[parse.Row]) -> set[str]:
    """Bench slots holding an unopened chest or token (an «Открыть» label under the slot)."""
    labels = [parse.center(r) for r in parse.find(rows, "Открыть") if r[1] > CHEST_LABEL_MIN_Y]
    return {t for t in slot_tokens("b", view)
            if any(abs(slot_xy(t, view)[0] - x) < SLOT_HALF * 2 for x, _ in labels)}


def slots_line(view: Image.Image, rows: list[parse.Row]) -> str:
    """"field f1:2★ f2:1★! ... | off o1:2★ | bench b1:1★ b9:chest (3/9)"; "!" = wrong row (empowerment lost)."""
    chests = chest_slots(view, rows)
    parts = []
    for where, title in (("f", "field"), ("o", "off"), ("b", "bench")):
        cells = []
        for token in slot_tokens(where, view):
            if token in chests:
                cells.append(f"{token}:chest")
            elif occupied(view, token):
                count = stars(view, token)
                cells.append(f"{token}:{count}★{'!' if misplaced(view, token) else ''}" if count else f"{token}:bond")
        suffix = f" ({len(cells)}/9)" if where == "b" else ""
        parts.append(f"{title} {' '.join(cells) or '-'}{suffix}")
    return " | ".join(parts)


def bond_line(view: Image.Image, bond: parse.BondRow) -> str:
    """Lit thresholds are bright, unlit grey; an inactive bond shows "count/next" all grey."""
    if not bond.thresholds:
        return bond.name if bond.name in parse.UNIQUE_BONDS else f"{bond.name} ?/? (thresholds not read)"
    x, y, w, h = bond.box
    bright = (np.asarray(view.crop((x, y, x + w, y + h)), dtype=np.int16).max(axis=2) > BOND_LIT).any(axis=0)
    text = bond.thresholds
    lit = [m.group() for m in re.finditer(r"\d+", text)
           if bright[int(m.start() / len(text) * w):max(int(m.end() / len(text) * w), 1)].sum() >= 2]
    if not lit:
        return f"{bond.name} {text} (off)"
    return f"{bond.name} {text} (on {lit[-1]})"


def board_report(view: Image.Image) -> list[str]:
    """Status line, slots with stars and wrong-row flags, bonds; about one second without taps."""
    rows = ocr.view_text(view, "ocr_board")
    status = full_status(view, rows)
    streak = ocr.small_numbers([view.crop(STREAK_BOX)], "ocr_streak")[0] or "?"
    orbs = len(find_orbs(view))
    items = len(item_slots(view))
    lines = [f"{status} | streak {streak}" + (f" | ORE ORBS {orbs}: hsr orbs" if orbs else "")
             + (f" | ITEMS {items} unequipped: hsr items, craft, equip" if items else ""), slots_line(view, rows)]
    bonds = [bond_line(view, b) for b in parse.bond_rows(rows)]
    lines.append("bonds: " + ("; ".join(bonds) if bonds else "-") + " (panel shows up to 7)")
    return lines


def full_status(view: Image.Image, rows: list[parse.Row]) -> parse.BoardStatus:
    """Top-bar status; gold 0-9 is a lone digit the page OCR skips, so it is re-read from the counter."""
    found = parse.board_status(rows)
    if found.gold is None:
        found = dataclasses.replace(found, gold=ocr.gold(view))
    # The XP denominator is ambiguous across ranks (72 = level 8 at A5, level 9 at A3-A4): read the digit itself.
    digit = ocr.labelled_digits(view, ocr.LEVEL_DIGIT_BOX, "ocr_level", dark=True)
    if digit.isdigit() and 1 <= int(digit) <= MAX_LEVEL:
        found = dataclasses.replace(found, level=int(digit))
    return found


def status(view: Image.Image | None = None) -> parse.BoardStatus:
    view = view or grab_view()
    return full_status(view, ocr.view_text(view, "ocr_board"))


def settled_board_view() -> Image.Image:
    """Board frame without transient overlays (orb coins fly over the shop button after a press)."""
    view = grab_view()
    if state(view) == "unknown" and wait_known() != "unknown":
        d.invalidate()
        view = grab_view()
    return view


def cmd_board() -> None:
    """Close the shop and any layer, then the board readout."""
    ensure_shop(False)
    view = settled_board_view()
    for line in board_report(view):
        print(line)
    report(view)


# Shop.

def print_shop(img: Image.Image) -> list[tuple[str, str]]:
    cards = ocr.shop_cards(img)
    print(f"gold {ocr.gold(img)} | " + " | ".join(f"{i}:{name or '-'}({cost or '?'})"
                                                  for i, (name, cost) in enumerate(cards, 1)))
    return cards


def cmd_shop() -> None:
    ensure_shop(True)
    img = d.grab()
    print_shop(img)
    report(d.to_view(img))


def read_gold(img: Image.Image) -> int | None:
    gold = ocr.gold(img)
    for _ in range(GOLD_READ_RETRIES):
        if gold is not None:
            break
        time.sleep(1)  # a star-up animation can cover the counter for a moment after a purchase
        gold = ocr.gold(d.grab(fresh=True))
    return gold


def buy_cards(slots: list[int], cards: list[tuple[str, str]]) -> tuple[list[str], int | None, bool]:
    """Buy shop slots and verify each purchase by its slot becoming empty.

    Purchases ignore the gold floor (it guards rerolls and XP); a wanted copy is what the gold is for.
    Returns (bought names, gold after, blocked) - blocked when a tap did not buy (full bench, animation).
    """
    gold_before = read_gold(d.grab())
    d.run("; ".join(f"tap shop{i}; wait 0.7" for i in slots))
    img = d.grab()
    after = ocr.shop_cards(img)
    gold_after = read_gold(img)
    others = [j for j in range(1, len(cards) + 1) if j not in slots]
    # A full bench dims the whole shop: then an unreadable slot proves nothing; count purchases by the gold spent.
    dimmed = any(cards[j - 1][0] and not after[j - 1][0] for j in others)
    if dimmed:
        bought = bought_by_gold(slots, cards, gold_before, gold_after)
    else:
        bought = [cards[i - 1][0] for i in slots if not after[i - 1][0]]
    blocked = dimmed or len(bought) < len(slots)
    if blocked:
        print("some purchases did not go through or the bench is now full: sell or deploy, then retry")
    return bought, gold_after, blocked


def bought_by_gold(slots: list[int], cards: list[tuple[str, str]], before: int | None, after: int | None) -> list[str]:
    """Slots bought, in tap order, whose costs add up to the gold spent (unknown gold: the first slot only)."""
    if before is None or after is None:
        return [cards[slots[0] - 1][0]]
    spent, bought = before - after, []
    for i in slots:
        digits = re.sub(r"\D", "", cards[i - 1][1])
        cost = int(digits[0]) if digits else 1
        if spent < cost:
            break
        spent -= cost
        bought.append(cards[i - 1][0])
    return bought


def cmd_roll(max_refreshes: str, *names: str) -> None:
    """Buy cards matching NAMES, reroll up to MAX times (2 gold each).

    Matching cards are always bought; a paid reroll happens only while gold stays at HSR_FLOOR or above
    (default 50). Free rerolls («↻ N» on the shop button) are always used.
    """
    rolls = d.to_int(max_refreshes, "MAX", 0, 100)
    wanted = wanted_names(names, "card")
    floor = gold_floor()
    ensure_shop(True)
    bought: list[str] = []
    blind_rolls = 0
    for roll in range(rolls + 1):
        img = d.grab()
        cards = print_shop(img)
        # With a full bench the cards are dimmed and their names stop reading; rerolling then wastes gold.
        blind_rolls = blind_rolls + 1 if sum(1 for name, _ in cards if not name) >= ROLL_BLIND_SLOTS else 0
        if blind_rolls >= ROLL_BLIND_LIMIT:
            print("shop names unreadable twice in a row (bench full?): sell or deploy units, then roll again")
            break
        gold = read_gold(img)
        hits = [i for i, (name, _) in enumerate(cards, 1) if ocr.matches(name, wanted)]
        if hits:
            got, gold, blocked = buy_cards(hits, cards)
            bought += got
            if blocked:
                break
        if roll == rolls:
            break
        free = ocr.free_refreshes(img)  # «↻ N» rerolls cost nothing, so the gold floor does not apply
        if not free and (gold is None or gold - REFRESH_COST < floor):
            break
        d.run("tap refresh; wait 1.2")
    print("bought:", ", ".join(bought) or "nothing")
    report()


def cmd_buy(*slots: str) -> None:
    """Buy shop cards by slot 1-5 and check that each purchase happened."""
    picks = [d.to_int(s, "slot", 1, 5) for s in slots]
    if not picks:
        sys.exit("usage: hsr buy N [N ...]")
    ensure_shop(True)
    got, gold, _ = buy_cards(picks, ocr.shop_cards(d.grab()))
    print(f"bought: {', '.join(got) or 'nothing'} | gold {gold}")
    report()


def cmd_refresh(times: str = "1") -> None:
    ensure_shop(True)
    d.run("; ".join("tap refresh; wait 1.2" for _ in range(d.to_int(times, "TIMES", 1, 50))))
    print_shop(d.grab())
    report()


def cmd_xp(times: str = "1") -> None:
    """Buy XP TIMES times, never below HSR_FLOOR gold (default 50)."""
    wanted = d.to_int(times, "TIMES", 1, 30)
    floor = gold_floor()
    ensure_shop(False)
    current = status()
    if current.gold is None:
        sys.exit(f"could not read gold, nothing bought: {current}")
    affordable = max(0, min(wanted, (current.gold - floor) // XP_COST))
    if affordable < wanted:
        print(f"buying {affordable} of {wanted}: gold floor {floor} (HSR_FLOOR)")
    if affordable:
        d.run("; ".join("tap buy_xp; wait 0.6" for _ in range(affordable)))
    print(status())
    report()


def cmd_level(target: str) -> None:
    """Buy XP until the level reaches TARGET or gold would drop below HSR_FLOOR (default 50)."""
    goal = d.to_int(target, "level", 1, MAX_LEVEL)
    floor = gold_floor()
    ensure_shop(False)
    current = status()
    buys = 0
    for _ in range(LEVEL_MAX_BUYS):
        for _ in range(STATUS_RETRIES):  # a level-up animation hides the level digit for a moment
            if current.level is not None and current.gold is not None:
                break
            time.sleep(1)
            d.invalidate()
            current = status()
        if current.level is None or current.gold is None:
            sys.exit(f"could not read level/gold after {buys} XP purchases: {current}")
        if current.level >= goal:
            time.sleep(LEVEL_CONFIRM_S)  # the XP bar animation can show the next digit for a moment
            d.invalidate()
            confirmed = status()
            if confirmed.level is not None and confirmed.level >= goal:
                current = confirmed
                break
            current = confirmed
            continue
        if current.gold - XP_COST < floor:
            print(f"stopped at the gold floor {floor} (HSR_FLOOR)")
            break
        d.run("tap buy_xp; wait 0.8")
        buys += 1
        current = status()
    print(current)
    report()


# Units.

def drag_unit(move: str) -> None:
    if move.count(":") != 1:
        sys.exit(f"move must look like SRC:DST, got {move!r}")
    ensure_shop(False)
    view = grab_view()
    src, dst = (slot(token, view) for token in move.split(":"))
    d.run(f"drag {src} {dst} 700; wait 0.9")
    dialog = state(grab_view())
    if dialog in TWO_CARD_DIALOGS:
        sys.exit(f"{move}: {dialog} dialog opened: hsr look, then hsr choose 1|2")
    if dialog in SELECT_DIALOGS:
        if os.environ.get("HSR_PICK") == "ask":
            sys.exit(f"{move}: {dialog} dialog left open (HSR_PICK=ask): hsr look, then hsr select N")
        print(f"{move}: {dialog} dialog opened")
        resolve_select_dialog(dialog)


def cmd_place(*moves: str) -> None:
    """Moves like b8:f1, f2:o1 or e1:f3; an occupied target swaps units, an item onto a unit equips it."""
    if not moves:
        sys.exit("usage: hsr place SRC:DST ...")
    for move in moves:
        drag_unit(move)
    ensure_shop(False)
    time.sleep(BOND_FLASH_S)  # orange bond-activation diamonds over units read as the red "wrong row" icon
    d.invalidate()
    view = grab_view()
    print(board_report(view)[0])
    print(slots_line(view, ocr.view_text(view, "ocr_board")))
    report(view)


def cmd_sell(*slots: str) -> None:
    if not slots:
        sys.exit("usage: hsr sell SLOT ...")
    for token in slots:
        ensure_shop(False)
        d.run(f"tap {slot(token)}; wait 1")
        if state(grab_view()) != "unitpanel":
            close_layers()
            sys.exit(f"{token}: no unit panel opened, nothing sold")
        d.run("tap sell_btn; wait 1")
    report()


def unit_info(token: str) -> parse.UnitInfo | None:
    ensure_shop(False)
    d.run(f"tap {slot(token)}; wait 1.2")
    view = grab_view()
    info = parse.unit_panel(ocr.view_text(view, "ocr_panel")) if state(view) == "unitpanel" else None
    close_layers()
    return info


def cmd_info(target: str) -> None:
    """Name, cost, position, bonds and roles of one unit (unit panel OCR)."""
    info = unit_info(target)
    print(f"{target}: {info if info else 'no unit panel opened'}")


def cmd_units(where: str = "all") -> None:
    """Identify every occupied slot: f field, o off-field, b bench, or all (about 2 s per unit); chests skipped."""
    ensure_shop(False)
    view = grab_view()
    chests = chest_slots(view, ocr.view_text(view, "ocr_board"))
    for token in [t for t in slot_tokens(where, view) if occupied(view, t)]:
        if token in chests:
            print(f"{token}: chest (hsr chests)")
            continue
        info = unit_info(token)
        print(f"{token}: {stars(view, token)}★{' wrong row' if misplaced(view, token) else ''} "
              f"{info if info else 'no unit panel opened'}")


# Orbs and chests.

def find_orbs(view: Image.Image) -> list[tuple[float, float]]:
    """Crystal ore orbs: light grey or saturated blue blobs on the blue board."""
    x0, y0, _, _ = ORB_REGION
    a = np.asarray(view.crop(ORB_REGION), dtype=np.int16)[::ORB_STEP, ::ORB_STEP]
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mask = ((r > 130) & (g > 130)) | ((b > 225) & (g - r > 35))
    centres: list[tuple[float, float]] = []
    for cells in components(mask, ORB_MIN_CELLS):
        cx = x0 + float(np.mean([c[1] for c in cells])) * ORB_STEP
        cy = y0 + float(np.mean([c[0] for c in cells])) * ORB_STEP
        # Highlights split one orb into several blobs: keep one centre per orb.
        if not any(abs(cx - ox) < ORB_MERGE_PX and abs(cy - oy) < ORB_MERGE_PX for ox, oy in centres):
            centres.append((cx, cy))
    # The consumables row (furnace, wrench, extra tiles) grows leftwards along the top-right corner,
    # and a long item column spills into a third column: framed tiles are never orbs.
    occupied_tiles = item_slots(view)
    tiles = [slot_xy(t, view) for t in occupied_tiles]
    # Emblem and card tiles of the third column have coloured frames the ring check misses.
    third_column = any(int(t[1:]) >= 7 for t in occupied_tiles)
    return [(x, y) for x, y in centres if not (x > ORB_CONSUMABLES_X and y < ORB_CONSUMABLES_Y)
            and not (third_column and x > ORB_THIRD_COLUMN_X)
            and not any(abs(x - tx) < ORB_TILE_HALF and abs(y - ty) < ORB_TILE_HALF for tx, ty in tiles)]


def open_orbs() -> int:
    """Press orbs one at a time for ORB_PRESS_MS (the game drops instant `input tap` events on orbs).

    Orbs drift, so every press uses a new frame. A spot pressed twice is given up on.
    """
    ensure_shop(False)
    pressed: list[tuple[float, float]] = []
    for _ in range(ORB_MAX_PRESSES):
        def tries(orb: tuple[float, float]) -> int:
            return sum(1 for p in pressed if abs(p[0] - orb[0]) < ORB_SAME_SPOT_PX and abs(p[1] - orb[1]) < ORB_SAME_SPOT_PX)
        orbs = [o for o in find_orbs(grab_view()) if tries(o) < 2]
        if not orbs:
            break
        x, y = orbs[0]
        d.run(f"hold {x:.0f},{y:.0f} {ORB_PRESS_MS}; wait {ORB_GAP_S}")
        pressed.append((x, y))
    view = grab_view()
    left = find_orbs(view)
    if left:
        bench = sum(1 for t in slot_tokens("b", view) if occupied(view, t))
        reason = "bench full: sell spares, then hsr orbs" if bench >= BENCH_SLOTS else "some orbs do not open"
        print(f"orbs left: {len(left)} ({reason})")
    return len(pressed)


def cmd_orbs() -> None:
    print(f"presses: {open_orbs()}")
    report()


def item_prefs(prefs: tuple[str, ...]) -> list[str]:
    """Explicit names, else HSR_ITEMS (comma-separated client names), else the Himeko: Nova build."""
    if prefs:
        return wanted_names(prefs, "item")
    env = [p.strip() for p in os.environ.get("HSR_ITEMS", "").split(",") if p.strip()]
    return wanted_names(tuple(env), "HSR_ITEMS") if env else list(DEFAULT_ITEM_PREFS)


def open_chests(prefs: tuple[str, ...]) -> int:
    """Open every «Открыть» item on the bench; a lucky token opens the expert dialog and stops here."""
    wanted = [ocr.normalize(p) for p in item_prefs(prefs)]
    opened = 0
    for _ in range(CHEST_MAX):
        ensure_shop(False)
        labels = [parse.center(r) for r in parse.find(ocr.view_text(grab_view()), "Открыть") if r[1] > CHEST_LABEL_MIN_Y]
        if not labels:
            break
        d.run(f"tap {labels[0][0]:.0f},{labels[0][1] - CHEST_LABEL_TO_CARD_DY:.0f}; wait 2")
        view = grab_view()
        current = state(view)
        if current in ("expert", "contract"):
            for i, texts in enumerate(parse.dialog_cards(current, ocr.view_text(view)), 1):
                print(f"  {i}: {' | '.join(texts)}")
            sys.exit(f"a bench token opened «{current}»: choose with hsr {current} N")
        if current != "chest":
            sys.exit(f"chest did not open, screen {current}: {d.save_view(view, 'stuck')} (hsr look)")
        names = parse.chest_names(ocr.view_text(view))
        card = next((i for want in wanted for i, name in enumerate(names, 1) if want in ocr.normalize(name)), 1)
        print(f"chest: {names} -> {names[card - 1]}")
        d.run(f"tap {parse.CHEST_FIRST_X + (card - 1) * parse.CHEST_STEP_X:.0f},{CHEST_Y}; wait 1.5")
        opened += 1
    return opened


def cmd_chests(*prefs: str) -> None:
    """Open every bench chest; take the first item matching PREFS (client names), else the first card."""
    print(f"chests opened: {open_chests(prefs)}")
    report()


# Items.

def ring_score(view: Image.Image, x: float, y: float) -> float:
    """Share of light-grey pixels on the square frame of an item tile, best over a few frame sizes."""
    a = np.asarray(view, dtype=np.int16)
    best = 0.0
    for half in ITEM_RING_HALVES:
        x0, x1, y0, y1 = int(x - half), int(x + half), int(y - half), int(y + half)
        ring = np.concatenate([a[y0, x0:x1], a[y1, x0:x1], a[y0:y1, x0], a[y0:y1, x1]])
        grey = (ring.min(axis=1) > 95) & (ring.max(axis=1) - ring.min(axis=1) < 45)
        best = max(best, float(grey.mean()))
    return best


def item_slots(view: Image.Image) -> list[str]:
    """Occupied item slots: e1-e6 right column, e7-e12 middle, e13-e18 left (framed tiles only)."""
    return [f"e{i}" for i in range(1, ITEM_SLOTS + 1) if ring_score(view, *slot_xy(f"e{i}", view)) >= ITEM_RING_MIN]


def tooltip_opened(before: Image.Image, after: Image.Image) -> bool:
    """The item tooltip covers TOOLTIP_BOX; decided by pixels, so an OCR miss cannot leave it open."""
    a = np.asarray(before.crop(TOOLTIP_BOX), dtype=np.int16)
    b = np.asarray(after.crop(TOOLTIP_BOX), dtype=np.int16)
    return float(np.abs(a - b).mean()) > TOOLTIP_MIN_DIFF


def list_items() -> list[tuple[str, str]]:
    """Tap every item slot e1-e18 and read its tooltip. Frame detection misses some icons (advanced items with
    a "0" counter), so every slot is tried; two empty slots in a row end the scan."""
    ensure_shop(False)
    # One bare-board baseline: a frame taken right after BACK can still show the closing tooltip.
    baseline = grab_view()
    found = []
    empty_streak = 0
    for name in [f"e{i}" for i in range(1, ITEM_SLOTS + 1)]:
        d.run(f"tap {slot(name, baseline)}; wait 1")
        after = grab_view()
        if not tooltip_opened(baseline, after):
            empty_streak += 1  # nothing opened: no BACK on the bare board (it would open a menu)
            if empty_streak >= 2:
                break
            continue
        title = parse.item_title(ocr.view_text(after, "ocr_item"))
        if not title:  # caught mid slide-in: read a newer frame once
            time.sleep(TOOLTIP_RETRY_S)
            title = parse.item_title(ocr.view_text(grab_view(fresh=True), "ocr_item"))
        if not title:
            # Something else changed on screen (a banner, the rewards bubble): not a tooltip, so no BACK.
            empty_streak += 1
            if empty_streak >= 2:
                break
            continue
        empty_streak = 0
        found.append((name, " / ".join(title[:2])))
        d.back(TOOLTIP_CLOSE_S)
    close_layers()
    return found


def cmd_items() -> None:
    """Name every item slot (tooltip OCR). Order changes after unequip or craft: rerun before crafting."""
    items = list_items()
    for name, title in items:
        print(f"{name}: {title}")
    if not items:
        print("no items")


def is_item_slot(token: str) -> bool:
    return token[:1] == "e" and token[1:].isdigit() and 1 <= int(token[1:]) <= ITEM_SLOTS


def item_slot_by_name(items: list[tuple[str, str]], wanted: str, skip: str | None = None) -> str:
    for name, title in items:
        if name != skip and ocr.normalize(wanted) in ocr.normalize(title):
            return name
    sys.exit(f"item not found: {wanted} (have: {', '.join(t.split(' / ')[0] for _, t in items) or 'nothing'})")


def cmd_craft(src: str, dst: str) -> None:
    """Merge item SRC onto item DST. Slots (e1-e18) or client item names; names re-read the item column."""
    if not (is_item_slot(src) and is_item_slot(dst)):
        items = list_items()
        if not is_item_slot(dst):
            dst = item_slot_by_name(items, wanted_names((dst,), "item")[0], skip=src if is_item_slot(src) else None)
        if not is_item_slot(src):
            src = item_slot_by_name(items, wanted_names((src,), "item")[0], skip=dst)
        print(f"craft {src} -> {dst}")
    if src == dst:
        sys.exit("an item cannot be merged with itself")
    ensure_shop(False)
    view = grab_view()
    _, target_y = slot_xy(dst, view)  # the ✓ button opens just below the target row
    d.run(f"drag {slot(src, view)} {slot(dst, view)} 700; wait 1; tap {CRAFT_OK_X},{target_y + CRAFT_OK_DY:.0f}; wait 1.5")
    after = grab_view()
    if parse.item_title(ocr.view_text(after, "ocr_item")):
        # No recipe for the pair (or slots moved since the last listing): the ✓ tap opened an item tooltip instead.
        d.back(TOOLTIP_CLOSE_S)
        sys.exit(f"craft {src} -> {dst} not confirmed (a tooltip opened instead); items reorder after every craft: "
                 "use item names or rerun hsr items")
    report()


def cmd_equip(item: str, target: str) -> None:
    """Equip an item by slot (e1-e18) or client name onto a unit slot."""
    if not is_item_slot(item):
        item = item_slot_by_name(list_items(), wanted_names((item,), "item")[0])
    drag_unit(f"{item}:{target}")
    report()


def cmd_unequip(*slots: str) -> None:
    """Drag the dismantling wrench onto units: their items return to the item column, no dialog."""
    if not slots:
        sys.exit("usage: hsr unequip SLOT ...")
    ensure_shop(False)
    view = grab_view()
    d.run("; ".join(f"drag wrench {slot(s, view)} 800; wait 1.2" for s in slots))
    report()


def cmd_prep(*args: str) -> None:
    """Routine start of a node: orbs, chests, optional roll (MAX NAME...), then the board readout."""
    if args and (not args[0].isdigit() or len(args) == 1):
        sys.exit("usage: hsr prep [MAX NAME ...]")
    print(f"orbs: {open_orbs()} presses")
    print(f"chests opened: {open_chests(())}")
    if args:
        cmd_roll(args[0], *args[1:])
    ensure_shop(False)
    view = settled_board_view()
    for line in board_report(view):
        print(line)
    report(view)


COMMANDS = {
    "board": cmd_board, "shop": cmd_shop, "roll": cmd_roll, "buy": cmd_buy, "refresh": cmd_refresh,
    "xp": cmd_xp, "level": cmd_level, "place": cmd_place, "sell": cmd_sell, "info": cmd_info,
    "units": cmd_units, "orbs": cmd_orbs, "chests": cmd_chests, "items": cmd_items, "craft": cmd_craft,
    "equip": cmd_equip, "unequip": cmd_unequip, "prep": cmd_prep,
}
