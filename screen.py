"""Which screen is shown, and how to get back to a known one (board, shop, dialogs, banners)."""
import sys

import numpy as np
from PIL import Image

import device as d
import ocr
import parse

BOARD_STATES = ("board", "shop")
CARD_DIALOGS = ("choice", "supply", "encounter", "expert", "chest")
SELECT_DIALOGS = ("companion", "festivities")
BANNER_STATES = ("stagemap", "preview", "invasion")
CONTINUE_ACTIONS = {"result": "result_continue", "stagemap": "tap_continue", "preview": "preview_next",
                    "invasion": "invasion_continue", "final": "result_continue"}
SETTLED_STATES = (*BOARD_STATES, *CARD_DIALOGS, *SELECT_DIALOGS, *BANNER_STATES, "notfull")

SELECT_CENTER_X, SELECT_STEP_X, SELECT_CARD_Y = 778, 217, 230
PANEL_CLOSE_TRIES = 3
PAUSE_BOX = (1330, 34, 1366, 54)  # in-battle pause icon: two white bars with a dark gap
PAUSE_WHITE = 200
PAUSE_BAR_MAX_W = 5
PAUSE_GAP = (5, 14)
OFFFIELD_CENTER_X, OFFFIELD_STEP_X, OFFFIELD_Y = 700, 109.5, 566
EXTRA_BOX = (995, 525, 1060, 610)  # where the 7th off-field box sits; plain blue board when there are only 6
EXTRA_BOX_BLUE_MARGIN = 40


def grab_view() -> Image.Image:
    return d.to_view(d.grab())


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
    """Dialogs are drawn over the board, so a matching dialog template wins over board/shop."""
    if is_battle(view):
        return "battle"
    matches = [name.split("@")[0] for score, name in d.match_templates(view) if score <= d.TEMPLATE_MAX_DIFF]
    dialogs = [name for name in matches if name not in BOARD_STATES]
    return (dialogs or matches or ["unknown"])[0]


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


def close_layers() -> str:
    """Clear whatever sits on top of the board and return the screen underneath.

    Banners are tapped through, bond dialogs keep their pick, panels and tooltips close with BACK.
    Taps are unsafe for panels: with a panel open, b8 lands on «Подробнее» and b9 on «Продать».
    """
    current = state(grab_view())
    for _ in range(PANEL_CLOSE_TRIES):
        if current in BANNER_STATES:
            d.tap(CONTINUE_ACTIONS[current], 2)  # the invasion banner can drop in after the board appears
        elif current in SELECT_DIALOGS:
            resolve_select_dialog(current)
        elif current in ("unitpanel", "unknown"):
            d.back()
        else:
            break
        current = state(grab_view())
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


def skip_banners() -> str:
    """Tap through stage map, opponent preview and invasion banners: they never need a decision."""
    current = "unknown"
    for _ in range(len(BANNER_STATES) + 1):
        view = d.wait_until(lambda v: state(v) in SETTLED_STATES, 20)
        current = state(view) if view else "unknown"
        if current not in BANNER_STATES:
            return current
        d.tap(CONTINUE_ACTIONS[current], 2)
    return current


def offfield_slots(view: Image.Image) -> int:
    """6 off-field boxes normally; 7 when a bond unit such as Peppy takes an extra box on the right."""
    r, g, b = np.asarray(view.crop(EXTRA_BOX), dtype=np.int16).reshape(-1, 3).mean(axis=0)
    return 6 if b - r > EXTRA_BOX_BLUE_MARGIN else 7


def slot(token: str, view: Image.Image | None = None) -> str:
    """oN slots are centred in the row, so their x depends on the box count; other tokens pass through."""
    if not (token.startswith("o") and token[1:].isdigit()):
        return token
    count = offfield_slots(view or grab_view())
    x = OFFFIELD_CENTER_X + (int(token[1:]) - (count + 1) / 2) * OFFFIELD_STEP_X
    return f"{x:.0f},{OFFFIELD_Y}"


def slot_xy(token: str, view: Image.Image) -> tuple[float, float]:
    return d.resolve(slot(token, view), d.load_points())
