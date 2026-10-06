"""Run flow: what is on screen and what to do next, fights, banners, start and finish of a run."""
import os
import sys
import time

import numpy as np
from PIL import Image

import board
import device as d
import track
import ocr
import parse
from screen import (BOARD_STATES, CARD_DIALOGS, CONTINUE_ACTIONS, SELECT_DIALOGS, SETTLED_STATES, TWO_CARD_DIALOGS,
                    board_label_visible, ensure_shop, grab_view, is_auto_on, print_banner, report, skip_banners,
                    state, view_from, wait_known)

FIGHT_TIMEOUT_S = 900  # A5 fights against high-HP enemies can run past 6 minutes
FIGHT_START_RETRIES = 3
FIGHT_START_TIMEOUT_S = 40
FIGHT_ATTACH_WAIT_S = 10
AUTO_MAX_TAPS = 4
START_UNKNOWN_BACK_S = 6
LOOK_SETTLE_S = 8
FINAL_TITLE_BOX = (300, 100, 1100, 300)
LOST_GREEN_RATIO = 0.6  # won: green ~0.8 of red (gold), lost: ~0.4 (red)
UNKNOWN_TEXT_LINES = 12
NEXT_STEP = {
    "menu": "hsr start", "mode": "hsr start", "difficulty": "hsr start", "resume": "hsr start",
    "choice": "hsr pick N", "supply": "hsr supply N", "encounter": "hsr encounter 1|2", "expert": "hsr expert N",
    "chest": "hsr chest N", "contract": "hsr contract N", "companion": "hsr select [N]", "festivities": "hsr select [N]",
    "board": "hsr prep [MAX NAME...] / sell / place / craft / fight", "shop": "hsr roll / buy, then hsr fight",
    "notfull": "deploy more units (any board command cancels the warning), or HSR_FORCE=1 hsr fight",
    "result": "hsr cont", "stagemap": "hsr cont", "preview": "hsr cont", "invasion": "hsr cont",
    "final": "hsr finish", "rankprogress": "hsr finish", "rankup": "hsr finish", "summary": "hsr finish",
    "stats": "hsr finish", "unitpanel": "hsr back (or any board command)", "battle": "hsr fight (attaches)",
    "hack": "hsr choose 1|2", "wish": "hsr choose 1|2",
    "missions": "hsr claim / hsr back", "loot": "hsr back", "weekly": "hsr weekly / hsr back", "unknown": "read the screenshot, hsr text, add a template",
}
RUN_DECISIONS = (*BOARD_STATES, *CARD_DIALOGS, *SELECT_DIALOGS, *TWO_CARD_DIALOGS, "notfull", "result", "battle",
                 "invasion")


def run_lost(view: Image.Image) -> bool:
    """The end-of-run screen has the same layout either way: gold for a win, red for «Испытание окончено»."""
    r, g, _ = np.asarray(view.crop(FINAL_TITLE_BOX), dtype=np.int16).reshape(-1, 3).mean(axis=0)
    return g < r * LOST_GREEN_RATIO


def force_fight() -> bool:
    return os.environ.get("HSR_FORCE", "").lower() in ("1", "true", "yes")


def describe(current: str, view: Image.Image) -> list[str]:
    """Human-readable lines for the current screen; uses OCR only where it adds information."""
    if current == "battle":
        return [f"auto-battle {'on' if is_auto_on(view) else 'off'}"]
    if current == "board":
        return board.board_report(view)
    if current == "shop":
        cards = ocr.shop_cards(view)
        return [f"gold {ocr.gold(view)} | " + " | ".join(f"{i}:{n or '-'}({c or '?'})" for i, (n, c) in enumerate(cards, 1))]
    rows = ocr.view_text(view, "ocr_look")
    if current in CARD_DIALOGS:
        return [f"  {i}: {' | '.join(texts)}" for i, texts in enumerate(parse.dialog_cards(current, rows), 1)]
    if current in SELECT_DIALOGS:
        return [f"  {i}: {' | '.join(texts)}" for i, texts in enumerate(parse.select_cards(rows), 1)]
    if current in TWO_CARD_DIALOGS:
        centres = [x for x, _ in TWO_CARD_DIALOGS[current][:2]]
        return [f"  {i}: {' | '.join(texts)}" for i, texts in enumerate(parse.card_columns(rows, centres), 1)]
    if current == "result":
        return [parse.result_summary(rows)]
    if current == "rankprogress":
        return [parse.rank_line(rows)]
    if current == "unitpanel":
        return [str(parse.unit_panel(rows))]
    if current == "loot":
        return [parse.loot_text(rows)]
    if current in ("unknown", "preview", "invasion", "stagemap"):
        return [r[4] for r in sorted(rows, key=lambda r: (r[1], r[0]))[:UNKNOWN_TEXT_LINES]]
    return []


def look(view: Image.Image | None = None) -> str:
    live = view is None
    view = view or grab_view()
    if live and state(view) == "unknown" and wait_known(LOOK_SETTLE_S) != "unknown":
        d.invalidate()  # the cached frame is the unknown one: take a new, settled frame
        view = grab_view()  # transitions (shop sliding in, banners) read as unknown for a moment
    current = report(view)
    for line in describe(current, view):
        print(line)
    print(f"next: {NEXT_STEP.get(current, '?')}")
    return current


def cmd_state() -> None:
    view = grab_view()
    print(state(view), " ".join(f"{name}={score:.0f}" for score, name in d.match_templates(view)[:3]))


def cmd_look(*args: str) -> None:
    """Screen name, its content (cards, board readout, result, unit) and the suggested next command."""
    rest, view = view_from(args)
    if rest:
        sys.exit("usage: hsr look [--png FILE]")
    look(view)


def cmd_cont() -> None:
    current = state(grab_view())
    if current not in CONTINUE_ACTIONS:
        sys.exit(f"nothing to continue on screen: {current}")
    if current in ("stagemap", "preview", "invasion"):
        print_banner(current)
    d.tap(CONTINUE_ACTIONS[current], 2)
    skip_banners()
    look()


def begin_fight() -> None:
    """Attach to a running battle, or clear the board and press «К сражению». Never presses BACK mid-battle."""
    current = state(grab_view())
    if current == "unknown":
        current = wait_known(FIGHT_ATTACH_WAIT_S)  # cutscenes and loading read as unknown
    if current == "unknown" and not board_label_visible(grab_view()):
        return  # no board underneath: a battle cutscene; attach and wait
    if current in ("battle", "result", "final"):
        return
    if current == "notfull":
        d.tap("notfull_confirm" if force_fight() else "notfull_cancel", 2)
        if not force_fight():
            sys.exit("board is not full: deploy more units, or rerun with HSR_FORCE=1")
        return
    ensure_shop(False)  # clears layers; the open shop hides «К сражению»
    if board.find_orbs(grab_view()):
        print(f"ore orbs before the fight: {board.open_orbs()} presses")  # unopened ore is lost gold and items
    if track.confirm_hints():
        print("tracked synthesis confirmed (guide task)")
        ensure_shop(False)
    d.tap("to_battle", 4)


def cmd_fight() -> None:
    """Start the fight (or attach to a running one), keep auto-battle on, wait for the result, then look."""
    begin_fight()
    auto_taps, auto_off_seen = 0, 0
    start_retries = FIGHT_START_RETRIES
    started = False
    start_deadline = time.monotonic() + FIGHT_START_TIMEOUT_S
    deadline = time.monotonic() + FIGHT_TIMEOUT_S
    while time.monotonic() < deadline:
        view = grab_view(fresh=True)
        current = state(view)
        # Ultimate cutscenes hide the pause icon, so an unknown screen counts as "started"; known dialogs do not.
        started = started or current not in SETTLED_STATES
        if not started and time.monotonic() > start_deadline:
            if parse.find(ocr.view_text(view, "ocr_stuck"), "заполнена"):
                sys.exit("fight blocked: an ore unit is waiting with a full bench («Зона подготовки заполнена»): "
                         "hsr sell spares (it drops in), then hsr fight")
            sys.exit(f"fight did not start, screen: {current} {d.save_view(view, 'stuck')}")
        if current == "notfull":
            if force_fight():
                d.tap("notfull_confirm", 3)
                continue
            d.tap("notfull_cancel", 1.5)
            sys.exit("board is not full: deploy more units, or rerun with HSR_FORCE=1")
        if current in BOARD_STATES and start_retries > 0:
            start_retries -= 1  # the first tap is lost when it lands on the «Этап подготовки» banner animation
            d.tap("to_battle", 4)
        elif current == "battle" and not is_auto_on(view):
            auto_off_seen += 1  # the icon is dim during intros: toggle only after two "off" reads in a row
            if auto_off_seen >= 2 and auto_taps < AUTO_MAX_TAPS:
                d.tap("battle_auto", 1)
                auto_taps += 1
                auto_off_seen = 0
        elif current == "battle":
            auto_off_seen = 0
        elif current == "final":
            report(view, "final")
            if run_lost(view):
                print("run LOST: «Испытание окончено» (HP ran out); next: hsr finish")
            else:
                print("run complete: final boss defeated; next: hsr finish")
            return
        elif current == "result":
            d.save_view(view, "result")
            print("result:", parse.result_summary(ocr.view_text(view, "ocr_result")))
            d.tap("result_continue", 2)
            skip_banners()
            look()
            return
        time.sleep(3)
    sys.exit(f"fight timeout: {d.save_view(grab_view(), 'stuck')}")


def cmd_finish() -> None:
    """After the final boss: through result, rank progress, rank-up, summary and stats screens to the menu."""
    actions = {"final": "result_continue", "rankprogress": "summary_next", "rankup": "rankup_next",
               "summary": "summary_next", "stats": "stats_exit"}
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        view = grab_view(fresh=True)
        current = state(view)
        if current == "menu":
            report(view)
            return
        if current == "rankprogress":
            print("rank:", parse.rank_line(ocr.view_text(view, "ocr_rank")))
        if current in ("rankprogress", "summary", "stats"):
            d.save_view(view, current)
        if current in actions:
            d.tap(actions[current], 3)
        else:
            time.sleep(2)
    sys.exit(f"finish timeout: {d.save_view(grab_view(), 'stuck')}")


def cmd_start() -> None:
    """From the Currency Wars menu to the first decision of a Standard run, or resume a saved run.

    Opponent previews and banners are printed before they are passed: they carry the run's affixes.
    """
    actions = {"menu": "menu_launch", "mode": "mode_standard_go", "difficulty": "difficulty_start",
               "resume": "resume_continue", "preview": "preview_next", "stagemap": "tap_continue",
               "loot": "loot_close"}
    back_screens = ("missions", "promo", "databank", "bondlink", "guide", "weekly", "perks")
    deadline = time.monotonic() + 120
    unknown_since = None
    while time.monotonic() < deadline:
        view = grab_view(fresh=True)
        current = state(view)
        if current in RUN_DECISIONS:
            look(view)
            return
        if current in ("preview", "stagemap"):
            print_banner(current)
        unknown_since = (unknown_since or time.monotonic()) if current == "unknown" else None
        if current in actions:
            d.tap(actions[current], 2.5)
        elif current in back_screens or (unknown_since and time.monotonic() - unknown_since > START_UNKNOWN_BACK_S):
            d.back(1.5)  # menu sub-screens and popups (rules, tooltips) close with BACK outside a run
            unknown_since = None
        else:
            time.sleep(2)
    sys.exit(f"start timeout: {d.save_view(grab_view(), 'stuck')}")


COMMANDS = {
    "state": cmd_state, "look": cmd_look, "cont": cmd_cont, "fight": cmd_fight,
    "finish": cmd_finish, "start": cmd_start,
}
