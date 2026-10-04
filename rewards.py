"""Rewards outside a run: «Ожидаемый доход» missions and «Уровень продвижения»."""
import sys
import time

import device as d
import ocr
import parse
from screen import grab_view, state, wait_known

MISSION_TABS = 7
MISSION_TAB_X, MISSION_TAB_Y0, MISSION_TAB_STEP = 200, 150, 98
MISSION_PAGES = 2
MISSION_SCROLL_FROM, MISSION_SCROLL_TO = "880,780", "880,200"
CLAIM_MAX_TAPS = 10
MENU_SCREENS = ("missions", "promo", "databank")


def to_menu(timeout: float = 30) -> None:
    """Back out of mission and collection screens to the Currency Wars menu; refuse anywhere else.

    The back point (1347,55) is the stats icon on the board and sits in the battle's pause box,
    so it is only tapped on screens known to have the back arrow there.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = state(grab_view())
        if current == "unknown":
            current = wait_known()
        if current == "menu":
            return
        if current == "loot":
            d.tap("loot_close", 2)
        elif current in MENU_SCREENS:
            d.tap("menu_back", 2)
        else:
            sys.exit(f"not on a Currency Wars menu screen ({current}): finish or leave the run first")
    sys.exit(f"could not return to the menu: {d.save_view(grab_view(), 'stuck')}")


def open_tab(tab: int) -> None:
    d.run(f"tap {MISSION_TAB_X},{MISSION_TAB_Y0 + tab * MISSION_TAB_STEP}; wait 1.5")


def claim_visible() -> int:
    """Tap every «Получить» button on the open missions tab; one tap can claim several rows."""
    claimed = 0
    for _ in range(CLAIM_MAX_TAPS):
        buttons = [parse.center(r) for r in parse.find(ocr.view_text(grab_view()), "Получить")
                   if r[0] > parse.MISSION_STATUS_MIN_X]
        if not buttons:
            break
        d.run(f"tap {buttons[0][0]:.0f},{buttons[0][1]:.0f}; wait 2")
        view = grab_view()
        if state(view) == "loot":
            print("loot:", parse.loot_text(ocr.view_text(view, "ocr_loot")))
            d.save_view(view, f"loot{claimed}")
            d.tap("loot_close", 1.5)
        claimed += 1
    return claimed


def cmd_claim() -> None:
    """Claim all finished «Ожидаемый доход» missions on every tab, then return to the menu."""
    to_menu()
    d.tap("menu_missions", 2.5)
    total = 0
    for tab in range(MISSION_TABS):
        open_tab(tab)
        total += claim_visible()
    print(f"claim taps: {total} (rewards: {d.WORK}/loot*.png)")
    to_menu()


def cmd_promo() -> None:
    """Claim every reached «Уровень продвижения» reward: one tap on the first ready reward claims them all."""
    to_menu()
    d.tap("menu_promo", 2.5)
    d.tap("promo_first", 2)
    view = grab_view()
    if state(view) == "loot":
        print("loot:", parse.loot_text(ocr.view_text(view, "ocr_loot")))
        print(f"promotion rewards claimed: {d.save_view(view, 'loot_promo')}")
        d.tap("loot_close", 1.5)
    else:
        print("no promotion rewards to claim")
    to_menu()


def cmd_missions() -> None:
    """Print missions per tab (OCR): [+] ready to claim, [ ] in progress. Scrolls each list once."""
    to_menu()
    d.tap("menu_missions", 2.5)
    for tab in range(MISSION_TABS):
        open_tab(tab)
        view = grab_view()
        tab_y = MISSION_TAB_Y0 + tab * MISSION_TAB_STEP
        title = " ".join(r[4] for r in ocr.view_text(view, "ocr_tab")
                         if r[0] < parse.MISSION_TEXT_X0 and abs(parse.center(r)[1] - tab_y) < 45)
        seen: dict[str, str] = {}
        for page in range(MISSION_PAGES):
            for status, text in parse.mission_rows(ocr.view_text(view)):
                seen.setdefault(text, status)
            if page + 1 < MISSION_PAGES:
                d.run(f"drag {MISSION_SCROLL_FROM} {MISSION_SCROLL_TO} 600; wait 1.2")
                view = grab_view()
        print(f"== {title}")
        for text, status in seen.items():
            print(f"  {'[+]' if status == 'Получить' else '[ ]'} {text}")
    to_menu()


COMMANDS = {"claim": cmd_claim, "promo": cmd_promo, "missions": cmd_missions}
