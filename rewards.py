"""Rewards outside a run: «Ожидаемый доход» missions and «Уровень продвижения»."""
import re
import sys
import time

import numpy as np

import device as d
import ocr
import parse
from screen import grab_view, state, wait_known

MISSION_TABS = 7
MISSION_TAB_X, MISSION_TAB_Y0, MISSION_TAB_STEP = 200, 150, 98
MISSION_PAGES = 2
MISSION_SCROLL_FROM, MISSION_SCROLL_TO = "880,780", "880,200"
CLAIM_MAX_TAPS = 10
MENU_SCREENS = ("missions", "promo", "databank", "bondlink", "guide")
QUEST_ICON_DX = 190  # jade icon relative to the quest text start
QUEST_DONE_MAX_SAT = 34  # done icons ~27, open ~41-46
QUEST_MAX_PAGES = 8
QUEST_SCROLL_FROM, QUEST_SCROLL_TO = "1000,560", "400,560"  # 600 px: every card is fully visible on some page
LOOT_WAIT_S = 6


def to_menu(timeout: float = 30) -> None:
    """Back out of mission and collection screens to the Currency Wars menu; refuse anywhere else.

    The back point (1347,55) is the stats icon on the board and sits in the battle's pause box,
    so it is only tapped on screens known to have the back arrow there.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = state(grab_view(fresh=True))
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
        d.run(f"tap {buttons[0][0]:.0f},{buttons[0][1]:.0f}; wait 1")
        view = d.wait_until(lambda v: state(v) == "loot", LOOT_WAIT_S) or grab_view()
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
    d.tap("promo_first", 1)
    view = d.wait_until(lambda v: state(v) == "loot", LOOT_WAIT_S) or grab_view()  # the reward popup animates in
    if state(view) == "loot":
        print("loot:", parse.loot_text(ocr.view_text(view, "ocr_loot")))
        print(f"promotion rewards claimed: {d.save_view(view, 'loot_promo')}")
        d.tap("loot_close", 1.5)
    else:
        print("no promotion rewards to claim")
    to_menu()


MISSION_MARKS = {"Получить": "[+]", "Получено": "[x]", "В процессе": "[ ]"}


def cmd_missions(*tabs: str) -> None:
    """Missions per tab (OCR): [+] ready, [x] claimed, [ ] in progress, [?] status not read.
    TABS = tab numbers 1-7 (default all); each list is scrolled once."""
    wanted = [d.to_int(t, "TAB", 1, MISSION_TABS) - 1 for t in tabs] or list(range(MISSION_TABS))
    to_menu()
    d.tap("menu_missions", 2.5)
    for tab in wanted:
        open_tab(tab)
        tab_y = MISSION_TAB_Y0 + tab * MISSION_TAB_STEP
        seen: dict[str, str] = {}
        title = ""
        for page in range(MISSION_PAGES):
            rows = ocr.view_text(grab_view(), "ocr_missions")
            if page == 0:
                title = " ".join(r[4] for r in rows
                                 if r[0] < parse.MISSION_TEXT_X0 and abs(parse.center(r)[1] - tab_y) < 45)
            for status, text in parse.mission_rows(rows):
                if seen.get(text, "?") == "?":
                    seen[text] = status
            if page + 1 < MISSION_PAGES:
                d.run(f"drag {MISSION_SCROLL_FROM} {MISSION_SCROLL_TO} 600; wait 1.2")
        print(f"== {tab + 1}. {title}")
        for text, status in seen.items():
            print(f"  {MISSION_MARKS.get(status, '[?]')} {text}")
    to_menu()


def quest_done(view, quest: parse.BondQuest) -> bool:
    """A finished quest has its reward icons greyed out under a check mark."""
    a = np.asarray(view.crop((quest.x + QUEST_ICON_DX, quest.y, quest.x + QUEST_ICON_DX + 55, quest.y + 55)),
                   dtype=np.int16)
    return float((a.max(axis=2) - a.min(axis=2)).mean()) < QUEST_DONE_MAX_SAT


def scan_bond_tab() -> dict[tuple[str, int, bool], bool]:
    """Scroll one «Соединение связи» tab to the end; (bond, level, A5) -> done."""
    found: dict[tuple[str, int, bool], bool] = {}
    stale = 0
    for _ in range(QUEST_MAX_PAGES):
        view = grab_view()
        new = 0
        for quest in parse.bond_quests(ocr.view_text(view, "ocr_quests")):
            key = (quest.bond, quest.level, quest.purple_gold)
            if key not in found:
                new += 1
            found[key] = found.get(key, False) or quest_done(view, quest)
        stale = stale + 1 if new == 0 else 0
        if stale >= 2:
            break
        d.run(f"drag {QUEST_SCROLL_FROM} {QUEST_SCROLL_TO} 900; wait 1.5")
    return found


def cmd_bondquests(*flags: str) -> None:
    """«Соединение связи» (20 jade each): open bond-threshold quests of both tabs. --all shows done and A5+ too."""
    show_all = "--all" in flags
    to_menu()
    d.tap("menu_bondlink", 2.5)
    total = [r[4] for r in ocr.view_text(grab_view(), "ocr_quests") if re.search(r"\d+\s*/\s*\d{3,}", r[4])]
    for tab, point in (("faction", "bondlink_faction"), ("path", "bondlink_path")):
        d.tap(point, 2)
        quests = scan_bond_tab()
        print(f"== {tab} bonds")
        for (bond, level, a5), done in sorted(quests.items()):
            if show_all or not (done or a5):
                print(f"  {'[x]' if done else '[ ]'} {bond}-{level}{' (A5+)' if a5 else ''}")
    print(f"jade from bond quests: {total[0] if total else '?'}")
    to_menu()


COMMANDS = {"claim": cmd_claim, "promo": cmd_promo, "missions": cmd_missions, "bondquests": cmd_bondquests}
