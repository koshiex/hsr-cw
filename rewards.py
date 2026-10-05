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
MENU_SCREENS = ("missions", "promo", "databank", "bondlink", "guide", "perks")
QUEST_ICON_DX = 190  # jade icon relative to the quest text start
QUEST_DONE_MAX_SAT = 34  # done icons ~27, open ~41-46
QUEST_MAX_PAGES = 8
QUEST_SCROLL_FROM, QUEST_SCROLL_TO = "1000,560", "400,560"  # 600 px: every card is fully visible on some page
QUEST_BADGE_BOX = (205, -15, 35, 35)  # red «!» on the jade icon, relative to the quest text start
QUEST_BADGE_MIN_RED = 0.1  # badge ~0.22, plain icons 0
QUEST_MAX_CLAIMS = 6
LOOT_WAIT_S = 6
PROMO_BADGE_BAND = (0, 675, 1400, 712)  # the reward row scrolls to the current level: find ready ones by badge
PROMO_BADGE_TO_CARD_DX, PROMO_CARD_Y = -27, 720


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
        elif current == "weekly":
            d.back(1.5)  # a panel over the menu, no back arrow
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


def promo_badges(view) -> list[float]:
    """x of the red «!» badges on ready rewards (top-right corner of each reward card)."""
    x0, y0, x1, y1 = PROMO_BADGE_BAND
    a = np.asarray(view.crop((x0, y0, x1, y1)), dtype=np.int16)
    cols = np.nonzero(((a[..., 0] > 190) & (a[..., 1] < 80) & (a[..., 2] < 80)).any(axis=0))[0]
    groups: list[list[int]] = []
    for c in cols:
        if groups and c - groups[-1][-1] <= 3:
            groups[-1].append(int(c))
        else:
            groups.append([int(c)])
    return [x0 + (g[0] + g[-1]) / 2 for g in groups]


def cmd_promo() -> None:
    """Claim every reached «Уровень продвижения» reward: one tap on the first ready reward claims them all."""
    to_menu()
    d.tap("menu_promo", 2.5)
    badges = promo_badges(grab_view())
    if not badges:
        print("no promotion rewards to claim")
        to_menu()
        return
    d.run(f"tap {badges[0] + PROMO_BADGE_TO_CARD_DX:.0f},{PROMO_CARD_Y}; wait 1")
    view = d.wait_until(lambda v: state(v) == "loot", LOOT_WAIT_S) or grab_view()  # the reward popup animates in
    if state(view) == "loot":
        print("loot:", parse.loot_text(ocr.view_text(view, "ocr_loot")))
        print(f"promotion rewards claimed: {d.save_view(view, 'loot_promo')}")
        d.tap("loot_close", 1.5)
    else:
        print("no promotion rewards to claim")
    to_menu()


def cmd_weekly() -> None:
    """«Награды за очки»: weekly point milestones (jade, a Star Rail Pass) under «Очки» on the menu."""
    to_menu()
    d.tap("menu_weekly", 2.5)
    rows = ocr.view_text(grab_view(), "ocr_weekly")
    points = next((r[4] for r in rows if re.search(r"\d+\s*/\s*18000", r[4])), "?")
    hits = parse.find(rows, "Получить")
    if not hits:
        print(f"weekly points {points}: nothing to claim")
    else:
        x, y = parse.center(hits[0])
        d.run(f"tap {x:.0f},{y:.0f}; wait {LOOT_WAIT_S / 2}")
        view = grab_view()
        print(f"weekly points {points}; loot: {parse.loot_text(ocr.view_text(view, 'ocr_loot'))}")
        d.save_view(view, "loot_weekly")
        d.tap("loot_close", 1.5)
    to_menu()


MISSION_MARKS = {"Получить": "[+]", "Получено": "[x]", "В процессе": "[ ]"}
MISSION_DIM_TEXT_MAX = 215  # claimed cards have grey text (~165), open ones white (255)
MISSION_STATUS_X0, MISSION_STATUS_X1 = 1180, 1330
MISSION_LABEL_MIN = 150  # «В процессе» label ~215, check-mark area of a claimed card ~70


def bright(view, box: tuple[int, int, int, int]) -> float:
    """Brightness of the whitest text in a box (min channel, so yellow buttons do not count as white)."""
    a = np.asarray(view.crop(box), dtype=np.int16)
    return float(np.percentile(a.min(axis=2), 99.5)) if a.size else 0.0


def mission_status(view, top: int, bottom: int) -> str:
    """Status of a card whose label OCR missed: grey text = claimed, a white label = in progress."""
    if bright(view, (parse.MISSION_TEXT_X0, top, parse.MISSION_TEXT_X1, bottom)) < MISSION_DIM_TEXT_MAX:
        return "Получено"
    middle = (top + bottom) // 2
    if bright(view, (MISSION_STATUS_X0, middle - 20, MISSION_STATUS_X1, middle + 20)) > MISSION_LABEL_MIN:
        return "В процессе"
    return "?"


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
            view = grab_view()
            rows = ocr.view_text(view, "ocr_missions")
            if page == 0:
                title = " ".join(r[4] for r in rows
                                 if r[0] < parse.MISSION_TEXT_X0 and abs(parse.center(r)[1] - tab_y) < 45)
            for status, text, top, bottom in parse.mission_cards(rows):
                if status == "?":
                    status = mission_status(view, top, bottom)
                # A card cut by the screen edge reads as the start or the end of the full text on the other page.
                if any(other != text and (other.endswith(text) or other.startswith(text)) for other in seen):
                    continue
                for cut in [other for other in seen if other != text and (text.endswith(other) or text.startswith(other))]:
                    del seen[cut]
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


def quest_claimable(view, quest: parse.BondQuest) -> bool:
    """A finished, unclaimed quest has a red «!» badge on its jade icon (fully visible icons only)."""
    dx, dy, w, h = QUEST_BADGE_BOX
    if quest.x + dx + w > d.VIEW_W:
        return False
    a = np.asarray(view.crop((quest.x + dx, quest.y + dy, quest.x + dx + w, quest.y + dy + h)), dtype=np.int16)
    red = (a[..., 0] > 190) & (a[..., 1] < 90) & (a[..., 2] < 90)
    return float(red.mean()) > QUEST_BADGE_MIN_RED


def claim_ready_quests() -> list[parse.BondQuest]:
    """Claim the visible finished quests (one tap claims a whole card); return the quests left on the page."""
    for _ in range(QUEST_MAX_CLAIMS):
        view = grab_view()
        quests = parse.bond_quests(ocr.view_text(view, "ocr_quests"))
        ready = [q for q in quests if quest_claimable(view, q)]
        if not ready:
            return quests
        quest = ready[0]
        d.run(f"tap {quest.x + QUEST_ICON_DX + 25},{quest.y + 20}; wait 1")
        loot = d.wait_until(lambda v: state(v) == "loot", LOOT_WAIT_S)
        if loot is None:
            sys.exit(f"bond quest reward did not open: {d.save_view(grab_view(), 'stuck')}")
        print(f"claimed {quest.bond}: {parse.loot_text(ocr.view_text(loot, 'ocr_loot'))}")
        d.tap("loot_close", 1.5)
    return parse.bond_quests(ocr.view_text(grab_view(), "ocr_quests"))


def scan_bond_tab() -> dict[tuple[str, int, bool], bool]:
    """Scroll one «Соединение связи» tab to the end, claiming finished quests; (bond, level, A5) -> done."""
    found: dict[tuple[str, int, bool], bool] = {}
    stale = 0
    for _ in range(QUEST_MAX_PAGES):
        quests = claim_ready_quests()
        view = grab_view()
        new = 0
        for quest in quests:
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
    """«Соединение связи» (20 jade each): claim finished quests, list open ones of both tabs.
    --all shows done and A5+ too."""
    show_all = "--all" in flags
    to_menu()
    d.tap("menu_bondlink", 2.5)
    for tab, point in (("faction", "bondlink_faction"), ("path", "bondlink_path")):
        d.tap(point, 2)
        quests = scan_bond_tab()
        print(f"== {tab} bonds")
        for (bond, level, a5), done in sorted(quests.items()):
            if show_all or not (done or a5):
                print(f"  {'[x]' if done else '[ ]'} {bond}-{level}{' (A5+)' if a5 else ''}")
    total = [r[4] for r in ocr.view_text(grab_view(), "ocr_quests") if re.search(r"\d+\s*/\s*\d{3,}", r[4])]
    print(f"jade from bond quests: {total[0] if total else '?'}")
    to_menu()


COMMANDS = {"claim": cmd_claim, "promo": cmd_promo, "weekly": cmd_weekly, "missions": cmd_missions,
            "bondquests": cmd_bondquests}
