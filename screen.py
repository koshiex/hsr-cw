"""Which screen is shown, and how to get back to a known one (board, shop, dialogs, banners)."""
import sys

import numpy as np
from PIL import Image

import device as d
import ocr
import parse

BOARD_STATES = ("board", "shop")
CARD_DIALOGS = ("choice", "supply", "encounter", "expert", "chest", "contract")
SELECT_DIALOGS = ("companion", "festivities")
# Two-card choices with «Выбрать»: card centres and the confirm button (view coordinates).
TWO_CARD_DIALOGS = {
    "hack": ((545, 260), (1010, 260), (1183, 541)),  # Silver Wolf 999 «Я стану дизайнером игр»
    "wish": ((448, 300), (1108, 300), (1190, 578)),  # Грааль судьбы «Испытания желаний»
}
BANNER_STATES = ("stagemap", "preview", "invasion")
CONTINUE_ACTIONS = {"result": "result_continue", "stagemap": "tap_continue", "preview": "preview_next",
                    "invasion": "invasion_continue", "final": "result_continue"}
SETTLED_STATES = (*BOARD_STATES, *CARD_DIALOGS, *SELECT_DIALOGS, *TWO_CARD_DIALOGS, *BANNER_STATES, "notfull")

SELECT_CENTER_X, SELECT_STEP_X, SELECT_CARD_Y = 778, 217, 230
PANEL_CLOSE_TRIES = 3
GUARD_PREFIX = "guard_"
SHOP_BUTTON_GUARD = "guard_shopbtn"
UNKNOWN_SETTLE_S = 5  # animations and toggles pass through "unknown"; wait before treating it as a layer
BANNER_TEXT_MAX = 400
PAUSE_BOX = (1330, 34, 1366, 54)  # in-battle pause icon: two white bars with a dark gap
PAUSE_WHITE = 200
PAUSE_BAR_MAX_W = 5
PAUSE_GAP = (5, 14)
OFFFIELD_CENTER_X, OFFFIELD_STEP_X, OFFFIELD_Y = 700, 109.5, 566
EXTRA_BOX = (995, 525, 1060, 610)  # where the 7th off-field box sits; plain blue board when there are only 6
EXTRA_BOX_BLUE_MARGIN = 40
TRACKING_BANNER_BOX = (1045, 98, 1295, 124)  # «Отслеживаемая экипировка» over the item column
TRACKING_BANNER_MIN_PX = 80  # white text pixels: ~230 with the banner, 0 without
TRACKING_SHIFT_Y = 18


def grab_view(fresh: bool = False) -> Image.Image:
    return d.to_view(d.grab(fresh))


def view_from(args: tuple[str, ...]) -> tuple[list[str], Image.Image]:
    """Strip "--png FILE" from ARGS; the view is that file at view size, or a live screenshot."""
    rest = list(args)
    if "--png" not in rest:
        return rest, grab_view()
    i = rest.index("--png")
    if i + 1 >= len(rest):
        sys.exit("--png needs a file")
    view = Image.open(rest[i + 1]).convert("RGB")
    del rest[i:i + 2]
    return rest, view if view.width == d.VIEW_W else d.to_view(view)


def is_battle(view: Image.Image) -> bool:
    """The pause icon, not a single pixel: a white settings screen used to read as a battle."""
    box = np.asarray(view.crop(PAUSE_BOX), dtype=np.int16).min(axis=2)
    white_cols = (box > PAUSE_WHITE).mean(axis=0) > 0.6
    runs, start = [], None
    for i, is_white in enumerate([*white_cols, False]):
        if is_white and start is None:
            start = i
        elif not is_white and start is not None:
            runs.append((start, i))
            start = None
    if len(runs) != 2:
        return False
    (a0, a1), (b0, b1) = runs
    return a1 - a0 <= PAUSE_BAR_MAX_W and b1 - b0 <= PAUSE_BAR_MAX_W and PAUSE_GAP[0] <= b0 - a1 <= PAUSE_GAP[1]


def is_auto_on(view: Image.Image) -> bool:
    r, g, b = d.pixel(view, 1255, 42)
    return r > 200 and g > 180 and b < 185 and r - b > 45


def state(view: Image.Image) -> str:
    """Dialogs are drawn over the board, so a matching dialog template wins over board/shop.

    The «Вне поля» label that identifies the board stays visible under panels and dialogs, so "board"
    also needs the «Магазин» button (guard template): an unrecognised overlay is "unknown", not "board",
    and nothing taps the shop point while «Продать» sits there.
    """
    if is_battle(view):
        return "battle"
    scores = d.match_templates(view)
    guards = {name: score for score, name in scores if name.startswith(GUARD_PREFIX)}
    matches = [name.split("@")[0] for score, name in scores
               if score <= d.TEMPLATE_MAX_DIFF and not name.startswith(GUARD_PREFIX)]
    dialogs = [name for name in matches if name not in BOARD_STATES]
    current = (dialogs or matches or ["unknown"])[0]
    if current == "board" and guards.get(SHOP_BUTTON_GUARD, 0) > d.TEMPLATE_MAX_DIFF:
        return "unknown"
    return current


def board_label_visible(view: Image.Image) -> bool:
    """The «Вне поля» label alone: the board is underneath, possibly under an unrecognised overlay."""
    return any(name == "board" and score <= d.TEMPLATE_MAX_DIFF for score, name in d.match_templates(view))


def report(view: Image.Image | None = None, name: str = "s") -> str:
    view = view or grab_view()
    current = state(view)
    print(current, d.save_view(view, name))
    return current


def settle_after(timeout: float = 20) -> None:
    view = d.wait_until(lambda v: state(v) in SETTLED_STATES, timeout)
    report(view)


def resolve_select_dialog(current: str) -> None:
    """Keep the current bond pick; with no pick yet «Выбрать» is disabled, so take the first card."""
    d.tap(f"{current}_pick", 1.5)
    if state(grab_view()) != current:
        print(f"{current} dialog: kept the current pick")
        return
    count = max(1, len(parse.find(ocr.view_text(grab_view(), "ocr_select"), "Подробнее")))
    print(f"{current} dialog: no pick yet, taking card 1 of {count}")
    x = SELECT_CENTER_X + (1 - (count + 1) / 2) * SELECT_STEP_X
    d.run(f"tap {x:.0f},{SELECT_CARD_Y}; wait 0.8; tap {current}_pick; wait 1.5")


def wait_known(timeout: float = UNKNOWN_SETTLE_S) -> str:
    """Poll while the screen reads "unknown" (animation, toggle, cutscene) and return the first known state."""
    view = d.wait_until(lambda v: state(v) != "unknown", timeout, interval=0.5)
    return state(view) if view else "unknown"


def close_layers() -> str:
    """Clear whatever sits on top of the board and return the screen underneath.

    Banners are tapped through (their text is printed), bond dialogs keep their pick, the «not full»
    warning is cancelled, panels close with BACK. A screen that stays "unknown" after a short wait is
    treated as a tooltip and gets one BACK; a battle is never touched.
    Taps are unsafe for panels: with a panel open, b8 lands on «Подробнее» and b9 on «Продать».
    """
    current = state(grab_view())
    backs = 0
    for _ in range(PANEL_CLOSE_TRIES):
        if current == "unknown":
            current = wait_known()
        if current in BANNER_STATES:
            print_banner(current)
            d.tap(CONTINUE_ACTIONS[current], 2)  # the invasion banner can drop in after the board appears
        elif current in SELECT_DIALOGS:
            resolve_select_dialog(current)
        elif current in TWO_CARD_DIALOGS:
            report()
            sys.exit(f"{current} dialog open: hsr look shows both cards, then hsr choose 1|2")
        elif current == "notfull":
            d.tap("notfull_cancel", 1.5)
        elif current == "unitpanel" or (current == "unknown" and backs == 0):
            d.back()
            backs += 1
        else:
            break
        current = state(grab_view())
    return current


def print_banner(current: str) -> None:
    """Stage map, opponent preview and invasion banners carry opponents and affixes: print before tapping."""
    rows = ocr.view_text(grab_view(), "ocr_banner")
    text = " ".join(r[4] for r in sorted(rows, key=lambda r: (r[1], r[0])) if len(r[4]) > 2)
    print(f"{current}: {text[:BANNER_TEXT_MAX]}")


def ensure_shop(is_open: bool) -> None:
    for _ in range(3):
        current = close_layers()
        if current not in BOARD_STATES:
            sys.exit(f"not on the board screen: {current}")
        if (current == "shop") == is_open:
            return
        d.tap("shop", 1.3)
    sys.exit("could not toggle the shop")


def skip_banners() -> str:
    """Tap through stage map, opponent preview and invasion banners, printing each one first.

    No restart command exists yet, so the printed affixes are information for the next decisions.
    """
    current = "unknown"
    for _ in range(len(BANNER_STATES) + 1):
        view = d.wait_until(lambda v: state(v) in SETTLED_STATES, 20)
        current = state(view) if view else "unknown"
        if current not in BANNER_STATES:
            return current
        print_banner(current)
        d.tap(CONTINUE_ACTIONS[current], 2)
    return current


def offfield_slots(view: Image.Image) -> int:
    """6 off-field boxes normally; 7 when a bond unit such as Peppy takes an extra box on the right."""
    r, g, b = np.asarray(view.crop(EXTRA_BOX), dtype=np.int16).reshape(-1, 3).mean(axis=0)
    return 6 if b - r > EXTRA_BOX_BLUE_MARGIN else 7


def tracking_banner(view: Image.Image) -> bool:
    """«Отслеживаемая экипировка» above the item column pushes the whole column down."""
    a = np.asarray(view.crop(TRACKING_BANNER_BOX), dtype=np.int16)
    return int((a.min(axis=2) > 200).sum()) >= TRACKING_BANNER_MIN_PX


def slot(token: str, view: Image.Image | None = None) -> str:
    """oN slots are centred in the row, so their x depends on the box count; eN slots move down under the
    tracked-equipment banner; other tokens pass through."""
    if (token.startswith("e") and token[1:].isdigit()) or token == "wrench":
        if not tracking_banner(view or grab_view()):
            return token
        x, y = d.resolve(token, d.load_points())
        return f"{x:.0f},{y + TRACKING_SHIFT_Y:.0f}"
    if not (token.startswith("o") and token[1:].isdigit()):
        return token
    count = offfield_slots(view or grab_view())
    x = OFFFIELD_CENTER_X + (int(token[1:]) - (count + 1) / 2) * OFFFIELD_STEP_X
    return f"{x:.0f},{OFFFIELD_Y}"


def slot_xy(token: str, view: Image.Image) -> tuple[float, float]:
    return d.resolve(slot(token, view), d.load_points())
