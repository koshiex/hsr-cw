"""Which screen is shown, and how to get back to a known one (board, shop, dialogs, banners)."""
import re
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
    "privilege": ((624, 205), (900, 205), (1170, 467)),
    "tea": ((247, 736), (1153, 736), None),  # Закулисное чаепитие: buttons apply immediately
    "hack": ((545, 260), (1010, 260), (1183, 541)),  # Silver Wolf 999 «Я стану дизайнером игр»
    "wish": ((448, 300), (1108, 300), (1190, 578)),  # Грааль судьбы «Испытания желаний»
}
BANNER_STATES = ("stagemap", "preview", "invasion")
CONTINUE_ACTIONS = {"result": "result_continue", "stagemap": "tap_continue", "preview": "preview_next",
                    "invasion": "invasion_continue", "final": "result_continue",
                    "coin_tooltip": "coin_tooltip_close", "tea_meal": "tea_meal_confirm"}
SEASON_DECISIONS = ("protagonist", "dream", "tea_meal", "rail_shop", "armor_details", "armor_tutorial")
SETTLED_STATES = (*BOARD_STATES, *CARD_DIALOGS, *SELECT_DIALOGS, *TWO_CARD_DIALOGS, *BANNER_STATES,
                  *SEASON_DECISIONS, "notfull")

SELECT_CENTER_X, SELECT_STEP_X, SELECT_CARD_Y = 778, 217, 230
PANEL_CLOSE_TRIES = 3
GUARD_PREFIX = "guard_"
SHOP_BUTTON_GUARD = "guard_shopbtn"
UNKNOWN_SETTLE_S = 5  # animations and toggles pass through "unknown"; wait before treating it as a layer
BANNER_TEXT_MAX = 400
UNKNOWN_GAME_LABELS = frozenset(("подтвердить", "отменить", "выбрать", "продолжить", "закрыть", "подробнее",
                                 "нажмите, чтобы продолжить", "к сражению", "зона подготовки заполнена",
                                 "выберите протагониста", "этап подготовки", "покупка опыта"))
NOTIFICATION_CONTROLS = frozenset(("ответить", "отметить как прочитанное", "пометить как прочитанное",
                                   "очистить все", "управление уведомлениями", "настройки уведомлений",
                                   "android system", "система android", "reply", "mark as read", "clear all",
                                   "отметить прочитанным", "отметить как прочитано", "беззвучные уведомления",
                                   "notification settings", "manage notifications", "silent notifications"))
ACCOUNT_ID = re.compile(r"[uvыуи][\W_]*[i1l|і][\W_]*[dд0][\s:#№=._-]*(?:\d[\s._-]*)*|(?:\d[\s._-]*){8,}",
                        re.IGNORECASE)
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


def launch_button(view, rows=()):
    """Identify the shared battle/protagonist button, including its label on animated frames."""
    scores = d.match_templates(view)
    def visible(label):
        return any(name.split("@")[0] == label and score <= d.TEMPLATE_MAX_DIFF for score, name in scores)
    text = " ".join(t.casefold() for x, y, w, h, t in rows if x >= 1190 and 604 <= y <= 708)
    if visible("guard_lead_button") or "протагонист" in text:
        return "lead"
    if visible("guard_battle_launch") or "сражени" in text:
        return "battle"
    return "unknown"


def is_auto_on(view: Image.Image) -> bool:
    r, g, b = d.pixel(view, 1255, 42)
    return r > 200 and g > 180 and b < 185 and r - b > 45


def armor_entry_visible(scores) -> bool:
    return any(n in ("guard_armor_strip", "guard_armor_hourglass") and s <= d.TEMPLATE_MAX_DIFF for s, n in scores)


def state(view: Image.Image) -> str:
    """Dialogs are drawn over the board, so a matching dialog template wins over board/shop.

    The «Вне поля» label that identifies the board stays visible under panels and dialogs, so "board"
    also needs the «Магазин» button (guard template): an unrecognised overlay is "unknown", not "board",
    and nothing taps the shop point while «Продать» sits there.
    """
    if is_battle(view):
        return "battle"
    scores = d.match_templates(view)
    shop_guards = [score for score, name in scores if name.split("@")[0] == SHOP_BUTTON_GUARD]
    matches = [name.split("@")[0] for score, name in scores
               if score <= d.TEMPLATE_MAX_DIFF and not name.startswith(GUARD_PREFIX)]
    dialogs = [name for name in matches if name not in BOARD_STATES]
    current = (dialogs or matches or ["unknown"])[0]
    if current == "board" and min(shop_guards, default=0) > d.TEMPLATE_MAX_DIFF:
        current = "unknown"
    if current == "unknown" and armor_entry_visible(scores):
        import armor
        try:
            if armor.tutorial_prompt(view):
                return "armor_tutorial"
        except NotificationVisible:
            return "notification"
    return current


def board_label_visible(view: Image.Image) -> bool:
    """The «Вне поля» label alone: the board is underneath, possibly under an unrecognised overlay."""
    return any(name.split("@")[0] == "board" and score <= d.TEMPLATE_MAX_DIFF for score, name in d.match_templates(view))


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
    game_text(grab_view(), "ocr_select")
    d.tap(f"{current}_pick", 1.5)
    if state(grab_view()) != current:
        print(f"{current} dialog: kept the current pick")
        return
    count = max(1, len(parse.find(game_text(grab_view(), "ocr_select"), "Подробнее")))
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
    warning is cancelled, panels close with BACK. An unknown overlay gets one BACK only when the
    underlying board is positively identified.
    Taps are unsafe for panels: with a panel open, b8 lands on «Подробнее» and b9 on «Продать».
    """
    view = grab_view()
    current = state(view)
    backs = 0
    for _ in range(PANEL_CLOSE_TRIES):
        if current == "unknown":
            view = d.wait_until(lambda v: state(v) != "unknown", UNKNOWN_SETTLE_S, interval=0.5) or grab_view(fresh=True)
            current = state(view)
        if current in BANNER_STATES:
            print_banner(current, view)
            d.tap(CONTINUE_ACTIONS[current], 2)  # the invasion banner can drop in after the board appears
        elif current in SELECT_DIALOGS:
            resolve_select_dialog(current)
        elif current in TWO_CARD_DIALOGS:
            report()
            sys.exit(f"{current} dialog open: hsr look shows both cards, then hsr choose 1|2")
        elif current == "notfull":
            d.tap("notfull_cancel", 1.5)
        elif current == "unitpanel" or (current == "unknown" and backs == 0 and board_label_visible(view)):
            d.back()
            backs += 1
        else:
            break
        view = grab_view()
        current = state(view)
    return current


def confirm_run_start(current: str) -> None:
    """Commit a pending difficulty selection once new play is visible. A resume keeps the old journal."""
    if current not in ("difficulty", "resume", "battle", "result", *SETTLED_STATES):
        return
    import board
    pending = board.affix_path().with_suffix(".pending")
    if current == "difficulty":
        pending.touch(exist_ok=True)
    elif current == "resume":
        pending.unlink(missing_ok=True)
    elif pending.exists():
        board.reset_affixes()
        pending.unlink(missing_ok=True)


def safe_affix_text(text: str) -> str:
    """Filter the journal boundary too: earlier files may contain an entire unfiltered banner line."""
    words = text.casefold().split()
    if any(control in words or (" " in control and control in " ".join(words)) for control in NOTIFICATION_CONTROLS):
        return ""
    return " ".join(ACCOUNT_ID.sub(" ", text).split())


NOTIFICATION_NOTICE = "Игру перекрывает системное уведомление. Повторите hsr look, когда оно исчезнет."


class NotificationVisible(SystemExit):
    def __init__(self):
        super().__init__(NOTIFICATION_NOTICE)


def notification_visible(rows) -> bool:
    for row in rows:
        label = " ".join(re.findall(r"[\w]+", row[4].casefold()))
        app = re.fullmatch(r"(?:telegram|whatsapp|gmail|signal|яндекс мессенджер)(?: (?:сейчас|now|\d.*))?", label)
        if app or label in NOTIFICATION_CONTROLS or any(
                " " in control and f" {control} " in f" {label} " for control in NOTIFICATION_CONTROLS):
            return True
    return False


def check_notification(view):
    # Retain context beyond a requested crop without running the full-resolution recognizer twice.
    preview = view.copy()
    preview.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
    if notification_visible(ocr.view_text(preview, "ocr_overlay")):
        raise NotificationVisible()


def game_text(view, name="ocr_view", region=None, *, scored=False):
    """Only game text may leave the OCR boundary. A crop must not hide a notification's controls."""
    read = ocr.view_text_scored if scored else ocr.view_text
    if region is not None:
        check_notification(view)
    rows = read(view, name, region) if region is not None else read(view, name)
    if notification_visible(rows):
        raise NotificationVisible()
    # Android chrome and the account badge are outside the game content.
    if not rows:
        return []
    top, bottom = round(view.height * .03), round(view.height * .975)
    return [r for r in rows if top <= r[1] and r[1] + r[3] <= bottom
            and (not ACCOUNT_ID.search(r[4]) or (name == "ocr_result" and any(parse.result_damage([r[:5]]))))]


def game_shop_cards(image):
    # The name and price crops omit Android's nearby reply/action controls.
    check_notification(image)
    return ocr.shop_cards(image)


def game_banner_rows(current: str, view: Image.Image):
    w, h = view.size
    left = round(w * 0.35) if current == "invasion" else 0
    top = round(h * (0.26 if current == "invasion" else 0.18))
    bottom = round(h * 0.87)
    rows = game_text(view, "ocr_banner", (left, top, w, bottom))
    rows = sorted((r for r in rows if r[0] >= left and r[1] >= top and r[1] + r[3] <= bottom),
                  key=lambda r: (r[1], r[0]))
    if current == "unknown":
        return [row for row in rows if row[4].casefold().strip(" •·:!.…") in UNKNOWN_GAME_LABELS]
    return rows


def print_banner(current: str, view: Image.Image | None = None) -> None:
    """Stage map, opponent preview and invasion banners carry opponents and affixes: print before tapping."""
    rows = game_banner_rows(current, view or grab_view())
    text = " ".join(r[4] for r in rows if len(r[4]) > 2)
    if current in ("preview", "invasion"):
        import board
        confirm_run_start(current)
        board.record_affixes(" ".join(r[4] for r in rows))
    print(f"{current}: {text[:BANNER_TEXT_MAX]}")


def ensure_shop(is_open: bool) -> None:
    for _ in range(3):
        current = close_layers()
        if current not in BOARD_STATES:
            sys.exit(f"not on the board screen: {current}")
        if (current == "shop") == is_open:
            confirm_run_start(current)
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
        print_banner(current, view)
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
