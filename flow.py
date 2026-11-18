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
import readiness
import run_history
from screen import (check_notification, game_shop_cards, game_text, launch_button, NotificationVisible, NOTIFICATION_NOTICE,
                    BANNER_STATES, BOARD_STATES, CARD_DIALOGS, CONTINUE_ACTIONS, SELECT_DIALOGS, SEASON_DECISIONS, TWO_CARD_DIALOGS,
                    confirm_run_start, ensure_shop, game_banner_rows, grab_view, is_auto_on, print_banner, report, skip_banners,
                    state, view_from, wait_known)

FIGHT_TIMEOUT_S = 900  # A5 fights against high-HP enemies can run past 6 minutes
FIGHT_START_RETRIES = 3
FIGHT_START_TIMEOUT_S = 40
FIGHT_ATTACH_WAIT_S = 10
FIGHT_UNKNOWN_TIMEOUT_S = 45  # a cinematic may briefly hide the battle HUD
AUTO_MAX_TAPS = 4
START_UNKNOWN_TIMEOUT_S = 18
LOOK_SETTLE_S = 8
FINAL_TITLE_BOX = (300, 100, 1100, 300)
LOST_GREEN_RATIO = 0.6  # won: green ~0.8 of red (gold), lost: ~0.4 (red)
UNKNOWN_TEXT_LINES = 12
NEXT_STEP = {
    "notification": "hsr look",
    "armor_details": "hsr armor / hsr armor-reselect SLOT [PRICE] / hsr back",
    "armor_tutorial": "hsr armor",
    "rail_shop": "hsr rail-buy unlock|1|2|3|4; hsr back to close",
    "coin_tooltip": "hsr cont", "tea_meal": "hsr cont",
    "menu": "hsr start", "mode": "hsr start", "difficulty": "hsr start", "resume": "hsr start",
    "choice": "hsr pick N / hsr strategy-reroll N when free resets remain", "supply": "hsr supply N", "encounter": "hsr encounter 1|2", "expert": "hsr expert N",
    "chest": "hsr chest N", "contract": "hsr contract N", "companion": "hsr select [N]", "festivities": "hsr select [N]",
    "board": "hsr prep [MAX NAME...] / sell / place / craft / ready / fight", "shop": "hsr roll / buy, then hsr ready on the board",
    "notfull": "deploy more units (any board command cancels the warning), or HSR_FORCE=1 hsr fight",
    "result": "hsr cont", "stagemap": "hsr cont", "preview": "hsr cont", "invasion": "hsr cont",
    "final": "hsr finish", "rankprogress": "hsr finish", "rankup": "hsr finish", "summary": "hsr finish",
    "stats": "hsr finish", "unitpanel": "hsr back (or any board command)", "battle": "hsr fight (attaches)",
    "privilege": "hsr choose 1|2",
    "dream": "hsr dream N M", "protagonist": "hsr lead SLOT 1|2 or hsr lead-reroll 1|2", "tea": "hsr choose 1|2", "hack": "hsr choose 1|2", "wish": "hsr choose 1|2",
    "missions": "hsr claim / hsr back", "loot": "hsr back", "weekly": "hsr weekly / hsr back", "unknown": "read the screenshot, hsr text, add a template",
}
RUN_DECISIONS = (*BOARD_STATES, *CARD_DIALOGS, *SELECT_DIALOGS, *TWO_CARD_DIALOGS, "notfull", "result", "battle",
                 *SEASON_DECISIONS, "invasion")


def run_lost(view: Image.Image) -> bool:
    """The end-of-run screen has the same layout either way: gold for a win, red for «Испытание окончено»."""
    r, g, _ = np.asarray(view.crop(FINAL_TITLE_BOX), dtype=np.int16).reshape(-1, 3).mean(axis=0)
    return g < r * LOST_GREEN_RATIO


def force_fight() -> bool:
    return os.environ.get("HSR_FORCE", "").lower() in ("1", "true", "yes")


LEAD_BLOCK = "fight blocked: выберите протагониста — hsr lead-open, затем hsr lead SLOT 1|2"


def opens_protagonist(view):
    return launch_button(view) == "lead"


def cmd_lead_open():
    view = grab_view(fresh=True)
    current = state(view)
    if current == "shop":
        ensure_shop(False)
        view = grab_view(fresh=True)
        current = state(view)
    if current == "protagonist":
        look(view)
        return
    if current != "board":
        sys.exit(f"hsr lead-open: expected board, screen is {current}")
    kind = launch_button(view)
    if kind == "unknown":
        rows = game_text(view, "ocr_launch", (1190, 604, 1400, 710))
        kind = launch_button(view, rows)
    if kind != "lead":
        sys.exit("hsr lead-open: protagonist button not confirmed; hsr look")
    d.tap("to_battle", 1)
    panel = d.wait_until(lambda frame: state(frame) == "protagonist", 6)
    if panel is None:
        sys.exit("hsr lead-open: transition unknown; hsr look")
    look(panel)


def describe(current: str, view: Image.Image, *, live: bool = False) -> list[str]:
    """Human-readable lines for the current screen; uses OCR only where it adds information."""
    try:
        return game_details(current, view, live=live)
    except NotificationVisible:
        return [] if current in (*BANNER_STATES, "unknown") else [NOTIFICATION_NOTICE]


def game_details(current: str, view: Image.Image, *, live: bool = False) -> list[str]:
    if current == "notification":
        raise NotificationVisible()
    if current == "armor_details":
        import armor
        return armor.inspect(view).lines()
    if current == "battle":
        check_notification(view)
        return [f"auto-battle {'on' if is_auto_on(view) else 'off'}"]
    if current == "board":
        return board.board_report(view) + readiness.row_advice(view)
    if current == "shop":
        cards = game_shop_cards(view)
        return [f"gold {ocr.gold(view)} | " + " | ".join(f"{i}:{n or '-'}({c or '?'})" for i, (n, c) in enumerate(cards, 1))]
    if current in ("unknown", *BANNER_STATES):
        return [row[4] for row in game_banner_rows(current, view)[:UNKNOWN_TEXT_LINES]]
    if current not in (
        *CARD_DIALOGS, *SELECT_DIALOGS, *TWO_CARD_DIALOGS,
        "result", "rankprogress", "unitpanel", "loot", "protagonist", "dream", "rail_shop",
    ):
        check_notification(view)
        return []
    rows = game_text(view, "ocr_result" if current == "result" else "ocr_look")
    if current in CARD_DIALOGS:
        return [f"  {i}: {' | '.join(texts)}" for i, texts in enumerate(parse.dialog_cards(current, rows), 1)]
    if current in (*SELECT_DIALOGS, "dream"):
        return [f"  {i}: {' | '.join(texts)}" for i, texts in enumerate(parse.select_cards(rows), 1)]
    if current == "protagonist":
        return [f"  {i}: {' | '.join(card)}"
                for i, card in enumerate(parse.card_columns(rows, [203, 1192]), 1)]
    if current in TWO_CARD_DIALOGS:
        centres = [x for x, _ in TWO_CARD_DIALOGS[current][:2]]
        return [f"  {i}: {' | '.join(texts)}" for i, texts in enumerate(parse.card_columns(rows, centres), 1)]
    if current == "rail_shop":
        return [r[4] for r in sorted(rows, key=lambda r: (r[1], r[0])) if r[0] >= 210 and r[1] < 440]
    if current == "result":
        return run_history.record_result(view, rows).splitlines() if live else run_history.result_lines(rows, ())
    if current == "rankprogress":
        return [parse.rank_line(rows)]
    if current == "unitpanel":
        return [str(parse.unit_panel(rows))]
    if current == "loot":
        return [parse.loot_text(rows)]
    return []


def look(view: Image.Image | None = None, *, source: str | None = None) -> str:
    live = view is None
    view = view or grab_view()
    if live and state(view) == "unknown":
        view = d.wait_until(lambda v: state(v) != "unknown", LOOK_SETTLE_S, interval=0.5) or view
    current = state(view)
    try:
        lines = game_details(current, view, live=live)
    except NotificationVisible as error:
        print("notification")
        print(error)
        return "notification"
    if source is None:
        report(view)
    else:
        print(current, source)
    for line in lines:
        print(line)
    if current == "board" and opens_protagonist(view):
        print("next: hsr lead-open; then hsr lead SLOT 1|2 (fight blocked)")
    else:
        print(f"next: {NEXT_STEP.get(current, '?')}")
    return current


def cmd_state() -> None:
    view = grab_view()
    print(state(view), " ".join(f"{name}={score:.0f}" for score, name in d.match_templates(view)[:3]))


def cmd_look(*args: str) -> None:
    """Screen name, its content (cards, board readout, result, unit) and the suggested next command."""
    if not args:
        look()
        return
    if len(args) != 2 or args[0] != "--png":
        sys.exit("usage: hsr look [--png FILE]")
    with d.saved_profile(args[1]):
        _, view = view_from(args)
        look(view, source=args[1])


def cmd_cont() -> None:
    view = grab_view()
    current = state(view)
    if current not in CONTINUE_ACTIONS:
        sys.exit(f"nothing to continue on screen: {current}")
    if current == "result":
        print("result:", run_history.record_result(view))
    elif current not in BANNER_STATES:
        game_text(view, "ocr_continue")
    if current in BANNER_STATES:
        confirm_run_start(current)
        print_banner(current, view)
    d.tap(CONTINUE_ACTIONS[current], 2)
    if current == "tea_meal" and state(grab_view()) == "tea_meal":
        d.tap("tea_meal_apply", 2)
    skip_banners()
    look()


def begin_fight(*, retry: bool = False) -> str:
    """Attach to a running battle, or clear the board and press «К сражению». Never presses BACK mid-battle."""
    current = state(grab_view())
    if current == "protagonist":
        sys.exit("fight blocked: окно выбора открыто; hsr lead SLOT 1|2")
    if current == "unknown":
        current = wait_known(FIGHT_ATTACH_WAIT_S)  # cutscenes and loading read as unknown
    if current in ("unknown", "battle", "result", "final", "coin_tooltip",
                   *CARD_DIALOGS, *SELECT_DIALOGS, *TWO_CARD_DIALOGS, *SEASON_DECISIONS):
        return current
    if current == "notfull":
        if force_fight():
            board.require_shop_review()
        d.tap("notfull_confirm" if force_fight() else "notfull_cancel", 2)
        if not force_fight():
            sys.exit("board is not full: deploy more units, or rerun with HSR_FORCE=1")
        return current
    ensure_shop(False)  # clears layers; the open shop hides «К сражению»
    if board.find_orbs(grab_view()):
        print(f"ore orbs before the fight: {board.open_orbs()} presses")
    view = grab_view()
    rows = game_text(view, "ocr_preflight")
    chests = board.chest_slots(view, rows)
    if chests:
        sys.exit(f"unopened bench rewards at {', '.join(sorted(chests))}: open with hsr chests [ITEM ...], then retry")
    if track.confirm_hints():
        print("tracked synthesis confirmed (guide task)")
        ensure_shop(False)
        view = grab_view()
        rows = game_text(view, "ocr_preflight")
    current = state(view)
    if current == "board":
        kind = launch_button(view, rows)
        if kind == "lead":
            sys.exit(LEAD_BLOCK)
        if kind != "battle":
            sys.exit("fight blocked: надпись кнопки запуска не распознана; hsr look")
        ready = readiness.inspect_board(view, rows)
        for line in readiness.row_advice(view) + ready.lines():
            print(line)
        protagonist = opens_protagonist(view)
        if ready.projector and not force_fight():
            for target, owned, needed, _ in ready.promotions:
                name = ready.names.get(target, target)
                if (owned, needed) == (8, 9) and not protagonist:
                    x, y = ready.projector
                    sys.exit(f'{name} {owned}/{needed} → 3★. Примените Проектор командой hsr place {x},{y}:{target} '
                             'или начните бой с HSR_FORCE=1 hsr fight.')
        if not protagonist:
            board.require_shop_review()
            run_history.record_preflight(parse.board_status(rows), retry=retry)
        d.tap("to_battle", 4)
    return current


def cmd_fight() -> None:
    """Start the fight (or attach to a running one), keep auto-battle on, wait for the result, then look."""
    started = begin_fight() == "battle"
    auto_taps, auto_off_seen = 0, 0
    start_retries = FIGHT_START_RETRIES
    unknown_since = None
    start_deadline = time.monotonic() + FIGHT_START_TIMEOUT_S
    deadline = time.monotonic() + FIGHT_TIMEOUT_S
    while time.monotonic() < deadline:
        view = grab_view(fresh=True)
        current = state(view)
        now = time.monotonic()
        if current != "battle":
            auto_off_seen = 0
        if current == "unknown":
            if unknown_since is None:
                unknown_since = now
            if now - unknown_since >= FIGHT_UNKNOWN_TIMEOUT_S:
                sys.exit(f"unrecognised fight screen: {d.save_view(view, 'stuck')}; inspect with hsr look")
        else:
            unknown_since = None
        if not started and current in ("unknown", "board") and now >= start_deadline:
            if parse.find(game_text(view, "ocr_stuck"), "заполнена"):
                sys.exit("fight blocked: an ore unit is waiting with a full bench («Зона подготовки заполнена»): "
                         "hsr sell spares (it drops in), then hsr fight")
            sys.exit(f"fight did not start, screen: {current} {d.save_view(view, 'stuck')}")
        if current == "notfull":
            if force_fight():
                board.require_shop_review()
                d.tap("notfull_confirm", 3)
                continue
            d.tap("notfull_cancel", 1.5)
            sys.exit("board is not full: deploy more units, or rerun with HSR_FORCE=1")
        if current == "board" and not started and start_retries > 0:
            start_retries -= 1  # the first tap is lost when it lands on the «Этап подготовки» banner animation
            begin_fight(retry=True)
        elif current == "battle":
            started = True
            auto_off_seen = 0 if is_auto_on(view) else auto_off_seen + 1
            if auto_off_seen >= 2 and auto_taps < AUTO_MAX_TAPS:
                d.tap("battle_auto", 1)
                auto_taps += 1
                auto_off_seen = 0
        elif current == "coin_tooltip":
            d.tap("coin_tooltip_close", 1)
        elif current == "final":
            report(view, "final")
            lost = run_lost(view)
            run_history.record("final", "LOST" if lost else "WON")
            if lost:
                print("run LOST: «Испытание окончено» (HP ran out); next: hsr finish")
            else:
                print("run complete: final boss defeated; next: hsr finish")
            return
        elif current == "result":
            d.save_view(view, "result")
            print("result:", run_history.record_result(view))
            d.tap("result_continue", 2)
            skip_banners()
            look()
            return
        elif current != "unknown" and (current != "board" or started):
            look(view)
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
            print("rank:", parse.rank_line(game_text(view, "ocr_rank")))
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
        confirm_run_start(current)
        if current in RUN_DECISIONS:
            look(view)
            return
        if current in ("preview", "stagemap"):
            print_banner(current, view)
        if current == "unknown":
            if unknown_since is None:
                unknown_since = time.monotonic()
            elif time.monotonic() - unknown_since >= START_UNKNOWN_TIMEOUT_S:
                sys.exit(f"unrecognised start screen: {d.save_view(view, 'stuck')}; inspect with hsr look")
        else:
            unknown_since = None
        if current in actions:
            d.tap(actions[current], 2.5)
        elif current in back_screens:
            d.back(1.5)
        else:
            time.sleep(2)
    sys.exit(f"start timeout: {d.save_view(grab_view(), 'stuck')}")


COMMANDS = {
    "state": cmd_state, "look": cmd_look, "ready": readiness.cmd_ready, "cont": cmd_cont, "fight": cmd_fight, "lead-open": cmd_lead_open,
    "finish": cmd_finish, "start": cmd_start,
}
