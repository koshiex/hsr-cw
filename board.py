"""Preparation-phase commands: shop, units, items, orbs and chests on the board."""
import os
import sys
import time
from collections import deque

import numpy as np
from PIL import Image

import device as d
import ocr
import parse
from screen import (SELECT_DIALOGS, ensure_shop, close_layers, grab_view, offfield_slots, report,
                    resolve_select_dialog, slot, slot_xy, state)

REFRESH_COST = 2
ROLL_GOLD_FLOOR = 50
ROLL_BLIND_SLOTS = 3
ROLL_BLIND_LIMIT = 2
GOLD_READ_RETRIES = 3
LEVEL_MAX_BUYS = 30
ORB_REGION = (930, 240, 1210, 430)
ORB_STEP = 4
ORB_MIN_CELLS = 6
ORB_PRESS_MS = 120
ORB_GAP_S = 1.2
ORB_PASSES = 3
SLOT_HALF = 28
SLOT_OCCUPIED_STD = 45  # empty bench ~6, empty field/off-field box ~33, any portrait > 50
ITEM_SLOT_MIN_STD = 28
CHEST_MAX = 8
CHEST_LABEL_MIN_Y = 780
CHEST_LABEL_TO_CARD_DY = 40
CHEST_Y = 200
CRAFT_OK_X, CRAFT_OK_DY = 1310, 70
# Item names as shown in the client; order = preference for the Himeko: Nova build (Firestorm + 2 Chainsaw).
DEFAULT_ITEM_PREFS = ("Счастливая звезда", "Перочинный нож", "Роликовые коньки", "Фотонная ячейка", "Пистолет мира")


def env_int(name: str, default: int) -> int:
    value = os.environ.get(name, "")
    if value and not value.lstrip("-").isdigit():
        sys.exit(f"{name} must be an integer, got {value!r}")
    return int(value) if value else default


def status(view: Image.Image | None = None) -> parse.BoardStatus:
    return parse.board_status(ocr.view_text(view or grab_view(), "ocr_board"))


def cmd_board() -> None:
    """Close the shop and any layer, print units/level/gold."""
    ensure_shop(False)
    view = grab_view()
    print(status(view))
    report(view)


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
        gold = ocr.gold(d.grab())
    return gold


def cmd_roll(max_refreshes: str, *names: str) -> None:
    """Buy every shop card matching NAMES, rerolling up to MAX times (2 gold each); stop at HSR_FLOOR gold (50)."""
    if not names:
        sys.exit("usage: hsr roll MAX NAME [NAME ...]")
    floor = env_int("HSR_FLOOR", ROLL_GOLD_FLOOR)
    ensure_shop(True)
    bought: list[str] = []
    blind_rolls = 0
    for roll in range(int(max_refreshes) + 1):
        img = d.grab()
        cards = print_shop(img)
        # With a full bench the cards are dimmed and their names stop reading; rerolling then wastes gold.
        blind_rolls = blind_rolls + 1 if sum(1 for name, _ in cards if not name) >= ROLL_BLIND_SLOTS else 0
        if blind_rolls >= ROLL_BLIND_LIMIT:
            print("shop names unreadable twice in a row (bench full?): sell or deploy units, then roll again")
            break
        hits = [i for i, (name, _) in enumerate(cards, 1) if ocr.matches(name, list(names))]
        if hits:
            d.run("; ".join(f"tap shop{i}; wait 0.7" for i in hits))
            bought += [cards[i - 1][0] for i in hits]
            img = d.grab()
        gold = read_gold(img)
        if roll == int(max_refreshes) or gold is None or gold - REFRESH_COST < floor:
            break
        d.run("tap refresh; wait 1.2")
    print("bought:", ", ".join(bought) or "nothing")
    report()


def cmd_buy(*slots: str) -> None:
    ensure_shop(True)
    d.run("; ".join(f"tap shop{s}; wait 0.7" for s in slots))
    report()


def cmd_refresh(times: str = "1") -> None:
    ensure_shop(True)
    d.run("; ".join("tap refresh; wait 1.2" for _ in range(int(times))))
    report()


def cmd_xp(times: str = "1") -> None:
    d.run("; ".join("tap buy_xp; wait 0.6" for _ in range(int(times))))
    report()


def cmd_level(target: str) -> None:
    """Buy XP until the level reaches TARGET or gold would drop below HSR_FLOOR (default 0)."""
    floor = env_int("HSR_FLOOR", 0)
    ensure_shop(False)
    current = status()
    for _ in range(LEVEL_MAX_BUYS):
        if current.level is None or current.gold is None:
            sys.exit(f"could not read level/gold: {current}")
        if current.level >= int(target) or current.gold - 4 < floor:
            break
        d.run("tap buy_xp; wait 0.8")
        current = status()
    print(current)


def drag_unit(move: str) -> None:
    if ":" not in move:
        sys.exit(f"move must look like SRC:DST, got {move!r}")
    ensure_shop(False)
    view = grab_view()
    src, dst = (slot(token, view) for token in move.split(":"))
    d.run(f"drag {src} {dst} 700; wait 0.9")
    dialog = state(grab_view())
    if dialog in SELECT_DIALOGS:
        print(f"{move}: {dialog} dialog opened")
        resolve_select_dialog(dialog)


def cmd_place(*moves: str) -> None:
    """Moves like b8:f1, f2:o1 or e1:f3; an occupied target swaps units, an item onto a unit equips it."""
    for move in moves:
        drag_unit(move)
    report()


def cmd_sell(*slots: str) -> None:
    for token in slots:
        ensure_shop(False)
        d.run(f"tap {slot(token)}; wait 1; tap sell_btn; wait 1")
    report()


def unit_info(token: str) -> parse.UnitInfo:
    ensure_shop(False)
    d.run(f"tap {slot(token)}; wait 1.2")
    info = parse.unit_panel(ocr.view_text(grab_view(), "ocr_panel"))
    close_layers()
    return info


def cmd_info(target: str) -> None:
    """Name, cost, position, bonds and roles of one unit (unit panel OCR)."""
    print(f"{target}: {unit_info(target)}")


def occupied(view: Image.Image, token: str) -> bool:
    x, y = slot_xy(token, view)
    crop = view.crop((x - SLOT_HALF, y - SLOT_HALF, x + SLOT_HALF, y + SLOT_HALF))
    return float(np.asarray(crop, dtype=np.int16).std()) > SLOT_OCCUPIED_STD


def slot_tokens(where: str, view: Image.Image) -> list[str]:
    groups = {"b": [f"b{i}" for i in range(1, 10)], "f": [f"f{i}" for i in range(1, 5)],
              "o": [f"o{i}" for i in range(1, offfield_slots(view) + 1)]}
    if where == "all":
        return groups["f"] + groups["o"] + groups["b"]
    if where not in groups:
        sys.exit("where must be b, f, o or all")
    return groups[where]


def cmd_units(where: str = "all") -> None:
    """Identify every occupied slot: f field, o off-field, b bench, or all (about 2 s per unit)."""
    ensure_shop(False)
    view = grab_view()
    for token in [t for t in slot_tokens(where, view) if occupied(view, t)]:
        print(f"{token}: {unit_info(token)}")


def find_orbs(view: Image.Image) -> list[tuple[float, float]]:
    """Crystal ore orbs: light grey or saturated blue blobs on the blue board."""
    x0, y0, _, _ = ORB_REGION
    a = np.asarray(view.crop(ORB_REGION), dtype=np.int16)[::ORB_STEP, ::ORB_STEP]
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mask = ((r > 130) & (g > 130)) | ((b > 225) & (g - r > 35))
    seen = np.zeros_like(mask)
    orbs = []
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
        if len(cells) >= ORB_MIN_CELLS:
            ys, xs = zip(*cells)
            orbs.append((x0 + np.mean(xs) * ORB_STEP, y0 + np.mean(ys) * ORB_STEP))
    return orbs


def open_orbs() -> int:
    """Press every orb for ORB_PRESS_MS: the game drops instant `input tap` events on orbs."""
    ensure_shop(False)
    pressed = 0
    for _ in range(ORB_PASSES):
        orbs = find_orbs(grab_view())
        if not orbs:
            break
        d.run("; ".join(f"hold {x:.0f},{y:.0f} {ORB_PRESS_MS}; wait {ORB_GAP_S}" for x, y in orbs))
        pressed += len(orbs)
    return pressed


def cmd_orbs() -> None:
    print(f"presses: {open_orbs()}")
    report()


def open_chests(prefs: tuple[str, ...]) -> int:
    """Open every «Открыть» item on the bench; a lucky token opens the expert dialog and stops here."""
    wanted = [ocr.normalize(p) for p in (prefs or DEFAULT_ITEM_PREFS)]
    opened = 0
    for _ in range(CHEST_MAX):
        ensure_shop(False)
        labels = [parse.center(r) for r in parse.find(ocr.view_text(grab_view()), "Открыть") if r[1] > CHEST_LABEL_MIN_Y]
        if not labels:
            break
        d.run(f"tap {labels[0][0]:.0f},{labels[0][1] - CHEST_LABEL_TO_CARD_DY:.0f}; wait 2")
        view = grab_view()
        current = state(view)
        if current == "expert":
            for i, texts in enumerate(parse.dialog_cards("expert", ocr.view_text(view)), 1):
                print(f"  {i}: {' | '.join(texts)}")
            sys.exit("lucky token opened «Приглашение эксперта»: choose with hsr expert N")
        if current != "chest":
            sys.exit(f"chest did not open: {current} {d.save_view(view, 'stuck')}")
        names = parse.chest_names(ocr.view_text(view))
        card = next((i for want in wanted for i, name in enumerate(names, 1) if want in ocr.normalize(name)), 1)
        print(f"chest: {names} -> {names[card - 1]}")
        d.run(f"tap {parse.CHEST_FIRST_X + (card - 1) * parse.CHEST_STEP_X:.0f},{CHEST_Y}; wait 1.5")
        opened += 1
    return opened


def cmd_chests(*prefs: str) -> None:
    """Open every bench chest; take the first item matching PREFS (substring), else the first card."""
    print(f"chests opened: {open_chests(prefs)}")
    report()


def item_slots(view: Image.Image) -> list[str]:
    """Occupied item slots, top to bottom: e1-e6 in the right column, then e7-e9 in the left one."""
    occupied_slots = []
    for name in [f"e{i}" for i in range(1, 10)]:
        x, y = d.resolve(name, d.load_points())
        if np.asarray(view.crop((x - 18, y - 18, x + 18, y + 18)), dtype=np.int16).std() > ITEM_SLOT_MIN_STD:
            occupied_slots.append(name)
    return occupied_slots


def list_items() -> list[tuple[str, str]]:
    ensure_shop(False)
    found = []
    for name in item_slots(grab_view()):
        d.run(f"tap {name}; wait 1")
        title = parse.item_title(ocr.view_text(grab_view(), "ocr_item"))
        d.back(0.8)
        if not title:
            break  # empty slot: the column is filled from the top, nothing below
        found.append((name, " / ".join(title[:2])))
    close_layers()
    return found


def cmd_items() -> None:
    """Name every item slot (tooltip OCR). Order changes after unequip or craft: rerun before crafting."""
    for name, title in list_items():
        print(f"{name}: {title}")


def item_slot_by_name(items: list[tuple[str, str]], wanted: str, skip: str | None = None) -> str:
    for name, title in items:
        if name != skip and ocr.normalize(wanted) in ocr.normalize(title):
            return name
    sys.exit(f"item not found: {wanted} (have: {', '.join(t.split(' / ')[0] for _, t in items)})")


def cmd_craft(src: str, dst: str) -> None:
    """Merge item SRC onto item DST. Slots (e1-e9) or item names; names are resolved with items first."""
    if not (src[:1] == "e" and src[1:].isdigit() and dst[:1] == "e" and dst[1:].isdigit()):
        items = list_items()
        src = src if src[1:].isdigit() else item_slot_by_name(items, src)
        dst = dst if dst[1:].isdigit() else item_slot_by_name(items, dst, skip=src)
        print(f"craft {src} -> {dst}")
    ensure_shop(False)
    _, target_y = d.resolve(dst, d.load_points())  # the ✓ button opens just below the target row
    d.run(f"drag {src} {dst} 700; wait 1; tap {CRAFT_OK_X},{target_y + CRAFT_OK_DY:.0f}; wait 1.5")
    report()


def cmd_equip(item: str, target: str) -> None:
    """Equip an item by slot (e1-e9) or by name onto a unit slot."""
    if not (item[:1] == "e" and item[1:].isdigit()):
        item = item_slot_by_name(list_items(), item)
    drag_unit(f"{item}:{target}")
    report()


def cmd_unequip(*slots: str) -> None:
    """Drag the dismantling wrench onto units: their items return to the item column, no dialog."""
    ensure_shop(False)
    view = grab_view()
    d.run("; ".join(f"drag wrench {slot(s, view)} 800; wait 1.2" for s in slots))
    report()


def cmd_prep(max_refreshes: str = "0", *names: str) -> None:
    """Routine start of a node: orbs, chests, optional roll for NAMES, then units/level/gold."""
    print(f"orbs: {open_orbs()} presses")
    print(f"chests opened: {open_chests(())}")
    if names:
        cmd_roll(max_refreshes, *names)
    ensure_shop(False)
    view = grab_view()
    print(status(view))
    report(view)


COMMANDS = {
    "board": cmd_board, "shop": cmd_shop, "roll": cmd_roll, "buy": cmd_buy, "refresh": cmd_refresh,
    "xp": cmd_xp, "level": cmd_level, "place": cmd_place, "sell": cmd_sell, "info": cmd_info,
    "units": cmd_units, "orbs": cmd_orbs, "chests": cmd_chests, "items": cmd_items, "craft": cmd_craft,
    "equip": cmd_equip, "unequip": cmd_unequip, "prep": cmd_prep,
}
