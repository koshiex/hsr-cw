"""Currency Wars («Валютные войны») commands built on top of the device layer."""
import os
import re
import sys
import time
from collections import deque

import numpy as np
from PIL import Image

import device as d
import ocr

BOARD_STATES = ("board", "shop")
SETTLED_STATES = ("board", "shop", "choice", "supply", "encounter", "companion", "festivities", "chest", "expert",
                  "stagemap", "preview", "invasion", "notfull")
FIGHT_TIMEOUT_S = 400
FIGHT_START_RETRIES = 3
FIGHT_START_TIMEOUT_S = 40
AUTO_MAX_TAPS = 4
ORB_REGION = (930, 240, 1210, 430)
ORB_STEP = 4
ORB_MIN_CELLS = 6
ORB_PRESS_MS = 120
ORB_GAP_S = 1.2
ORB_PASSES = 3
SELECT_DIALOGS = ("companion", "festivities")
SELECT_CENTER_X = 778
SELECT_STEP_X = 217
SELECT_CARD_Y = 230
CHEST_FIRST_X = 430
CHEST_STEP_X = 265
CHEST_Y = 200
CHEST_MAX = 8
CHEST_CARDS = 4
CHEST_LABEL_MIN_Y = 780
CHEST_LABEL_TO_CARD_DY = 40
CHEST_NAME_Y0 = 225
CHEST_NAME_Y1 = 285
CHEST_NAME_MIN_X = 300
# Item names as shown in the client; order = preference for the Himeko: Nova build (Firestorm + 2 Chainsaw).
DEFAULT_ITEM_PREFS = ("Счастливая звезда", "Перочинный нож", "Роликовые коньки", "Фотонная ячейка", "Пистолет мира")
REFRESH_COST = 2
PANEL_CLOSE_TRIES = 3
GOLD_READ_RETRIES = 3
OFFFIELD_CENTER_X = 700
OFFFIELD_STEP_X = 109.5
OFFFIELD_Y = 566
EXTRA_BOX = (995, 525, 1060, 610)  # where the 7th box sits; plain blue board when there are only 6
EXTRA_BOX_BLUE_MARGIN = 40
INFO_OCR_LINES = 10
RESULT_GOLD_MIN_X = 1150
RESULT_GOLD_MAX_Y = 80
CARD_COLUMNS = {
    "choice": (292, 700, 1106),
    "expert": (250, 495, 740, 985, 1230),
    "encounter": (433, 967),
    "chest": (430, 695, 958, 1222),
}
EXPERT_CARD_Y = 200
SUPPLY_CENTER_X = 700
SUPPLY_STEP_X = 270
SUPPLY_CARD_Y = 450
SUPPLY_ITEM_Y0 = 560
SUPPLY_ITEM_Y1 = 615
CARD_TEXT_Y0 = 140
CARD_TEXT_Y1 = 760
CARD_HALF_WIDTH = 190
CRAFT_OK_X = 1310
ITEM_SLOT_MIN_STD = 28
ITEM_TIP_MIN_X = 880  # the tooltip moves left when the item column has two rows
ITEM_TIP_Y0 = 115
ITEM_TIP_Y1 = 190
CRAFT_OK_DY = 70
ROLL_GOLD_FLOOR = 50
ROLL_BLIND_SLOTS = 3
ROLL_BLIND_LIMIT = 2
MISSION_TABS = 7
MISSION_TAB_X = 200
MISSION_TAB_Y0 = 150
MISSION_TAB_STEP = 98
MISSION_TEXT_X0 = 420
MISSION_TEXT_X1 = 900
CLAIM_BUTTON_MIN_X = 1150
CLAIM_MAX_TAPS = 10
MISSION_LIST_TOP = 100
MISSION_STATUSES = ("В процессе", "Получить", "Получено")
MISSION_PAGES = 2
MISSION_SCROLL_FROM = "880,780"
MISSION_SCROLL_TO = "880,200"


def is_battle(view: Image.Image) -> bool:
    return min(d.pixel(view, 1352, 42)) > 200


def is_auto_on(view: Image.Image) -> bool:
    r, g, b = d.pixel(view, 1255, 42)
    return r > 200 and g > 180 and b < 185 and r - b > 45


def state(view: Image.Image) -> str:
    """Dialogs are drawn over the board, so a matching dialog template wins over board/shop."""
    if is_battle(view):
        return "battle"
    matches = [name.split("@")[0] for score, name in d.match_templates(view) if score <= d.TEMPLATE_MAX_DIFF]
    dialogs = [name for name in matches if name not in BOARD_STATES]
    return (dialogs or matches or ["unknown"])[0]


def report(view: Image.Image | None = None, name: str = "s") -> str:
    view = view or d.to_view(d.grab())
    current = state(view)
    print(current, d.save_view(view, name))
    return current


def select_card_count() -> int:
    """Cards in a bond selection dialog = number of «Подробнее» buttons under them."""
    rows = ocr.view_text(d.to_view(d.grab()), "ocr_select")
    return max(1, sum(1 for *_, t in rows if "Подробнее" in t))


def close_layers() -> str:
    """Close unit panels and tooltips with BACK, one layer per press, and return the screen underneath.

    Taps are unsafe here: with a panel open, b8 lands on «Подробнее» and b9 on «Продать».
    """
    current = state(d.to_view(d.grab()))
    for _ in range(PANEL_CLOSE_TRIES):
        if current in BANNER_STATES:
            # The invasion banner can drop in a second after the board appears.
            d.tap(CONTINUE_ACTIONS[current], 2)
        elif current in SELECT_DIALOGS:
            # Bond dialogs pop up a moment after a deploy. Keep the current pick; with no pick yet
            # «Выбрать» is disabled, so take the first card.
            d.tap(f"{current}_pick", 1.5)
            if state(d.to_view(d.grab())) == current:
                count = select_card_count()
                print(f"{current} dialog: no pick yet, taking card 1 of {count}")
                x = SELECT_CENTER_X + (1 - (count + 1) / 2) * SELECT_STEP_X
                d.run(f"tap {x:.0f},{SELECT_CARD_Y}; wait 0.8; tap {current}_pick; wait 1.5")
            else:
                print(f"{current} dialog: kept the current pick")
        elif current in ("unitpanel", "unknown"):
            d.back()
        else:
            break
        current = state(d.to_view(d.grab()))
    return current


def ensure_shop(is_open: bool) -> None:
    for _ in range(3):
        current = close_layers()
        if current not in BOARD_STATES:
            sys.exit(f"not on the board screen: {current}")
        if (current == "shop") == is_open:
            return
        d.tap("shop", 1.3)
    sys.exit("could not toggle the shop")


def find_orbs(view: Image.Image) -> list[tuple[float, float]]:
    """Crystal ore orbs: light grey or saturated blue blobs on the blue board."""
    x0, y0, x1, y1 = ORB_REGION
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


def cmd_state() -> None:
    view = d.to_view(d.grab())
    print(state(view), " ".join(f"{name}={score:.0f}" for score, name in d.match_templates(view)[:3]))


def board_status(view: Image.Image) -> str:
    """Deployed/limit counter, level and gold from the board, e.g. "units 4/5 | Ур. 5 0/16 | gold 51"."""
    rows = ocr.view_text(view, "ocr_board")
    counter = next((re.search(r"(\d+)/(\d+)", t) for x, y, w, h, t in rows
                    if 600 < x < 800 and 190 < y < 270 and re.search(r"\d+/\d+", t)), None)
    units = "?"
    if counter:
        placed, limit = counter.groups()
        # The person icon left of the counter is read as an extra leading digit ("85/5").
        if int(placed) > int(limit) and len(placed) > 1:
            placed = placed[1:]
        units = f"{placed}/{limit}"
    level = " ".join(t for x, y, w, h, t in rows if x < 160 and 750 < y < 840)
    gold = [t for x, y, w, h, t in rows if 1290 < x < 1370 and 770 < y < 815 and t.isdigit()]
    return f"units {units} | {level or 'level ?'} | gold {gold[0] if gold else '?'}"


def cmd_board() -> None:
    ensure_shop(False)
    view = d.to_view(d.grab())
    print(board_status(view))
    report(view)


def print_shop(img: Image.Image) -> list[tuple[str, str]]:
    cards = ocr.shop_cards(img)
    print(f"gold {ocr.gold(img)} | " + " | ".join(f"{i}:{name or '-'}({cost or '?'})" for i, (name, cost) in enumerate(cards, 1)))
    return cards


def cmd_shop() -> None:
    ensure_shop(True)
    img = d.grab()
    print_shop(img)
    report(d.to_view(img))


def cmd_roll(max_refreshes: str, *names: str) -> None:
    """Buy every shop card matching NAMES, rerolling up to MAX times (2 gold each); stop at ROLL_GOLD_FLOOR.

    The floor keeps interest: set HSR_FLOOR=0 to spend everything.
    """
    floor = int(os.environ.get("HSR_FLOOR", ROLL_GOLD_FLOOR))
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
        gold = ocr.gold(img)
        for _ in range(GOLD_READ_RETRIES):
            # A star-up animation can cover the gold counter for a moment after a purchase.
            if gold is not None:
                break
            time.sleep(1)
            gold = ocr.gold(d.grab())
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


def offfield_slots(view: Image.Image) -> int:
    """6 off-field boxes normally; 7 when a bond unit such as Peppy takes an extra box on the right."""
    r, g, b = np.asarray(view.crop(EXTRA_BOX), dtype=np.int16).reshape(-1, 3).mean(axis=0)
    return 6 if b - r > EXTRA_BOX_BLUE_MARGIN else 7


def slot(token: str, view: Image.Image | None = None) -> str:
    """oN slots are centred in the row, so their x depends on the box count; other tokens pass through."""
    if not (token.startswith("o") and token[1:].isdigit()):
        return token
    count = offfield_slots(view or d.to_view(d.grab()))
    x = OFFFIELD_CENTER_X + (int(token[1:]) - (count + 1) / 2) * OFFFIELD_STEP_X
    return f"{x:.0f},{OFFFIELD_Y}"


def cmd_place(*moves: str) -> None:
    """Moves like b8:f1 or f2:o1; dropping on an occupied slot swaps units.

    Deploying an Express Cohort character reopens Himeko's companion dialog: the current pick is kept.
    """
    for move in moves:
        ensure_shop(False)
        view = d.to_view(d.grab())
        src, dst = (slot(t, view) for t in move.split(":"))
        d.run(f"drag {src} {dst} 700; wait 0.9")
        dialog = state(d.to_view(d.grab()))
        if dialog in SELECT_DIALOGS:
            print(f"{move}: {dialog} dialog opened, keeping the current pick")
            d.run(f"tap {dialog}_pick; wait 1.5")
    report()


def cmd_sell(*slots: str) -> None:
    for token in slots:
        ensure_shop(False)
        d.run(f"tap {slot(token)}; wait 1; tap sell_btn; wait 1")
    report()


def cmd_info(target: str) -> None:
    """Unit card crop plus its OCR text; the panel is closed with BACK afterwards."""
    ensure_shop(False)
    d.run(f"tap {slot(target)}; wait 1.2")
    img = d.grab()
    k = img.width / d.VIEW_W
    path = d.WORK / "info.png"
    img.crop(tuple(round(v * k) for v in (915, 118, 1355, 848))).save(path)
    print(" | ".join(t for *_, t in ocr.boxes(path)[:INFO_OCR_LINES]))
    close_layers()
    print(path)


def cmd_orbs() -> None:
    """Press every orb for ORB_PRESS_MS: the game drops instant `input tap` events on orbs.

    One batch per detection pass; a second pass catches orbs hidden behind opening animations.
    """
    ensure_shop(False)
    pressed = 0
    for _ in range(ORB_PASSES):
        orbs = find_orbs(d.to_view(d.grab()))
        if not orbs:
            break
        d.run("; ".join(f"hold {x:.0f},{y:.0f} {ORB_PRESS_MS}; wait {ORB_GAP_S}" for x, y in orbs))
        pressed += len(orbs)
    print(f"presses: {pressed}")
    report()


def settle_after(timeout: float = 20) -> None:
    view = d.wait_until(lambda v: state(v) in SETTLED_STATES, timeout)
    report(view)


def supply_centers(rows: list[tuple[int, int, int, int, str]]) -> list[float]:
    """Supply shows 4 or 5 centred cards; count them by the item-name row under the portraits."""
    xs = sorted(x for x, y, w, h, text in rows if SUPPLY_ITEM_Y0 < y < SUPPLY_ITEM_Y1)
    count = sum(1 for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > SUPPLY_STEP_X / 2)
    count = count or 4
    return [SUPPLY_CENTER_X + (i - (count + 1) / 2) * SUPPLY_STEP_X for i in range(1, count + 1)]


def cmd_read() -> None:
    """OCR the open choice/supply/encounter/chest dialog and print the text of each card, left to right."""
    view = d.to_view(d.grab())
    current = state(view)
    rows = ocr.view_text(view)
    centers = supply_centers(rows) if current == "supply" else CARD_COLUMNS.get(current)
    if not centers:
        sys.exit(f"no card dialog on screen: {current}")
    columns: list[list[str]] = [[] for _ in centers]
    for x, y, w, h, text in sorted(rows, key=lambda r: r[1]):
        if CARD_TEXT_Y0 < y < CARD_TEXT_Y1:
            nearest = min(range(len(centers)), key=lambda i: abs(centers[i] - (x + w / 2)))
            if abs(centers[nearest] - (x + w / 2)) < CARD_HALF_WIDTH:
                columns[nearest].append(text)
    print(current)
    for i, texts in enumerate(columns, 1):
        print(f"  {i}: {' | '.join(texts)}")


def cmd_pick(card: str) -> None:
    d.run(f"tap card{card}; wait 0.6; tap confirm; wait 2")
    settle_after()


def cmd_expert(card: str) -> None:
    """«Приглашение эксперта» (from a lucky token on the bench): one tap on card 1-5 adds that expert to the shop."""
    if state(d.to_view(d.grab())) != "expert":
        sys.exit("no expert dialog open: tap the token on the bench first")
    d.run(f"tap {CARD_COLUMNS['expert'][int(card) - 1]},{EXPERT_CARD_Y}; wait 2.5")
    report()


def cmd_supply(card: str) -> None:
    """«Этап снабжения»: take package N (character + item) of the 4 or 5 shown and confirm."""
    centers = supply_centers(ocr.view_text(d.to_view(d.grab())))
    d.run(f"tap {centers[int(card) - 1]:.0f},{SUPPLY_CARD_Y}; wait 0.6; tap supply_confirm; wait 2")
    settle_after()


def cmd_encounter(branch: str) -> None:
    """«Узел встреч»: 1 = easy branch (left), 2 = hard branch (right)."""
    d.run(f"tap encounter{branch}; wait 0.6; tap encounter_go; wait 2")
    settle_after()


def cmd_select(card: str | None = None, total: str = "1") -> None:
    """Bond dialogs with centred character cards and a «Выбрать» button.

    companion: Himeko: Nova «Выбрать компаньона», reopens whenever an Express Cohort character is deployed.
    festivities: «Планета празднеств», choose the superstar.
    No args keeps the current pick; N M picks card N of M.
    """
    current = state(d.to_view(d.grab()))
    if current not in SELECT_DIALOGS:
        sys.exit(f"no selection dialog open: {current}")
    if card:
        x = SELECT_CENTER_X + (int(card) - (int(total) + 1) / 2) * SELECT_STEP_X
        d.run(f"tap {x:.0f},{SELECT_CARD_Y}; wait 0.8")
    d.run(f"tap {current}_pick; wait 1.5")
    settle_after()


def cmd_chest(card: str) -> None:
    """Open the equipment chest on the bench (b1-b9 given) or answer an open chest dialog: card 1-4."""
    if state(d.to_view(d.grab())) != "chest":
        sys.exit("no chest dialog open: tap the chest slot first, e.g. hsr do \"tap b9; wait 2\"")
    x = CHEST_FIRST_X + (int(card) - 1) * CHEST_STEP_X
    d.run(f"tap {x:.0f},{CHEST_Y}; wait 1.5")
    report()


def cmd_chests(*prefs: str) -> None:
    """Open every «Открыть» chest on the bench; take the first item matching PREFS (substring), else card 1."""
    wanted = [ocr.normalize(p) for p in (prefs or DEFAULT_ITEM_PREFS)]
    opened = 0
    for _ in range(CHEST_MAX):
        ensure_shop(False)
        labels = [(x + w / 2, y + h / 2) for x, y, w, h, t in ocr.view_text(d.to_view(d.grab()))
                  if t == "Открыть" and y > CHEST_LABEL_MIN_Y]
        if not labels:
            break
        d.run(f"tap {labels[0][0]:.0f},{labels[0][1] - CHEST_LABEL_TO_CARD_DY:.0f}; wait 2")
        view = d.to_view(d.grab())
        if state(view) != "chest":
            sys.exit(f"chest did not open: {d.save_view(view, 'stuck')}")
        # Two-line names ("Броня массового / производства") belong to the card whose column holds their centre.
        names = [""] * CHEST_CARDS
        for x, y, w, h, t in sorted(ocr.view_text(view), key=lambda r: r[1]):
            if CHEST_NAME_Y0 < y < CHEST_NAME_Y1 and x > CHEST_NAME_MIN_X and "Подробнее" not in t:
                column = round((x + w / 2 - CHEST_FIRST_X) / CHEST_STEP_X)
                if 0 <= column < CHEST_CARDS:
                    names[column] = f"{names[column]} {t}".strip()
        card = next((i for want in wanted for i, t in enumerate(names, 1) if want in ocr.normalize(t)), 1)
        print(f"chest: {names} -> {names[card - 1]}")
        d.run(f"tap {CHEST_FIRST_X + (card - 1) * CHEST_STEP_X:.0f},{CHEST_Y}; wait 1.5")
        opened += 1
    print(f"chests opened: {opened}")
    report()


def item_slots(view: Image.Image) -> list[str]:
    """Occupied item slots, top to bottom: e1-e6 in the right column, then e7-e9 in the left one."""
    occupied = []
    for name in [f"e{i}" for i in range(1, 10)]:
        x, y = d.resolve(name, d.load_points())
        if np.asarray(view.crop((x - 18, y - 18, x + 18, y + 18)), dtype=np.int16).std() > ITEM_SLOT_MIN_STD:
            occupied.append(name)
    return occupied


def cmd_items() -> None:
    """Name every item in the item column (tooltip OCR). Order changes after unequip or craft: rerun before crafting."""
    ensure_shop(False)
    for name in item_slots(d.to_view(d.grab())):
        d.run(f"tap {name}; wait 1")
        rows = ocr.view_text(d.to_view(d.grab()), "ocr_item")
        title = [t for x, y, w, h, t in rows
                 if x > ITEM_TIP_MIN_X and ITEM_TIP_Y0 < y < ITEM_TIP_Y1 and any(c.isalpha() for c in t)]
        if not title:
            break  # empty slot: the column is filled from the top, nothing below
        print(f"{name}: {' / '.join(title[:2])}")
        d.back(0.8)
    close_layers()


def cmd_craft(src: str, dst: str) -> None:
    """Drag item SRC onto item DST (e1-e6) and confirm the synthesis dialog."""
    ensure_shop(False)
    # The confirm dialog opens just below the target item, so the ✓ button follows the target row.
    _, target_y = d.resolve(dst, d.load_points())
    d.run(f"drag {src} {dst} 700; wait 1; tap {CRAFT_OK_X},{target_y + CRAFT_OK_DY:.0f}; wait 1.5")
    report()


def cmd_unequip(*slots: str) -> None:
    """Drag the dismantling wrench onto units: their items return to the item column, no dialog."""
    ensure_shop(False)
    view = d.to_view(d.grab())
    d.run("; ".join(f"drag wrench {slot(s, view)} 800; wait 1.2" for s in slots))
    report()


CONTINUE_ACTIONS = {"result": "result_continue", "stagemap": "tap_continue", "preview": "preview_next",
                    "invasion": "invasion_continue", "final": "result_continue"}
BANNER_STATES = ("stagemap", "preview", "invasion")


def cmd_cont() -> None:
    current = state(d.to_view(d.grab()))
    if current not in CONTINUE_ACTIONS:
        sys.exit(f"nothing to continue on screen: {current}")
    d.tap(CONTINUE_ACTIONS[current], 2)
    skip_banners()


def skip_banners() -> None:
    """Tap through stage map, opponent preview and invasion banners: they never need a decision."""
    for _ in range(len(BANNER_STATES) + 1):
        view = d.wait_until(lambda v: state(v) in SETTLED_STATES, 20)
        current = state(view) if view else "unknown"
        if current not in BANNER_STATES:
            report(view)
            return
        d.tap(CONTINUE_ACTIONS[current], 2)
    report()


def result_summary(view: Image.Image) -> str:
    """One line from the «Испытание завершено» screen: node, streak, team HP and gold after the fight."""
    rows = ocr.view_text(view, "ocr_result")
    text = " ".join(t for *_, t in rows)
    node = re.search(r"\b(\d-\d)\b", text)
    streak = re.search(r"[×x]\s?(\d+)", text)
    hp = re.search(r"НР команды\s*(\d+)", text.replace("HP", "НР"))
    gold = [t for x, y, w, h, t in rows if x > RESULT_GOLD_MIN_X and y < RESULT_GOLD_MAX_Y and t.isdigit()]
    return (f"node {node.group(1) if node else '?'} streak x{streak.group(1) if streak else '?'} "
            f"HP {hp.group(1) if hp else '?'} gold {gold[0] if gold else '?'}")


def cmd_fight() -> None:
    """Start the fight (or attach to a running one), keep auto-battle on, wait for the result and continue."""
    if state(d.to_view(d.grab())) != "battle":
        ensure_shop(False)
        d.tap("to_battle", 4)
    auto_taps, auto_off_seen = 0, 0
    start_retries = FIGHT_START_RETRIES
    started = False
    start_deadline = time.monotonic() + FIGHT_START_TIMEOUT_S
    deadline = time.monotonic() + FIGHT_TIMEOUT_S
    while time.monotonic() < deadline:
        view = d.to_view(d.grab())
        current = state(view)
        # Ultimate cutscenes hide the pause icon, so an unknown screen counts as "started"; known dialogs do not.
        started = started or current not in SETTLED_STATES
        if not started and time.monotonic() > start_deadline:
            sys.exit(f"fight did not start, screen: {current} {d.save_view(view, 'stuck')}")
        if current == "notfull":
            # «Вы не достигли лимита персонажей»: an empty slot is almost always a mistake.
            if os.environ.get("HSR_FORCE"):
                d.tap("notfull_confirm", 3)
                continue
            d.tap("notfull_cancel", 1.5)
            sys.exit("board is not full: deploy more units, or rerun with HSR_FORCE=1")
        if current in BOARD_STATES and start_retries > 0:
            # The first tap is lost when it lands on the «Этап подготовки» banner animation.
            start_retries -= 1
            d.tap("to_battle", 4)
        elif current == "battle" and not is_auto_on(view):
            # The icon is dim during intros: toggle only after two "off" reads in a row, and retry if it stays off.
            auto_off_seen += 1
            if auto_off_seen >= 2 and auto_taps < AUTO_MAX_TAPS:
                d.tap("battle_auto", 1)
                auto_taps += 1
                auto_off_seen = 0
        elif current == "battle":
            auto_off_seen = 0
        elif current == "final":
            report(view, "final")
            print("run complete: final boss defeated")
            return
        elif current == "result":
            d.save_view(view, "result")
            print("result:", result_summary(view))
            d.tap("result_continue", 2)
            skip_banners()
            return
        time.sleep(3)
    sys.exit("fight timeout")


def cmd_finish() -> None:
    """After the final boss: tap through result, rank progress, rank-up, summary and stats screens to the menu.

    Prints the grade and rank line from the rank progress screen («SSS», «Повышение ранга +3 Кобальтовое серебро 4»).
    """
    actions = {"final": "result_continue", "rankprogress": "summary_next", "rankup": "rankup_next",
               "summary": "summary_next", "stats": "stats_exit"}
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        view = d.to_view(d.grab())
        current = state(view)
        if current == "menu":
            report(view)
            return
        if current == "rankprogress":
            texts = [t for *_, t in ocr.view_text(view, "ocr_rank")]
            print("rank:", " ".join(t for t in texts if t.startswith(("S", "A", "B", "Повышение", "•", "НР"))))
        if current in ("rankprogress", "summary", "stats"):
            d.save_view(view, current)
        if current in actions:
            d.tap(actions[current], 3)
        else:
            time.sleep(2)
    sys.exit("finish timeout")


def to_menu(timeout: float = 30) -> None:
    """Back out of mission and collection screens to the Currency Wars menu."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = state(d.to_view(d.grab()))
        if current == "menu":
            return
        d.tap("loot_close" if current == "loot" else "menu_back", 2)
    sys.exit("could not return to the menu")


def claim_visible() -> int:
    """Tap every «Получить» button on the open missions tab; one tap can claim several rows."""
    claimed = 0
    for _ in range(CLAIM_MAX_TAPS):
        buttons = [(x + w / 2, y + h / 2) for x, y, w, h, text in ocr.view_text(d.to_view(d.grab()))
                   if text == "Получить" and x > CLAIM_BUTTON_MIN_X]
        if not buttons:
            break
        d.run(f"tap {buttons[0][0]:.0f},{buttons[0][1]:.0f}; wait 2")
        if state(d.to_view(d.grab())) == "loot":
            d.save_view(d.to_view(d.grab()), f"loot{claimed}")
            d.tap("loot_close", 1.5)
        claimed += 1
    return claimed


def cmd_promo() -> None:
    """Claim every reached «Уровень продвижения» reward: one tap on the first ready reward claims them all."""
    to_menu()
    d.tap("menu_promo", 2.5)
    d.tap("promo_first", 2)
    if state(d.to_view(d.grab())) == "loot":
        d.save_view(d.to_view(d.grab()), "loot_promo")
        print("promotion rewards claimed: /tmp/claude-501/hsr/loot_promo.png")
        d.tap("loot_close", 1.5)
    else:
        print("no promotion rewards to claim")
    to_menu()


def cmd_claim() -> None:
    """Claim all finished «Ожидаемый доход» missions on every tab, then return to the menu."""
    to_menu()
    d.tap("menu_missions", 2.5)
    total = 0
    for tab in range(MISSION_TABS):
        d.run(f"tap {MISSION_TAB_X},{MISSION_TAB_Y0 + tab * MISSION_TAB_STEP}; wait 1.5")
        total += claim_visible()
    print(f"claim taps: {total} (rewards: /tmp/claude-501/hsr/loot*.png)")
    to_menu()


def mission_rows(view: Image.Image) -> list[tuple[str, str]]:
    """(status, text) per mission card: text lines go to the status label nearest by height."""
    rows = [r for r in ocr.view_text(view) if r[1] > MISSION_LIST_TOP]
    statuses = [(y + h / 2, text) for x, y, w, h, text in rows if x > CLAIM_BUTTON_MIN_X and text in MISSION_STATUSES]
    cards: dict[float, list[str]] = {y: [] for y, _ in statuses}
    for x, y, w, h, text in sorted(rows, key=lambda r: r[1]):
        if statuses and MISSION_TEXT_X0 < x < MISSION_TEXT_X1:
            nearest = min(statuses, key=lambda st: abs(st[0] - (y + h / 2)))[0]
            cards[nearest].append(text)
    return [(status, " ".join(cards[y])) for y, status in statuses]


def cmd_missions() -> None:
    """Print missions per tab (OCR): [+] ready to claim, [ ] in progress. Scrolls each list once."""
    to_menu()
    d.tap("menu_missions", 2.5)
    for tab in range(MISSION_TABS):
        d.run(f"tap {MISSION_TAB_X},{MISSION_TAB_Y0 + tab * MISSION_TAB_STEP}; wait 1.5")
        view = d.to_view(d.grab())
        title = " ".join(t for x, y, w, h, t in ocr.view_text(view, "ocr_tab")
                         if x < MISSION_TEXT_X0 and abs(y + h / 2 - (MISSION_TAB_Y0 + tab * MISSION_TAB_STEP)) < 45)
        seen: dict[str, str] = {}
        for page in range(MISSION_PAGES):
            for status, text in mission_rows(view):
                seen.setdefault(text, status)
            if page + 1 < MISSION_PAGES:
                d.run(f"drag {MISSION_SCROLL_FROM} {MISSION_SCROLL_TO} 600; wait 1.2")
                view = d.to_view(d.grab())
        print(f"== {title}")
        for text, status in seen.items():
            print(f"  {'[+]' if status == 'Получить' else '[ ]'} {text}")
    to_menu()


def cmd_start() -> None:
    """From the Currency Wars menu to the first decision of a Standard run."""
    actions = {"menu": "menu_launch", "mode": "mode_standard_go", "difficulty": "difficulty_start", "resume": "resume_continue",
               "preview": "preview_next", "stagemap": "tap_continue"}
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        view = d.to_view(d.grab())
        current = state(view)
        if current in ("choice", *BOARD_STATES):
            report(view)
            return
        if current in actions:
            d.tap(actions[current], 2.5)
        else:
            time.sleep(2)
    sys.exit("start timeout")


COMMANDS = {
    "state": cmd_state, "board": cmd_board, "shop": cmd_shop, "roll": cmd_roll, "buy": cmd_buy, "refresh": cmd_refresh,
    "xp": cmd_xp, "place": cmd_place, "sell": cmd_sell, "info": cmd_info, "orbs": cmd_orbs,
    "read": cmd_read, "pick": cmd_pick, "expert": cmd_expert, "supply": cmd_supply, "encounter": cmd_encounter,
    "select": cmd_select, "chest": cmd_chest, "chests": cmd_chests, "craft": cmd_craft, "items": cmd_items, "unequip": cmd_unequip, "cont": cmd_cont, "fight": cmd_fight, "finish": cmd_finish, "claim": cmd_claim, "promo": cmd_promo, "missions": cmd_missions, "start": cmd_start,
}
