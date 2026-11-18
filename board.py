"""Preparation-phase commands: board readout, shop, units, items, orbs and chests."""
import dataclasses
import hashlib
import json
import os
import re
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

import device as d
import ocr
import parse
import roster_cache
from screen import (game_shop_cards, game_text, SELECT_DIALOGS, TWO_CARD_DIALOGS, close_layers, ensure_shop, grab_view, offfield_slots, report,
                    resolve_select_dialog, safe_affix_text, slot, slot_xy, state, wait_known)

GOLD_FLOOR = 50  # maximum interest, the default reserve for automatic rerolls and XP
MAX_LEVEL = 10
ROLL_BLIND_SLOTS = 3
SHOP_REVIEW_BOX = (155, 42, 1375, 304)  # five shop cards, without the account HUD
BOND_FLASH_S = 2.0
GOLD_READ_RETRIES = 3
LEVEL_MAX_BUYS = 30
LEVEL_CONFIRM_S = 1.0
STATUS_RETRIES = 3
ORB_REGION = (925, 184, 1215, 440)  # below the expandable row of consumables
ORB_STEP = 4
ORB_MIN_CELLS = 6
ORB_PRESS_MS = 120
ORB_GAP_S = 0.8
ORB_MAX_PRESSES = 40
BENCH_SLOTS = 9
ITEM_SLOTS = 18  # three columns of six: right e1-e6, middle e7-e12, left e13-e18
ORB_TILE_HALF = 40
ORB_MERGE_PX = 22
ORB_CONSUMABLES_X, ORB_CONSUMABLES_Y = 1075, 260  # consumables row and the tracked-synthesis hint
ORB_SAME_SPOT_PX = 30  # an orb still there after two presses on its spot does not open (grey ones drift and split)
SLOT_HALF = 28
PORTRAIT_MATCH_LIMIT = 25  # artwork differences across bench and deployed rows
PORTRAIT_SWAP_MARGIN = 6
SLOT_OCCUPIED_STD = 45  # empty bench ~6, empty field/off-field box ~33, any portrait > 50
STAR_BAND = (-27, 18, 28, 49)
STAR_ROWS = {"f": (29, 40), "o": (23, 36), "b": (33, 43)}
POSITION_ICON = (12, -63, 55, -3)  # complete two-square badge and its black background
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


def gold_floor(default: int = GOLD_FLOOR) -> int:
    value = os.environ.get("HSR_FLOOR", "")
    return d.to_int(value, "HSR_FLOOR", 0, 999) if value else default


def affix_path() -> Path:
    device_id = hashlib.sha256((d.serial() or "").encode()).hexdigest()[:16]
    return d.work_path(f"affixes-{device_id}.jsonl")


def reset_affixes() -> None:
    """Discard observations for the previous match only when a new match starts."""
    affix_path().unlink(missing_ok=True)
    import run_history
    run_history.record("start", "new run")


def saved_affixes() -> list[str]:
    path = affix_path()
    if not path.is_file():
        return []
    texts = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            text = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(text, str):
            text = safe_affix_text(text)
            if text and text not in texts:
                texts.append(text)
    return texts


def record_affixes(text: str) -> None:
    """Keep complete OCR text of the match's opponent previews for later shop decisions."""
    text = safe_affix_text(text)
    if text and text not in saved_affixes():
        with affix_path().open("a", encoding="utf-8") as file:
            file.write(json.dumps(text, ensure_ascii=False) + "\n")


def growing_pains(texts: list[str]) -> bool:
    for text in texts:
        normalized = " ".join(text.lower().replace("ё", "е").split())
        if ("growing pains" in normalized or re.search(r"(?:трудност|болезн|издержк)\w* роста", normalized)
                or ("опыт" in normalized and "монет" in normalized and "8" in normalized
                    and ("покупк" in normalized or "покупа" in normalized))):
            return True
    return False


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


def star_rank(mask: np.ndarray, row: str) -> int | None:
    # Each centered row has one to three diamond-shaped glyphs, 14px apart.
    left, top = STAR_BAND[:2]
    y_min, y_max = STAR_ROWS[row]
    centers = []
    for points in components(mask, 9):
        ys, xs = zip(*points)
        width, height = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        x, y = left + (max(xs) + min(xs)) / 2, top + (max(ys) + min(ys)) / 2
        if (5 <= width <= 15 and 4 <= height <= 15 and len(points) < width * height * .92
                and abs(x) <= 19 and y_min <= y <= y_max):
            centers.append((x, y))
    count = len(centers)
    if not 1 <= count <= 3:
        return None
    centers.sort()
    ys = [y for _, y in centers]
    if max(ys) - min(ys) <= 2.5 and all(
            abs(x - 14 * (i - (count - 1) / 2)) <= 4 for i, (x, _) in enumerate(centers)):
        return count
    return None


def stars(view: Image.Image, token: str) -> int | None:
    x, y = slot_xy(token, view)
    dx0, dy0, dx1, dy1 = STAR_BAND
    a = np.asarray(view.crop((int(x + dx0), int(y + dy0), int(x + dx1), int(y + dy1))), dtype=np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    gold = (r > 225) & (g > 195) & (b > 130) & (r - b > 20)
    blue = (r > 160) & (g > 213) & (b > 232) & (b - r > 8)
    ranks = {star_rank(glyphs, token[0]) for glyphs in (gold, blue)} - {None}
    return ranks.pop() if len(ranks) == 1 else None


def misplaced(view: Image.Image, token: str) -> bool:
    if token[:1] not in ('f', 'o'):
        return False
    x, y = slot_xy(token, view)
    dx0, dy0, dx1, dy1 = POSITION_ICON
    a = np.asarray(view.crop((int(x + dx0), int(y + dy0), int(x + dx1), int(y + dy1))), dtype=np.int16)
    r, g, b = a.transpose(2, 0, 1)
    pink = (r > 165) & (r - np.maximum(g, b) > 75) & (np.abs(g - b) < 32)
    if pink.sum() < 12:
        return False
    for blob in components(pink, 12):
        ys, xs = zip(*blob)
        width, height = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        if not (4 <= width <= 10 and 4 <= height <= 10 and len(blob) >= 0.55 * width * height):
            continue
        cx, cy = round((min(xs) + max(xs)) / 2), round((min(ys) + max(ys)) / 2)
        if not (10 <= cx < a.shape[1] - 10 and 13 <= cy < a.shape[0] - 13):
            continue
        # Hair can contain pink squares. The real indicator has black sides and a hollow second square.
        if any(np.median(a[cy - 2:cy + 3, cx + dx - 1:cx + dx + 2].max(axis=2)) > 60 for dx in (-8, 8)):
            continue
        other_y = cy + (9 if token[0] == 'o' else -9)
        other = a[other_y - 4:other_y + 5, cx - 4:cx + 5].min(axis=2)
        if np.median(other[3:6, 3:6]) < 55 and (other > 100).sum() >= 10:
            import roster_cache
            position = roster_cache.cached_position(roster_cache.portrait_key(view, token))
            allowed = 'наполе' if token[0] == 'f' else 'внеполя'
            return not (position and allowed in ocr.normalize(position))
    return False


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
                cells.append(f"{token}:{count or '?'}★{'!' if misplaced(view, token) else ''}")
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
    rows = game_text(view, "ocr_board")
    status = full_status(view, rows)
    streak = ocr.small_numbers([view.crop(STREAK_BOX)], "ocr_streak")[0] or "?"
    orbs = len(find_orbs(view))
    items = len(item_slots(view))
    lines = [f"{status} | streak {streak}" + (f" | ORE ORBS {orbs}: hsr orbs" if orbs else "")
             + (f" | ITEMS {items} unequipped: hsr items, craft, equip" if items else ""), slots_line(view, rows)]
    bonds = [bond_line(view, b) for b in parse.bond_rows(rows)]
    from screen import launch_button
    if launch_button(view, rows) == "lead":
        lines.append("fight blocked: выберите протагониста — hsr lead-open")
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
    return full_status(view, game_text(view, "ocr_board"))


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
    cards = game_shop_cards(img)
    print(f"gold {ocr.gold(img)} | " + " | ".join(f"{i}:{name or '-'}({cost or '?'})"
                                                  for i, (name, cost) in enumerate(cards, 1)))
    return cards


def cmd_shop() -> None:
    ensure_shop(True)
    img = d.grab()
    print_shop(img)
    report(d.to_view(img))


def show_shop_review(targets=None):
    import run_history
    ensure_shop(True)
    image = d.grab(fresh=True)
    view = d.to_view(image)
    if state(view) != 'shop':
        sys.exit('Текущий магазин не подтверждён. Повторите hsr shop-review.')
    review = run_history.current_shop_review()  # opening the shop can confirm a new match
    print_shop(image)  # also checks for an Android notification before retaining the crop
    history = run_history.path()
    snapshot = history.with_suffix('.shop.png')
    view.crop(SHOP_REVIEW_BOX).save(snapshot)
    print(f'Карты магазина · {snapshot}')
    print(f'Цели покупки · {", ".join(review.targets if targets is None else targets) or "не заданы"}')
    if review.result:
        print(f'Последний бой · {review.result}')
        damage = history.with_suffix('.damage.png')
        if damage.is_file():
            print(f'Портреты и урон · {damage}')
    if review.pending:
        print('Купить из этого ряда можно через hsr buy N [N ...] или hsr roll 0 ИМЯ [ИМЯ ...].')
    return review


def require_shop_review(targets=None, *, allow_purchases=False) -> None:
    import run_history
    if run_history.current_shop_review().pending:
        review = show_shop_review(targets)
        if review.pending and not allow_purchases:
            sys.exit('После осмотра выполните hsr shop-review --accept для следующего обновления или боя.')


def cmd_shop_review(option: str = '') -> None:
    import run_history
    if option not in ('', '--accept'):
        sys.exit('usage: hsr shop-review [--accept]')
    review = show_shop_review()
    if review.pending and option == '--accept':
        run_history.accept_shop_review(review.pending)
        print('Осмотр учтён. Можно обновить магазин или начать бой.')
    elif review.pending:
        print('Для продолжения выполните hsr shop-review --accept.')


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
    bought = []
    gold = read_gold(d.grab())
    for index in slots:
        name, cost = cards[index - 1]
        if not name and not cost:
            print(f"shop slot {index} is empty or unreadable")
            return bought, gold, True
        d.run(f"tap shop{index}; wait 0.7")
        img = d.grab()
        if state(d.to_view(img)) != "shop":
            print(f"shop closed during purchase of slot {index}: inspect hsr look")
            return bought, None, True
        after = game_shop_cards(img)
        remaining = read_gold(img)
        others = [j for j in range(len(cards)) if j != index - 1 and cards[j][0]]
        visible = [j for j in others if after[j][0]]
        dimmed = len(visible) != len(others)
        same_row = all(ocr.matches(after[j][0], [cards[j][0]]) for j in visible)
        target_empty = not any(after[index - 1])
        # A reroll can cost exactly as much as a card. Check the target and every legible
        # neighbour before assigning the payment. A wholly dimmed row has no independent evidence.
        paid = (bool(visible) or not others) and bool(bought_by_gold([index], cards, gold, remaining))
        free_card = bool(re.fullmatch(r"\D*0\D*", cost))
        slot_receipt = (bool(name and others) and not dimmed
                        and (free_card or gold is None or remaining is None or remaining < gold))
        if target_empty and same_row and (paid or slot_receipt):
            bought.append(name or f"slot {index}")
        else:
            balance = f" (gold {gold} → {remaining})" if gold is not None and remaining is not None else ""
            print(f"purchase of slot {index} unconfirmed{balance}: inspect the shop and bench")
            return bought, remaining, True
        if dimmed:
            print("shop dimmed after purchase: check the bench")
            return bought, remaining, True
        cards, gold = after, remaining
    return bought, gold, False


def bought_by_gold(slots: list[int], cards: list[tuple[str, str]], before: int | None, after: int | None) -> list[str]:
    """A purchase receipt needs a known price and an exact payment for the known slots."""
    if before is None or after is None:
        return []
    spent, bought = before - after, []
    for i in slots:
        digits = re.sub(r"\D", "", cards[i - 1][1])
        if not digits:
            break
        cost = int(digits)
        if cost <= 0 or spent < cost:
            break
        spent -= cost
        bought.append(cards[i - 1][0])
    return bought if spent == 0 else []


def refresh_shop(img: Image.Image, cards: list[tuple[str, str]], floor: int) -> bool:
    """Perform one affordable refresh and verify it before another input."""
    price = ocr.refresh_price(img)
    if price is None:
        sys.exit("refresh price unreadable: inspect the shop")
    before = read_gold(img)
    if price and before is None:
        sys.exit("gold unreadable before a paid refresh")
    if price and before - price < floor:
        print(f"refresh costs {price}, gold {before}, floor {floor}")
        return False
    d.run("tap refresh; wait 1.2")
    after_img = d.grab()
    if state(d.to_view(after_img)) != "shop":
        sys.exit("shop closed after refresh: inspect hsr look before continuing")
    after = read_gold(after_img)
    if price and after is None:
        sys.exit("gold unreadable after a paid refresh: check the result before retrying")
    if before is not None and after is not None:
        spent = before - after
        if spent > price:
            sys.exit(f"refresh cost changed: displayed {price}, spent {spent}, gold {after}")
        if price and spent == price:
            return True
    new_cards = game_shop_cards(after_img)
    if any(name for name, _ in new_cards) and new_cards != cards:
        return True
    if price == 0 and ocr.free_refreshes(img) > ocr.free_refreshes(after_img):
        return True
    sys.exit("refresh unconfirmed: gold, cards and free refreshes show no change")


def purchase_summary(bought: list[str], unconfirmed: bool) -> str:
    if unconfirmed:
        return ", ".join(bought + ["unconfirmed"])
    return ", ".join(bought) or "nothing"


def cmd_roll(max_refreshes: str, *names: str, brief: bool = False) -> None:
    """Buy cards matching NAMES, reroll up to MAX times at the displayed price.

    Matching cards are always bought; a paid reroll happens only while gold stays at HSR_FLOOR or above
    (default 50). Free rerolls («↻ N» on the shop button) are always used.
    """
    rolls = d.to_int(max_refreshes, "MAX", 0, 100)
    wanted = wanted_names(names, "card")
    floor = gold_floor()
    require_shop_review(wanted, allow_purchases=rolls == 0)
    ensure_shop(True)
    bought: list[str] = []
    unconfirmed = False
    for roll in range(rolls + 1):
        img = d.grab()
        cards = game_shop_cards(img) if brief else print_shop(img)
        if sum(not name for name, _ in cards) >= ROLL_BLIND_SLOTS:
            # Get a second observation of this row before paying for another.
            img = d.grab(fresh=True)
            cards = game_shop_cards(img)
        unreadable = sum(not name for name, _ in cards) >= ROLL_BLIND_SLOTS
        hits = [i for i, (name, _) in enumerate(cards, 1) if ocr.matches(name, wanted)]
        if hits:
            got, _, blocked = buy_cards(hits, cards)
            bought += got
            if blocked:
                unconfirmed = len(got) < len(hits)
                break
        if roll == rolls:
            break
        if unreadable:
            print("shop names unreadable twice (bench full?): inspect the shop and bench")
            break
        if hits:
            img = d.grab()
            cards = game_shop_cards(img)
        if not refresh_shop(img, cards, floor):
            break
    print("bought:", purchase_summary(bought, unconfirmed))
    if not brief:
        report()


def cmd_buy(*slots: str) -> None:
    """Buy shop cards by slot 1-5 and check that each purchase happened."""
    picks = [d.to_int(s, "slot", 1, 5) for s in slots]
    if not picks:
        sys.exit("usage: hsr buy N [N ...]")
    ensure_shop(True)
    got, gold, blocked = buy_cards(picks, game_shop_cards(d.grab()))
    print(f"bought: {purchase_summary(got, blocked and len(got) < len(picks))} | gold {gold}")
    report()


def cmd_refresh(times: str = "1") -> None:
    requested = d.to_int(times, "TIMES", 1, 50)
    floor = gold_floor(default=0)
    require_shop_review()
    ensure_shop(True)
    for _ in range(requested):
        img = d.grab()
        if not refresh_shop(img, game_shop_cards(img), floor):
            break
    print_shop(d.grab())
    report()


def cmd_xp(times: str = "1") -> None:
    """Buy XP TIMES times, never below HSR_FLOOR gold (default 50)."""
    buy_experience(d.to_int(times, "TIMES", 1, 30), MAX_LEVEL)


def cmd_level(target: str) -> None:
    """Buy XP until the level reaches TARGET or gold would drop below HSR_FLOOR (default 50)."""
    buy_experience(LEVEL_MAX_BUYS, d.to_int(target, "level", 1, MAX_LEVEL))


def xp_state() -> tuple[Image.Image, parse.BoardStatus]:
    for attempt in range(STATUS_RETRIES + 1):
        view = grab_view(fresh=True)
        if state(view) != "board":
            if attempt < STATUS_RETRIES:
                time.sleep(0.4)
                continue
            sys.exit("experience purchase interrupted: inspect hsr look")
        current = status(view)
        if current.level is not None and current.gold is not None:
            return view, current
        if attempt < STATUS_RETRIES:
            time.sleep(1)
    sys.exit(f"could not read level/gold: {current}")


def buy_experience(max_buys: int, goal: int) -> None:
    floor = gold_floor()
    ensure_shop(False)
    has_surcharge = growing_pains(saved_affixes())
    observed_extra = None
    view, current = xp_state()
    for _ in range(max_buys):
        if current.level >= goal:
            time.sleep(LEVEL_CONFIRM_S)
            view, current = xp_state()
            if current.level >= goal:
                break
        price = ocr.xp_price(view)
        if price is None:
            sys.exit("XP price unreadable: inspect the experience button")
        # Growing Pains charges an additional coin per purchase at level 8+. An incomplete preview
        # cannot rule this out, so leave room for one coin until a purchase reveals the effective price.
        extra = int(current.level >= 8 and observed_extra != 0)
        if price + extra > 0 and current.gold - price - extra < floor:
            reason = "Growing Pains" if has_surcharge else "possible level 8+ surcharge"
            surcharge = f" + {extra} ({reason})" if extra else ""
            print(f"XP costs {price}{surcharge}, gold {current.gold}, floor {floor}")
            break
        d.run("tap buy_xp; wait 0.8")
        view, after = xp_state()
        for attempt in range(STATUS_RETRIES + 1):
            progress = after.level > current.level or (current.xp is not None and after.xp is not None
                                                       and current.xp != after.xp)
            if progress or (after.gold < current.gold and (current.xp is None or after.xp is None)):
                break
            if attempt < STATUS_RETRIES:
                time.sleep(0.4)
                view, after = xp_state()
        else:
            sys.exit("XP purchase unconfirmed: inspect gold and XP before retrying")
        spent = current.gold - after.gold
        if spent > price + extra or (spent > 0 and after.gold < floor):
            sys.exit(f"XP price changed: displayed {price}, spent {spent}, gold {after.gold}")
        if current.level >= 8 and spent in (price, price + 1):
            observed_extra = spent - price
        current = after
    print(current)
    report()


# Units.

def coordinate_slot(token: str, candidates: list[str], view: Image.Image) -> str:
    x, y = d.resolve(token, {})
    for candidate in candidates:
        cx, cy = slot_xy(candidate, view)
        if abs(cx - x) <= SLOT_HALF and abs(cy - y) <= SLOT_HALF:
            return candidate
    return token


def hero_matches(before: Image.Image, source: str, after: Image.Image, target: str) -> bool:
    """Compare the same artwork in row-specific crops. Readable stars must agree."""
    from readiness import distance, portrait
    if not occupied(before, source) or not occupied(after, target):
        return False
    old_rank, new_rank = stars(before, source), stars(after, target)
    if old_rank and new_rank and old_rank != new_rank:
        return False
    return distance(portrait(before, source), portrait(after, target)) < PORTRAIT_MATCH_LIMIT


def unit_move_visible(before: Image.Image, after: Image.Image, source: str, target: str) -> bool:
    from readiness import distance, portrait
    available = slot_tokens("all", after)
    if source not in available or target not in available or not hero_matches(before, source, after, target):
        return False
    if not occupied(before, target):
        return not occupied(after, source)
    if not hero_matches(before, target, after, source):
        return False
    # Both cells remain occupied after a swap. The swapped portraits must fit better than the
    # unchanged pair, unless different star counts independently identify the two copies.
    for origin, destination in ((source, target), (target, source)):
        incoming = stars(before, origin)
        previous = stars(before, destination)
        if incoming and previous and incoming != previous and stars(after, destination) == incoming:
            continue
        current = portrait(after, destination)
        if distance(portrait(before, origin), current) + PORTRAIT_SWAP_MARGIN >= distance(portrait(before, destination), current):
            return False
    return True


def board_receipt(view, matches):
    """Allow a second fresh observation of an animation, without replaying the gesture."""
    current = state(view)
    if current == "board":
        evidence = matches(view)
        if evidence:
            return view, evidence
    if current in ("board", "unknown", "unitpanel"):
        view = grab_view(fresh=True)
        if state(view) == "board":
            return view, matches(view)
    return view, None


def drag_unit(move: str) -> bool:
    if move.count(":") != 1:
        sys.exit(f"move must look like SRC:DST, got {move!r}")
    ensure_shop(False)
    view = grab_view()
    if state(view) != "board":
        sys.exit(f"{move}: expected board before drag; hsr look")
    source, target = move.split(":")
    src, dst = (slot(token, view) for token in (source, target))
    units = slot_tokens("all", view)
    if ',' in source:
        source = coordinate_slot(source, units + item_slots(view), view)
    if ',' in target:
        target = coordinate_slot(target, units, view)
    if any(re.fullmatch(r'[fob]\d+', token) and token not in units for token in (source, target)):
        sys.exit(f"{move}: unit slot not present in this layout")
    moving_hero = source in units and target in units
    if moving_hero and (source == target or not occupied(view, source)):
        sys.exit(f"{move}: choose an occupied source and a different target")
    d.run(f"drag {src} {dst} 700; wait 0.9")
    after = grab_view(fresh=True)
    dialog = state(after)
    if dialog == "chest":
        sys.exit(f"{move}: equipment unknown · открыт выбор предмета. hsr chest N, затем hsr ready")
    if dialog == "dream":
        sys.exit(f"{move}: «Переплетение грёз» opened: hsr look, then hsr dream N M")
    if dialog in TWO_CARD_DIALOGS:
        gear = " · equipment unknown, после выбора проверьте hsr ready" if dialog == "privilege" else ""
        sys.exit(f"{move}: {dialog} dialog opened: hsr look, then hsr choose 1|2{gear}")
    if dialog in SELECT_DIALOGS:
        if os.environ.get("HSR_PICK") == "ask":
            sys.exit(f"{move}: {dialog} dialog left open (HSR_PICK=ask): hsr look, then hsr select N")
        print(f"{move}: {dialog} dialog opened")
        resolve_select_dialog(dialog)
        after = grab_view()
    if moving_hero:
        _, moved = board_receipt(after, lambda frame: unit_move_visible(view, frame, source, target))
        if not moved:
            sys.exit(f"{move}: move unconfirmed. Inspect both slots with hsr units --fast before another move.")
        print(f"{move}: moved")
        return True
    if is_item_slot(source) and not is_item_slot(target):
        confirmed, message = equipment_receipt(view, after, source, target)
        print(message)
        return confirmed
    print(f"{move}: effect unknown; inspect hsr ready")
    return False


def cmd_place(*moves: str) -> None:
    """Moves like b8:f1, f2:o1 or e1:f3; an occupied target swaps units, an item onto a unit equips it."""
    if not moves:
        sys.exit("usage: hsr place SRC:DST ...")
    for index, move in enumerate(moves):
        if not drag_unit(move) and index + 1 < len(moves):
            sys.exit(f"{move}: batch stopped before {moves[index + 1]}; verify the result with hsr ready")
    time.sleep(BOND_FLASH_S)  # orange bond-activation diamonds over units read as the red "wrong row" icon
    d.invalidate()
    view = grab_view()
    if state(view) == "board":
        print(board_report(view)[0])
        print(slots_line(view, game_text(view, "ocr_board")))
    report(view)


def sale_visible(before: Image.Image, after: Image.Image, token: str) -> bool:
    if token not in slot_tokens("all", after):
        return False
    if not occupied(after, token):
        return True
    # An ore reward can immediately refill a full bench. A changed face alone is ambiguous.
    from readiness import distance, portrait
    if distance(portrait(before, token), portrait(after, token)) < PORTRAIT_MATCH_LIMIT:
        return False
    try:
        old_gold, new_gold = ocr.gold(before), ocr.gold(after)
    except SystemExit:  # A missing OCR reading cannot establish the sale of a refilled slot.
        return False
    return old_gold is not None and new_gold is not None and new_gold > old_gold


def cmd_sell(*slots: str) -> None:
    if not slots:
        sys.exit("usage: hsr sell SLOT ...")
    ensure_shop(False)
    initial = grab_view(fresh=True)
    if state(initial) != "board":
        sys.exit("sale requires an open board; hsr look")
    layout = slot_tokens("all", initial)
    targets = [coordinate_slot(token, layout, initial) if ',' in token else token for token in slots]
    for token in targets:
        if token not in layout or not occupied(initial, token):
            sys.exit(f"{token}: no occupied unit slot on the board; nothing sold")
    for index, token in enumerate(targets):
        before = initial if index == 0 else grab_view(fresh=True)
        if index and (state(before) != "board" or token not in slot_tokens("all", before)
                      or not hero_matches(initial, token, before, token)):
            sys.exit(f"{token}: intended sale target changed; inspect hsr board")
        d.run(f"tap {slot(token, before)}; wait 1")
        if state(grab_view(fresh=True)) != "unitpanel":
            close_layers()
            sys.exit(f"{token}: no unit panel opened, nothing sold")
        d.run("tap sell_btn; wait 1")
        after, sold = board_receipt(grab_view(fresh=True), lambda frame: sale_visible(before, frame, token))
        if not sold:
            sys.exit(f"{token}: sale unconfirmed. Inspect the slot and gold with hsr board before another sale.")
        print(f"{token}: sold")
    report(after)


def unit_info(token: str) -> parse.UnitInfo | None:
    import roster_cache
    ensure_shop(False)
    before = grab_view()
    d.run(f"tap {slot(token, before)}; wait 1.2")
    view = grab_view()
    info = parse.unit_panel(game_text(view, "ocr_panel")) if state(view) == "unitpanel" else None
    close_layers()
    if info and token in slot_tokens('all', before) and occupied(before, token):
        roster_cache.remember(roster_cache.portrait_key(before, token), info)
    return info


def cmd_info(target: str) -> None:
    """Name, cost, position, bonds and roles of one unit (unit panel OCR)."""
    info = unit_info(target)
    print(f"{target}: {info if info else 'no unit panel opened'}")


def cmd_units(where: str = "all", mode: str = "") -> None:
    """Identify every occupied slot: f field, o off-field, b bench, or all (about 2 s per unit); chests skipped."""
    if where == "--fast" and not mode:
        where, mode = "all", "--fast"
    if mode not in ("", "--fast"):
        sys.exit("usage: hsr units [b|f|o|all] [--fast]")
    ensure_shop(False)
    view = grab_view()
    chests = chest_slots(view, game_text(view, "ocr_board"))
    for token in [t for t in slot_tokens(where, view) if occupied(view, t)]:
        if token in chests:
            print(f"{token}: chest (hsr chests)")
            continue
        key = roster_cache.portrait_key(view, token)
        name = roster_cache.cached(key) if mode else None
        info = None
        if name is None:
            info = unit_info(token)
            name = info.name if info else "no unit panel opened"
        print(f"{token}: {stars(view, token) or '?'}★{' wrong row' if misplaced(view, token) else ''} "
              f"{name if mode else info or name}")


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
    tiles = [slot_xy(t, view) for t in item_slots(view)]
    return [(x, y) for x, y in centres if not (x > ORB_CONSUMABLES_X and y < ORB_CONSUMABLES_Y)
            and not any(abs(x - tx) < ORB_TILE_HALF and abs(y - ty) < ORB_TILE_HALF for tx, ty in tiles)]


def ore_bench_full(view: Image.Image) -> bool:
    return any(name.split("@")[0] == "guard_ore_bench_full" and score <= d.TEMPLATE_MAX_DIFF
               for score, name in d.match_templates(view))


def open_orbs() -> int:
    """Press orbs one at a time for ORB_PRESS_MS (the game drops instant `input tap` events on orbs).

    Orbs drift, so every press uses a new frame. A spot pressed twice is given up on.
    """
    ensure_shop(False)
    pressed: list[tuple[float, float]] = []
    for _ in range(ORB_MAX_PRESSES):
        def tries(orb: tuple[float, float]) -> int:
            return sum(1 for p in pressed if abs(p[0] - orb[0]) < ORB_SAME_SPOT_PX and abs(p[1] - orb[1]) < ORB_SAME_SPOT_PX)
        view = grab_view()
        if ore_bench_full(view):
            sys.exit("ore blocked: «Зона подготовки заполнена». Sell a spare, then run hsr orbs again.")
        orbs = [o for o in find_orbs(view) if tries(o) < 2]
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
        sys.exit(f"orbs left: {len(left)} ({reason}); {len(pressed)} presses")
    return len(pressed)


def cmd_orbs() -> None:
    print(f"presses: {open_orbs()}")
    report()


def item_prefs(prefs: tuple[str, ...]) -> list[str]:
    """Only select chest items whose client names were requested for this build."""
    if prefs:
        return wanted_names(prefs, "item")
    env = [p.strip() for p in os.environ.get("HSR_ITEMS", "").split(",") if p.strip()]
    return wanted_names(tuple(env), "HSR_ITEMS") if env else []


def preferred_chest_card(names: list[str], preferences: list[str]) -> int | None:
    titles = [ocr.normalize(name) for name in names]
    for preference in preferences:
        want = ocr.normalize(preference)
        if not want:
            continue
        if want in titles:
            return titles.index(want) + 1
        matches = {title for title in titles if want in title}
        if len(matches) == 1:
            return titles.index(matches.pop()) + 1
    return None


def open_chests(prefs: tuple[str, ...]) -> int:
    """Open every «Открыть» item on the bench; a lucky token opens the expert dialog and stops here."""
    wanted = item_prefs(prefs)
    opened = 0
    for _ in range(CHEST_MAX):
        ensure_shop(False)
        before = grab_view()
        labels = [parse.center(r) for r in parse.find(game_text(before), "Открыть") if r[1] > CHEST_LABEL_MIN_Y]
        if not labels:
            break
        d.run(f"tap {labels[0][0]:.0f},{labels[0][1] - CHEST_LABEL_TO_CARD_DY:.0f}; wait 2")
        view = grab_view()
        current = state(view)
        if current in ("expert", "contract"):
            for i, texts in enumerate(parse.dialog_cards(current, game_text(view)), 1):
                print(f"  {i}: {' | '.join(texts)}")
            sys.exit(f"a bench token opened «{current}»: choose with hsr {current} N")
        if current != "chest":
            sys.exit(f"chest did not open, screen {current}: {d.save_view(view, 'stuck')} (hsr look)")
        rows = game_text(view)
        names = parse.chest_names(rows)
        if not all(names):
            sys.exit("chest options unreadable: inspect hsr look, then choose explicitly with hsr chest N")
        card = preferred_chest_card(names, wanted)
        if card is None:
            options = " | ".join(f"{i}: {name}" for i, name in enumerate(names, 1))
            sys.exit(f"choose a chest item with hsr chest N: {options}")
        print(f"chest: {names} -> {names[card - 1]}")
        from dialogs import chest_centers
        d.run(f"tap {chest_centers(rows)[card - 1]},{CHEST_Y}; wait 1.5")
        after = grab_view()
        print(reward_result(after, names[card - 1], before))
        if state(after) == "chest":
            sys.exit("chest choice unconfirmed: hsr look")
        opened += 1
    return opened


def cmd_chests(*prefs: str) -> None:
    """Open bench chests, leaving unmatched choices on screen for an explicit pick."""
    print(f"chests opened: {open_chests(prefs)}")
    report()


# Items.

def item_slots(view: Image.Image) -> list[str]:
    """Occupied inventory squares in all three columns, including coloured season 4.7 frames."""
    from readiness import framed_item
    pixels = np.asarray(view, dtype=np.int16)
    tokens = (f'e{i}' for i in range(1, ITEM_SLOTS + 1))
    return [token for token in tokens if framed_item(pixels, *map(round, slot_xy(token, view)))]


def inventory_icons(view: Image.Image) -> dict[str, np.ndarray]:
    from readiness import signature
    return {token: signature(view, *slot_xy(token, view), 24, 24, 16) for token in item_slots(view)}


def same_icons(icon: np.ndarray, inventory: dict[str, np.ndarray]) -> list[str]:
    # Inventory order changes whenever an item leaves. Compare the artwork across all slots.
    return [token for token, other in inventory.items() if np.abs(icon - other).mean() < 12]


def equipment_receipt(before: Image.Image, after: Image.Image, source: str, target: str) -> tuple[bool, str]:
    """Report a transfer only when the source leaves the bag and the same unit gains an equipped icon."""
    from readiness import distance, equipped_count, inventory, portrait
    check = f'{source} → {target} · equipment unknown. Проверьте hsr ready и hsr items, для вида поля — hsr shot.'
    if state(before) != 'board' or state(after) != 'board' or not re.fullmatch(r'[fo][1-9]', target):
        return False, check
    for view in (before, after):
        if target not in slot_tokens(target[0], view) or not occupied(view, target):
            return False, check
    previous = inventory_icons(before)
    if source not in previous or distance(portrait(before, target), portrait(after, target)) > 15:
        return False, check
    current = inventory_icons(after)
    original = same_icons(previous[source], previous)
    remaining = same_icons(previous[source], current)
    counts = []
    for view in (before, after):
        x, y = map(round, slot_xy(target, view))
        counts.append(equipped_count(np.asarray(view), x, y + (65 if target[0] == 'f' else 60)))
    old, new = counts
    subject = f'{source} {inventory(before).get(source, "")}'.rstrip()
    if len(current) == len(previous) - 1 and len(remaining) == len(original) - 1 and new == old + 1:
        return True, f'{subject} → {target} · equipped. У героя {old}/3 → {new}/3.'
    if remaining and len(original) == len(remaining) and len(previous) == len(current) and old == new:
        return False, f'{subject} → {target} · inventory. Предмет виден в {", ".join(remaining)}, у героя {new}/3.'
    return False, f'{check} У героя {old}/3 → {new}/3, в инвентаре {len(previous)} → {len(current)}.'


def equipment_result(before: Image.Image, after: Image.Image, source: str, target: str) -> str:
    return equipment_receipt(before, after, source, target)[1]


def reward_match(title: str, selected: str, privilege: bool) -> bool:
    name = ocr.normalize(title)
    if not name or not selected:
        return False
    if privilege:
        # The card may only show the base name. Its upgraded inventory item includes «Привилегия».
        base = re.split(r'\W*привилегия', title, flags=re.IGNORECASE)[0]
        return bool(ocr.normalize(base)) and 'привилег' in name and ocr.normalize(base) in ocr.normalize(selected)
    return name == ocr.normalize(selected)


def reward_rows(view: Image.Image, key: str) -> list[parse.Row]:
    """An explicit card number still works when the optional reward-title OCR is unavailable."""
    try:
        return game_text(view, key)
    except SystemExit as error:
        if not str(error).startswith('OCR'):
            raise
        return []


def reward_result(after: Image.Image, selected: str, before: Image.Image | None = None, *,
                  check_tooltips: bool = False, privilege: bool = False) -> str:
    """Check the visible reward location, including chests that put an item back into the inventory."""
    from readiness import inventory
    unknown = 'equipment unknown. Проверьте hsr ready и hsr items, для вида поля — hsr shot.'
    if state(after) != 'board':
        return unknown
    if before is not None and state(before) == 'board':
        old, new = inventory_icons(before), inventory_icons(after)
        if len(new) == len(old) + 1 and all(same_icons(icon, new) for icon in old.values()):
            added = [slot for slot, icon in new.items() if len(same_icons(icon, new)) == len(same_icons(icon, old)) + 1]
            if added and all(slot in same_icons(new[added[0]], new) for slot in added):
                return f'inventory · {selected} · {", ".join(added)}. В инвентаре {len(old)} → {len(new)}.'
    names = inventory(after)
    visible = [(slot, title) for slot, title in names.items() if reward_match(title, selected, privilege)]
    unread = [slot for slot, name in names.items() if not name]
    if check_tooltips and selected and not visible and unread:
        # Only inspect actual tiles that the single-frame template reader could not name.
        for slot, text in list_items(unread, selected, privilege):
            title = text.partition(' / ')[0]
            if reward_match(title, selected, privilege):
                visible.append((slot, title))
    if visible:
        return 'inventory · ' + ', '.join(f'{title} ({slot})' for slot, title in visible) + '. Для надевания используйте hsr equip.'
    if names:
        observed = ', '.join(f'{slot} {name}'.rstrip() for slot, name in names.items())
        return f'{unknown} В инвентаре видны {observed}.'
    return unknown


def tooltip_opened(before: Image.Image, after: Image.Image) -> bool:
    """The item tooltip covers TOOLTIP_BOX; decided by pixels, so an OCR miss cannot leave it open."""
    a = np.asarray(before.crop(TOOLTIP_BOX), dtype=np.int16)
    b = np.asarray(after.crop(TOOLTIP_BOX), dtype=np.int16)
    return float(np.abs(a - b).mean()) > TOOLTIP_MIN_DIFF


def list_items(slots: list[str] | None = None, selected: str = '', privilege: bool = False) -> list[tuple[str, str]]:
    """Read all item tooltips, or inspect only the occupied tiles of an already open reward board."""
    if slots is None:
        ensure_shop(False)
    # One bare-board baseline: a frame taken right after BACK can still show the closing tooltip.
    baseline = grab_view()
    found = []
    empty_streak = 0
    targets = slots if slots is not None else [f'e{i}' for i in range(1, ITEM_SLOTS + 1)]
    read = reward_rows if selected else game_text
    for name in targets:
        if slots is not None and state(grab_view()) != 'board':
            return found  # a follow-up dialog appeared; leave its decision to the player
        d.run(f"tap {slot(name, baseline)}; wait 1")
        after = grab_view()
        if not tooltip_opened(baseline, after):
            empty_streak += 1  # nothing opened: no BACK on the bare board (it would open a menu)
            if slots is None and empty_streak >= 2:
                break
            continue
        title = parse.item_title(read(after, "ocr_item"))
        if not title:  # caught mid slide-in: read a newer frame once
            time.sleep(TOOLTIP_RETRY_S)
            title = parse.item_title(read(grab_view(fresh=True), "ocr_item"))
        if not title:
            # Something else changed on screen (a banner, the rewards bubble): not a tooltip, so no BACK.
            if slots is not None:
                return found
            empty_streak += 1
            if empty_streak >= 2:
                break
            continue
        empty_streak = 0
        found.append((name, " / ".join(title[:2])))
        d.back(TOOLTIP_CLOSE_S)
        if selected and reward_match(title[0], selected, privilege):
            break
    if slots is None:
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


def crafted_slot(previous, current, source, target):
    """Both ingredients disappeared, the other tiles are still present, and one product remains."""
    if len(current) != len(previous) - 1:
        return None
    unmatched = current.copy()
    for token, icon in previous.items():
        if token in (source, target):
            continue
        matches = same_icons(icon, unmatched)
        if not matches:
            return None
        closest = min(matches, key=lambda key: np.abs(unmatched[key] - icon).mean())
        del unmatched[closest]
    product, = unmatched
    return None if same_icons(unmatched[product], {source: previous[source], target: previous[target]}) else product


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
    previous = inventory_icons(view)
    if state(view) != "board" or src not in previous or dst not in previous:
        sys.exit(f"craft {src} -> {dst}: two visible ingredients required; hsr items")
    _, target_y = slot_xy(dst, view)  # the ✓ button opens just below the target row
    d.run(f"drag {slot(src, view)} {slot(dst, view)} 700; wait 1; tap {CRAFT_OK_X},{target_y + CRAFT_OK_DY:.0f}; wait 1.5")
    after = grab_view(fresh=True)
    after, product = board_receipt(after, lambda frame: crafted_slot(previous, inventory_icons(frame), src, dst))
    if not product:
        if state(after) in ("board", "unknown") and tooltip_opened(view, after):
            if parse.item_title(game_text(after, "ocr_item")):
                d.back(TOOLTIP_CLOSE_S)
        sys.exit(f"craft {src} -> {dst} unconfirmed. Inspect hsr items before another craft.")
    print(f"{src} + {dst}: crafted in {product}")
    report(after)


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
        cmd_roll(args[0], *args[1:], brief=True)
    ensure_shop(False)
    view = settled_board_view()
    for line in board_report(view):
        print(line)
    report(view)


COMMANDS = {
    "board": cmd_board, "shop": cmd_shop, "shop-review": cmd_shop_review, "roll": cmd_roll, "buy": cmd_buy, "refresh": cmd_refresh,
    "xp": cmd_xp, "level": cmd_level, "place": cmd_place, "sell": cmd_sell, "info": cmd_info,
    "units": cmd_units, "orbs": cmd_orbs, "chests": cmd_chests, "items": cmd_items, "craft": cmd_craft,
    "equip": cmd_equip, "unequip": cmd_unequip, "prep": cmd_prep,
}
