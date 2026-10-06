"""Decision dialogs: investment cards, supply, encounters, experts, bond picks and chests."""
import sys
import time

from PIL import Image

import device as d
import ocr
import parse
from screen import (SELECT_CARD_Y, SELECT_CENTER_X, SELECT_DIALOGS, SELECT_STEP_X, SETTLED_STATES,
                    TWO_CARD_DIALOGS, grab_view, report, state)

EXPERT_CARD_Y = 200
CONTRACT_CARD_Y = 240
CONFIRM_MIN_Y = 700  # dialog confirm buttons sit at the bottom
SUPPLY_CARD_Y = 450
CHEST_Y = 200
PREP_BANNER_S = 1.8


def settle_and_look() -> None:
    """After a decision: wait for the next settled screen and print it fully (cards, board readout)."""
    import flow  # flow imports board and screen; a top-level import here would be circular
    view = d.wait_until(lambda v: state(v) in SETTLED_STATES, 20)
    if view is not None and state(view) in ("board", "shop"):
        time.sleep(PREP_BANNER_S)  # the «Этап подготовки» banner sweeps over the board first
        d.invalidate()
    flow.look()


def card_texts(view: Image.Image, current: str) -> list[list[str]] | None:
    return parse.dialog_cards(current, ocr.view_text(view))


def print_cards(cards: list[list[str]]) -> None:
    for i, texts in enumerate(cards, 1):
        print(f"  {i}: {' | '.join(texts)}")


def cmd_read() -> None:
    """OCR the open choice / supply / encounter / expert / chest dialog: one line per card, left to right."""
    view = grab_view()
    current = state(view)
    cards = card_texts(view, current)
    if cards is None:
        sys.exit(f"no card dialog on screen: {current}")
    print(current)
    print_cards(cards)


def require(expected: str) -> Image.Image:
    view = grab_view()
    current = state(view)
    if current != expected:
        sys.exit(f"expected the {expected} dialog, screen is {current}")
    return view


def card_index(card: str, count: int) -> int:
    if not card.isdigit() or not 1 <= int(card) <= count:
        sys.exit(f"card must be 1-{count}, got {card!r}")
    return int(card) - 1


def cmd_pick(card: str) -> None:
    """Investment environment / strategy: card 1-3, then confirm."""
    require("choice")
    card_index(card, 3)
    d.run(f"tap card{card}; wait 0.6")
    tap_button("Подтвердить", "confirm")  # moves right with «Оставшиеся попытки» (environment rerolls)
    settle_and_look()


def tap_button(text: str, fallback: str) -> None:
    """Tap the lowest button with TEXT (the confirm button of a dialog), else the saved point."""
    hits = [r for r in parse.find(ocr.view_text(grab_view(), "ocr_confirm"), text) if r[1] > CONFIRM_MIN_Y]
    target = f"{parse.center(hits[-1])[0]:.0f},{parse.center(hits[-1])[1]:.0f}" if hits else fallback
    d.run(f"tap {target}; wait 2")


def cmd_expert(card: str) -> None:
    """«Приглашение эксперта» (lucky token on the bench): one tap on card 1-5 adds that expert to the shop."""
    require("expert")
    x = parse.CARD_COLUMNS["expert"][card_index(card, 5)]
    d.run(f"tap {x},{EXPERT_CARD_Y}; wait 2.5")
    report()


def cmd_contract(card: str) -> None:
    """«Контракт стоимостью N» (contract on the bench): one tap on card 1-4 takes that character."""
    require("contract")
    x = parse.CARD_COLUMNS["contract"][card_index(card, 4)]
    d.run(f"tap {x},{CONTRACT_CARD_Y}; wait 2")
    report()


def cmd_supply(card: str) -> None:
    """«Этап снабжения»: take package N (character + item) of the 4 or 5 shown and confirm."""
    view = require("supply")
    centers = parse.supply_centers(ocr.view_text(view))
    x = centers[card_index(card, len(centers))]
    d.run(f"tap {x:.0f},{SUPPLY_CARD_Y}; wait 0.8")
    if not parse.supply_picked(ocr.view_text(grab_view(), "ocr_supply")):
        sys.exit(f"package {card} was not selected («Выбрано 1/1» missing): nothing confirmed, hsr look")
    d.run("tap supply_confirm; wait 2")
    settle_and_look()


def cmd_encounter(branch: str) -> None:
    """«Узел встреч»: 1 = easy branch (left), 2 = hard branch (right)."""
    require("encounter")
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
    if card:
        count = d.to_int(total, "M", 1, 6) if total else max(1, len(parse.select_cards(ocr.view_text(view))))
        x = SELECT_CENTER_X + (card_index(card, count) + 1 - (count + 1) / 2) * SELECT_STEP_X
        d.run(f"tap {x:.0f},{SELECT_CARD_Y}; wait 0.8")
    d.run(f"tap {current}_pick; wait 1.5")
    settle_and_look()


def cmd_choose(card: str) -> None:
    """Two-card dialogs with «Выбрать»: Silver Wolf 999 hacks (`hack`), Грааль судьбы wish trials (`wish`)."""
    current = state(grab_view())
    if current not in TWO_CARD_DIALOGS:
        sys.exit(f"no two-card dialog open: {current}")
    first, second, confirm = TWO_CARD_DIALOGS[current]
    x, y = (first, second)[card_index(card, 2)]
    d.run(f"tap {x},{y}; wait 0.8; tap {confirm[0]},{confirm[1]}; wait 1.5")
    settle_and_look()


def cmd_chest(card: str) -> None:
    """In an open equipment chest take item 1-4 (`hsr chests` opens and picks automatically)."""
    require("chest")
    x = parse.CHEST_FIRST_X + card_index(card, parse.CHEST_CARDS) * parse.CHEST_STEP_X
    d.run(f"tap {x:.0f},{CHEST_Y}; wait 1.5")
    report()


COMMANDS = {
    "read": cmd_read, "pick": cmd_pick, "expert": cmd_expert, "supply": cmd_supply,
    "encounter": cmd_encounter, "select": cmd_select, "chest": cmd_chest, "choose": cmd_choose,
    "contract": cmd_contract,
}
