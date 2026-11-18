"""Decision dialogs: investment cards, supply, encounters, experts, bond picks and chests."""
import re
import sys
import time
from difflib import SequenceMatcher

import numpy as np
from PIL import Image

import device as d
import board
import ocr
import parse
from screen import (game_text, NotificationVisible, SELECT_CARD_Y, SELECT_CENTER_X, SELECT_DIALOGS, SELECT_STEP_X, SETTLED_STATES,
                    TWO_CARD_DIALOGS, grab_view, report, state)

EXPERT_CARD_Y = 200
CONTRACT_CARD_Y = 240
CONFIRM_MIN_Y = 700  # dialog confirm buttons sit at the bottom
SUPPLY_CARD_Y = 450
CHEST_Y = 200
PREP_BANNER_S = 1.8
RAIL_CENTERS = (325, 553, 781, 1010)
ARMOR_CENTERS = (203, 1192)


def settle_and_look() -> None:
    """After a decision: wait for the next settled screen and print it fully (cards, board readout)."""
    import flow  # flow imports board and screen; a top-level import here would be circular
    view = d.wait_until(lambda v: state(v) in SETTLED_STATES, 20)
    if view is not None and state(view) in ("board", "shop"):
        time.sleep(PREP_BANNER_S)  # the «Этап подготовки» banner sweeps over the board first
        d.invalidate()
    flow.look()


def card_texts(view: Image.Image, current: str) -> list[list[str]] | None:
    return parse.dialog_cards(current, game_text(view))


def print_cards(cards: list[list[str]]) -> None:
    for i, texts in enumerate(cards, 1):
        print(f"  {i}: {' | '.join(texts)}")


def cmd_read() -> None:
    """OCR the open choice / supply / encounter / expert / chest dialog: one line per card, left to right."""
    view = grab_view()
    current = state(view)
    try:
        cards = card_texts(view, current)
    except NotificationVisible as error:
        print(error)
        return
    if cards is None:
        sys.exit(f"no card dialog on screen: {current}")
    print(current)
    print_cards(cards)


def require(expected: str) -> Image.Image:
    view = grab_view()
    current = state(view)
    if current == "unknown":
        settled = d.wait_until(lambda frame: state(frame) != "unknown", 3, interval=0.35)
        if settled is not None:
            view, current = settled, state(settled)
    if current != expected:
        sys.exit(f"expected the {expected} dialog, screen is {current}")
    return view


def card_index(card: str, count: int) -> int:
    if not card.isdigit() or not 1 <= int(card) <= count:
        sys.exit(f"card must be 1-{count}, got {card!r}")
    return int(card) - 1


def strategy_resets(rows, index):
    center = parse.CARD_COLUMNS["choice"][index]
    for row in rows:
        x, y = parse.center(row)
        if abs(x - center) < 185 and 650 <= y <= 810:
            match = re.search(r"сброс[ыа-я]*\s*[:：]?\s*(\d+)", row[4], re.I)
            if match:
                return int(match.group(1))
    return None


def cmd_strategy_reroll(*cards: str) -> None:
    """Refresh the requested strategy columns, reading the free reset counter each time."""
    if not cards or len(set(cards)) != len(cards):
        sys.exit("usage: hsr strategy-reroll N [N ...] (distinct cards 1..3)")
    indices = [card_index(card, 3) for card in cards]
    for index in indices:
        view = require("choice")
        region = (0, 650, 1400, 810)
        before = strategy_resets(game_text(view, "ocr_resets", region), index)
        if not before:
            sys.exit(f"card {index + 1}: no readable free reset; hsr look")
        x = (226, 632, 1038)[index]
        d.run(f"tap {x},714; wait 1")
        after_view = require("choice")
        after = strategy_resets(game_text(after_view, "ocr_resets", region), index)
        if after != before - 1:
            sys.exit(f"card {index + 1}: refresh unknown, counter {before} -> {after}; hsr look")
        print(f"card {index + 1}: resets {before} -> {after}")
    print_cards(card_texts(after_view, "choice"))


def cmd_pick(card: str) -> None:
    """Investment environment / strategy: card 1-3, then confirm."""
    game_text(require("choice"), "ocr_dialog")
    card_index(card, 3)
    d.run(f"tap card{card}; wait 0.6")
    tap_button("Подтвердить", "confirm")  # moves right with «Оставшиеся попытки» (environment rerolls)
    settle_and_look()


def tap_button(text: str, fallback: str) -> None:
    """Tap the lowest button with TEXT (the confirm button of a dialog), else the saved point."""
    hits = [r for r in parse.find(game_text(grab_view(), "ocr_confirm"), text) if r[1] > CONFIRM_MIN_Y]
    target = f"{parse.center(hits[-1])[0]:.0f},{parse.center(hits[-1])[1]:.0f}" if hits else fallback
    d.run(f"tap {target}; wait 2")


def cmd_expert(card: str) -> None:
    """«Приглашение эксперта» (lucky token on the bench): one tap on card 1-5 adds that expert to the shop."""
    game_text(require("expert"), "ocr_dialog")
    x = parse.CARD_COLUMNS["expert"][card_index(card, 5)]
    d.run(f"tap {x},{EXPERT_CARD_Y}; wait 2.5")
    report()


def cmd_contract(card: str) -> None:
    """«Контракт стоимостью N» (contract on the bench): one tap on card 1-4 takes that character."""
    game_text(require("contract"), "ocr_dialog")
    x = parse.CARD_COLUMNS["contract"][card_index(card, 4)]
    d.run(f"tap {x},{CONTRACT_CARD_Y}; wait 2")
    report()


def cmd_supply(card: str) -> None:
    """«Этап снабжения»: take package N (character + item) of the 4 or 5 shown and confirm."""
    view = require("supply")
    centers = parse.supply_centers(game_text(view))
    x = centers[card_index(card, len(centers))]
    d.run(f"tap {x:.0f},{SUPPLY_CARD_Y}; wait 0.8")
    if not parse.supply_picked(game_text(grab_view(), "ocr_supply")):
        sys.exit(f"package {card} was not selected («Выбрано 1/1» missing): nothing confirmed, hsr look")
    d.run("tap supply_confirm; wait 2")
    settle_and_look()


def cmd_encounter(branch: str) -> None:
    """«Узел встреч»: 1 = easy branch (left), 2 = hard branch (right)."""
    game_text(require("encounter"), "ocr_dialog")
    card_index(branch, 2)
    d.run(f"tap encounter{branch}; wait 0.6")
    tap_button("Выбрать", "encounter_go")  # moves right when the advantage tree adds encounter rerolls
    settle_and_look()


def cmd_select(card: str | None = None, total: str | None = None) -> None:
    """Bond dialogs with centred cards and «Выбрать» (Himeko: Nova companion, Festivities superstar).

    No args keeps the current pick; N M picks card N of M; N alone counts the cards itself.
    """
    view = grab_view()
    current = state(view)
    if current not in SELECT_DIALOGS:
        sys.exit(f"no selection dialog open: {current}")
    rows = game_text(view)
    if card:
        count = d.to_int(total, "M", 1, 6) if total else len(parse.select_cards(rows))
        if not count:
            sys.exit('Число карт unknown. Проверьте hsr look или укажите размер явно: hsr select N M.')
        x = SELECT_CENTER_X + (card_index(card, count) + 1 - (count + 1) / 2) * SELECT_STEP_X
        d.run(f"tap {x:.0f},{SELECT_CARD_Y}; wait 0.8")
    d.run(f"tap {current}_pick; wait 1.5")
    settle_and_look()


def cmd_choose(card: str) -> None:
    """Two-card dialogs with «Выбрать»: Silver Wolf 999 hacks (`hack`), Грааль судьбы wish trials (`wish`)."""
    view = grab_view()
    current = state(view)
    if current not in TWO_CARD_DIALOGS:
        sys.exit(f"no two-card dialog open: {current}")
    first, second, confirm = TWO_CARD_DIALOGS[current]
    choice = card_index(card, 2)
    x, y = (first, second)[choice]
    selected = ''
    if current == 'privilege':
        rows = board.reward_rows(view, 'ocr_privilege')
        selected = ' '.join(parse.card_columns(rows, [first[0], second[0]])[choice])
    else:
        game_text(view, 'ocr_dialog')
    if confirm is None:
        d.run(f"tap {x},{y}; wait 1.5")
    else:
        d.run(f"tap {x},{y}; wait 0.8; tap {confirm[0]},{confirm[1]}; wait 1.5")
    settle_and_look()
    if current == 'privilege':
        print(board.reward_result(grab_view(), selected, check_tooltips=True, privilege=True))


def cmd_dream(first: str, second: str) -> None:
    """Choose two characters for «Переплетение грёз»."""
    view = grab_view()
    if state(view) != "dream":
        sys.exit("no «Переплетение грёз» dialog open")
    cards = parse.select_cards(game_text(view, "ocr_select"))
    count = len(cards)
    left, right = card_index(first, count), card_index(second, count)
    if left == right:
        sys.exit("select two different characters")
    centre = SELECT_CENTER_X - (count - 1) * SELECT_STEP_X / 2
    d.run(f"tap {centre + left * SELECT_STEP_X:.0f},{SELECT_CARD_Y}; wait 0.3; "
          f"tap {centre + right * SELECT_STEP_X:.0f},{SELECT_CARD_Y}; "
          "wait 0.4; tap 1184,520; wait 1.5")
    settle_and_look()


def detail_centers(rows: list[parse.Row], y0: int, y1: int) -> list[int]:
    centers = sorted(round(parse.center(row)[0]) for row in parse.find(rows, 'Подробнее') if y0 < row[1] < y1)
    return [value for i, value in enumerate(centers) if i == 0 or value - centers[i - 1] > 75]


def rail_centers(view: Image.Image, rows: list[parse.Row]) -> tuple[int, ...]:
    """The free offer sits in the same spot as the third offer of the paid shop."""
    read = detail_centers(rows, 360, 421)
    visible = []
    buttons = []
    for x in RAIL_CENTERS:
        button = np.asarray(view.crop((x - 68, 388, x + 68, 411)))
        if (button.min(axis=2) > 158).mean() > 0.055:
            buttons.append(x)
        if x in buttons or any(abs(x - cx) < 60 for cx in read):
            visible.append(x)
    if visible == list(RAIL_CENTERS):
        return RAIL_CENTERS
    if visible == [781] and (buttons == [781] or counter(rows, (818, 305, 883, 366)) == 0):
        return (781,)
    return ()


def counter(rows: list[parse.Row], box: tuple[int, int, int, int]) -> int | None:
    values = {int(m[1]) for row in rows if parse.in_box(row, *box)
              if (m := re.fullmatch(r'[^\w\d]{0,3}\s*(\d{1,4})', row[4].strip()))}
    return values.pop() if len(values) == 1 else None


def card_title(rows: list[parse.Row], x: int, width: int, y0: int, y1: int) -> str:
    titles = [r for r in rows if y0 < r[1] < y1 and abs(parse.center(r)[0] - x) < width
              and any(ch.isalpha() for ch in r[4])]
    return ' '.join(row[4] for row in sorted(titles, key=lambda r: (r[1], r[0])))


def different_titles(old: str, new: str) -> bool:
    first, second = ocr.normalize(old), ocr.normalize(new)
    return min(len(first), len(second)) >= 3 and SequenceMatcher(None, first, second).ratio() < 0.86


def cmd_rail_buy(card: str) -> None:
    """Activate the free unlock or buy a numbered offer in «Магазин Освоения»."""
    before = require('rail_shop')
    rows = board.reward_rows(before, 'ocr_rail_before')
    centers = rail_centers(before, rows)
    if not centers:
        sys.exit('rail-buy unknown · число предложений нечитаемо. Проверьте hsr look.')
    unlock = card == 'unlock'
    if unlock != (len(centers) == 1):
        sys.exit('Магазин уже открыт. Выберите hsr rail-buy 1..4.' if unlock else 'Одна карта открытия. Используйте hsr rail-buy unlock.')
    x = centers[0] if unlock else centers[card_index(card, len(centers))]
    balance_box = (275, 72, 432, 122)
    balance = counter(rows, balance_box)
    price = counter(rows, (x + 37, 305, x + 102, 366))
    offered = card_title(rows, x - 33, 78, 304, 365)
    if unlock and price not in (None, 0):
        sys.exit(f'Открытие стоит {price}. Проверьте hsr look.')
    d.run(f"tap {x},230; wait 1.5")
    after = grab_view()
    evidence = []
    spent = None
    if state(after) == 'rail_shop':
        rows = board.reward_rows(after, 'ocr_rail_after')
        remaining = counter(rows, balance_box)
        if unlock and len(rail_centers(after, rows)) == 4:
            evidence.append('Магазин открыт, карточки 1 → 4.')
        if balance is not None and remaining is not None and remaining < balance:
            spent = balance - remaining
            evidence.append(f'Отдельная валюта {balance} → {remaining}, списано {spent}.')
            if price is not None and price != spent:
                evidence.append(f'На карточке была цена {price}.')
        current = card_title(rows, x - 33, 78, 304, 365)
        if not unlock and different_titles(offered, current):
            evidence.append(f'Карточка {card} «{offered}» → «{current}».')
        if evidence and not unlock and spent is None:
            evidence.append('Расход unknown. Проверьте hsr look перед повтором.')
    if not evidence:
        evidence.append('rail-buy unknown · расход и смена карточки не подтверждены. Проверьте hsr look перед повтором.')
    print(' '.join(evidence))
    import flow
    flow.look(after)


def lead_balance(view, rows) -> int | None:
    wallet = counter([r[:5] for r in rows if r[5] >= ocr.MIN_PRICE_CONFIDENCE], (1005, 793, 1120, 858))
    digits = ocr.labelled_digits(view, (1053, 809, 49, 38), "lead_balance", min_confidence=ocr.MIN_PRICE_CONFIDENCE)
    return wallet if digits and int(digits) == wallet else None


def reroll_button(view, rows, cx):
    local = [r[:5] for r in rows if parse.in_box(r[:5], cx - 165, 644, cx + 165, 739)]
    labels = [r for r in local if "обновить" in ocr.normalize(r[4])]
    if len(labels) != 1:
        return None, None
    x, y = map(round, parse.center(labels[0]))
    prices = {int(m[1]) for r in local if abs(parse.center(r)[1] - y) < 20
              for m in re.finditer(r"[×xх]\s*(\d{1,4})\b", r[4], re.I)}
    if len(prices) != 1:
        return None, (x, y)
    price = prices.pop()
    # Selecting a card moves its button vertically. Re-read its isolated number at the observed height.
    left = 166 if cx == ARMOR_CENTERS[0] else 1148
    digits = ocr.labelled_digits(view, (left, y - 16, 27 + 9 * (len(str(price)) - 1), 33),
                                 "lead_price", dark=True, min_confidence=ocr.MIN_PRICE_CONFIDENCE)
    return (price if digits and int(digits) == price else None), (x, y)


def lead_title(rows, cx: int) -> str:
    legible = [r[:5] for r in rows if r[5] >= ocr.MIN_PRICE_CONFIDENCE]
    return card_title(legible, cx, 172, 334, 400)


def read_reroll_offer(view, index: int, limit: int | None):
    x = ARMOR_CENTERS[index]
    rows = game_text(view, "ocr_armor_before", scored=True)
    title = lead_title(rows, x)
    price, button = reroll_button(view, rows, x)
    balance = lead_balance(view, rows)
    if price is None or button is None or balance is None or not title:
        sys.exit("Цена, баланс или название Брони не прочитаны. Проверьте hsr look.")
    if limit is not None and (price > limit or price > balance):
        sys.exit(f'Броня «{title}», цена {price}, в наличии {balance}. Предел расхода {limit}.')
    return title, price, balance, button


def cmd_lead_reroll(card: str, max_price: str | None = None) -> None:
    """Quote the selected card or authorize a single refresh at or below MAX_PRICE."""
    index = card_index(card, 2)
    limit = d.to_int(max_price, "MAX_PRICE", 0, 9999) if max_price is not None else None
    title, price, balance, _ = read_reroll_offer(require('protagonist'), index, limit)
    if limit is None:
        print(f'Броня {card} «{title}», цена {price}, в наличии {balance}. Для одного обновления: hsr lead-reroll {card} {price}.')
        return
    fresh = grab_view(fresh=True)
    if state(fresh) != 'protagonist':
        sys.exit('Окно выбора Брони закрылось. Проверьте hsr look.')
    checked, price, balance, button = read_reroll_offer(fresh, index, limit)
    if ocr.normalize(checked) != ocr.normalize(title):
        sys.exit('Выбранная карта успела смениться. Проверьте hsr look.')
    d.run(f"tap {button[0]},{button[1]}; wait 1.5")
    after = grab_view(fresh=True)
    if state(after) != 'protagonist':
        print('lead-reroll unconfirmed · окно сменилось. Проверьте hsr look перед повтором.')
        return
    try:
        rows = game_text(after, "ocr_armor_after", scored=True)
        remaining = lead_balance(after, rows)
    except SystemExit as error:
        if not isinstance(error, NotificationVisible) and not str(error).startswith("OCR"):
            raise
        print('lead-reroll unconfirmed · результат не прочитан. Проверьте hsr look перед повтором.')
        return
    current = lead_title(rows, ARMOR_CENTERS[index])
    spent = balance - remaining if remaining is not None else None
    changed = different_titles(title, current)
    receipt = 'confirmed' if changed and spent == price else 'unconfirmed'
    if spent is None:
        funds = f'{balance} → ?, списание неизвестно'
    elif receipt == 'confirmed':
        funds = f'{balance} → {remaining}, списано {spent}'
    else:
        funds = f'{balance} → {remaining}, изменение баланса {remaining - balance:+d}'
    print(f'lead-reroll {receipt} · слот {card}, «{title}» → «{current or "?"}», цена {price}, баланс {funds}.')
    import flow
    flow.look(after)


def lead_ready(before: Image.Image, selected: Image.Image, source: tuple[int, int], armor: int) -> bool:
    from readiness import distance, signature
    if state(selected) != 'protagonist':
        return False
    confirm = np.asarray(selected.crop((555, 812, 831, 850)))
    if (confirm.min(axis=2) > 160).mean() < 0.55:
        return False
    # The selected armor projects a beam towards the central portrait.
    light = [np.asarray(selected.crop(box)).mean() for box in ((386, 311, 547, 354), (854, 311, 1015, 354))]
    x, y = source
    portrait = signature(before, x, y - 5, 23, 24, 16)
    return light[armor] - light[1 - armor] > 35 and distance(portrait, signature(selected, 700, 402, 28, 29, 16)) < 26


def cmd_lead(slot: str, armor: str) -> None:
    """Choose a deployed protagonist and armor card 1 or 2."""
    before = require('protagonist')
    slots = {
        "f1": (580, 545), "f2": (660, 545), "f3": (740, 545), "f4": (820, 545),
        "o1": (510, 653), "o2": (586, 653), "o3": (663, 653),
        "o4": (739, 653), "o5": (814, 653), "o6": (892, 653),
    }
    if slot not in slots:
        sys.exit("usage: hsr lead f1..f4|o1..o6 1|2")
    index = card_index(armor, 2)
    armor_x = ARMOR_CENTERS[index]
    rows = board.reward_rows(before, 'ocr_lead')
    title = card_title(rows, armor_x, 172, 334, 400) or f'карта {armor}'
    x, y = slots[slot]
    d.run(f"tap {armor_x},385; wait 0.4; drag {x},{y} 700,408; wait 0.7")
    selected_view = grab_view()
    game_text(selected_view, "ocr_lead_confirm")
    if not lead_ready(before, selected_view, (x, y), index):
        sys.exit(f'lead unconfirmed · сверьте выбранный портрет {slot} и карту {armor} через hsr look.')
    d.run('tap 692,830; wait 1.5')
    settle_and_look()
    current = state(grab_view())
    if current in ('board', 'shop'):
        print(f'lead · портрет {slot} и карта «{title}» совпали до подтверждения. Принятие косвенно подтверждает возврат на поле.')
    else:
        print(f'lead unknown · экран {current}. Проверьте hsr look перед повтором.')


def chest_centers(rows: list[parse.Row]) -> list[int]:
    seen = detail_centers(rows, 270, 420)
    if len(seen) == parse.CHEST_CARDS and all(abs(b - a - parse.CHEST_STEP_X) < 40 for a, b in zip(seen, seen[1:])):
        return seen
    return [parse.CHEST_FIRST_X + i * parse.CHEST_STEP_X for i in range(parse.CHEST_CARDS)]


def cmd_chest(card: str) -> None:
    """In an open equipment chest take item 1-4 (`hsr chests` opens and picks automatically)."""
    view = require("chest")
    rows = board.reward_rows(view, 'ocr_chest')
    centers = chest_centers(rows)
    choice = card_index(card, len(centers))
    selected = parse.chest_names(rows)[choice]
    x = centers[choice]
    d.run(f"tap {x:.0f},{CHEST_Y}; wait 1.5")
    after = grab_view()
    print(board.reward_result(after, selected, check_tooltips=True))
    report()


COMMANDS = {
    "read": cmd_read, "pick": cmd_pick, "strategy-reroll": cmd_strategy_reroll, "expert": cmd_expert, "supply": cmd_supply,
    "encounter": cmd_encounter, "select": cmd_select, "chest": cmd_chest, "choose": cmd_choose,
    "contract": cmd_contract, "lead": cmd_lead, "lead-reroll": cmd_lead_reroll, "rail-buy": cmd_rail_buy, "dream": cmd_dream,
}
