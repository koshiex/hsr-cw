"""Currency Wars («Валютные войны») commands built on top of the device layer."""
import os
import sys
import time
from collections import deque

import numpy as np
from PIL import Image

import device as d
import ocr

BOARD_STATES = ("board", "shop")
SETTLED_STATES = ("board", "shop", "choice", "supply", "encounter", "companion", "festivities", "chest", "stagemap", "preview",
                  "invasion")
FIGHT_TIMEOUT_S = 400
FIGHT_START_RETRIES = 3
FIGHT_START_TIMEOUT_S = 40
ORB_REGION = (930, 240, 1210, 430)
ORB_SAME_PX = 15
ORB_STEP = 4
ORB_MIN_CELLS = 6
ORB_OPEN_WAIT_S = 2.5
ORB_MAX_TAPS = 20
SELECT_DIALOGS = ("companion", "festivities")
SELECT_CENTER_X = 778
SELECT_STEP_X = 217
SELECT_CARD_Y = 230
CHEST_FIRST_X = 430
CHEST_STEP_X = 265
CHEST_Y = 200
REFRESH_COST = 2
CRAFT_OK_X = 1310
CRAFT_OK_DY = 70
ROLL_GOLD_FLOOR = 50


def is_battle(view: Image.Image) -> bool:
    return min(d.pixel(view, 1352, 42)) > 200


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
    view = view or d.to_view(d.grab())
    current = state(view)
    print(current, d.save_view(view, name))
    return current


def ensure_shop(is_open: bool) -> None:
    for _ in range(3):
        current = state(d.to_view(d.grab()))
        if current == "unitpanel":
            # Tapping a unit while its panel is open opens the full character screen instead.
            d.tap("info_close", 0.8)
            continue
        if current not in BOARD_STATES:
            sys.exit(f"not on the board screen: {current}")
        if (current == "shop") == is_open:
            return
        d.tap("shop", 1.3)
    sys.exit("could not toggle the shop")


def find_orbs(view: Image.Image) -> list[tuple[float, float]]:
    """Crystal ore orbs: light grey or saturated blue blobs on the blue board."""
    x0, y0, x1, y1 = ORB_REGION
    a = np.asarray(view.crop(ORB_REGION), dtype=np.int16)[::ORB_STEP, ::ORB_STEP]
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mask = ((r > 130) & (g > 130)) | ((b > 225) & (g - r > 35))
    seen = np.zeros_like(mask)
    orbs = []
    for start in zip(*np.nonzero(mask)):
        if seen[start]:
            continue
        cells, queue = [], deque([start])
        seen[start] = True
        while queue:
            cy, cx = queue.popleft()
            cells.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < mask.shape[0] and 0 <= nx < mask.shape[1] and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    queue.append((ny, nx))
        if len(cells) >= ORB_MIN_CELLS:
            ys, xs = zip(*cells)
            orbs.append((x0 + np.mean(xs) * ORB_STEP, y0 + np.mean(ys) * ORB_STEP))
    return orbs


def cmd_state() -> None:
    view = d.to_view(d.grab())
    print(state(view), " ".join(f"{name}={score:.0f}" for score, name in d.match_templates(view)[:3]))


def cmd_board() -> None:
    ensure_shop(False)
    report()


def print_shop(img: Image.Image) -> list[tuple[str, str]]:
    cards = ocr.shop_cards(img)
    print(f"gold {ocr.gold(img)} | " + " | ".join(f"{i}:{name or '-'}({cost or '?'})" for i, (name, cost) in enumerate(cards, 1)))
    return cards


def cmd_shop() -> None:
    ensure_shop(True)
    img = d.grab()
    print_shop(img)
    report(d.to_view(img))


def cmd_roll(max_refreshes: str, *names: str) -> None:
    """Buy every shop card matching NAMES, rerolling up to MAX times (2 gold each); stop at ROLL_GOLD_FLOOR.

    The floor keeps interest: set HSR_FLOOR=0 to spend everything.
    """
    floor = int(os.environ.get("HSR_FLOOR", ROLL_GOLD_FLOOR))
    ensure_shop(True)
    bought: list[str] = []
    for roll in range(int(max_refreshes) + 1):
        img = d.grab()
        cards = print_shop(img)
        hits = [i for i, (name, _) in enumerate(cards, 1) if ocr.matches(name, list(names))]
        if hits:
            d.run("; ".join(f"tap shop{i}; wait 0.7" for i in hits))
            bought += [cards[i - 1][0] for i in hits]
            img = d.grab()
        gold = ocr.gold(img)
        if roll == int(max_refreshes) or gold is None or gold - REFRESH_COST < floor:
            break
        d.run("tap refresh; wait 1.2")
    print("bought:", ", ".join(bought) or "nothing")
    report()


def cmd_buy(*slots: str) -> None:
    ensure_shop(True)
    d.run("; ".join(f"tap shop{s}; wait 0.7" for s in slots))
    report()


def cmd_refresh(times: str = "1") -> None:
    ensure_shop(True)
    d.run("; ".join("tap refresh; wait 1.2" for _ in range(int(times))))
    report()


def cmd_xp(times: str = "1") -> None:
    d.run("; ".join("tap buy_xp; wait 0.6" for _ in range(int(times))))
    report()


def cmd_place(*moves: str) -> None:
    """Moves like b8:f1 or f2:o1; dropping on an occupied slot swaps units."""
    ensure_shop(False)
    d.run("; ".join(f"drag {m.split(':')[0]} {m.split(':')[1]} 700; wait 0.9" for m in moves))
    report()


def cmd_sell(*slots: str) -> None:
    for slot in slots:
        ensure_shop(False)
        d.run(f"tap {slot}; wait 1; tap sell_btn; wait 1")
    report()


def cmd_info(slot: str) -> None:
    """Unit card crop. info_close is an empty bench slot: tapping elsewhere opens the skill tooltip."""
    ensure_shop(False)
    d.tap(slot, 1.2)
    img = d.grab()
    k = img.width / d.VIEW_W
    path = d.WORK / "info.png"
    img.crop(tuple(round(v * k) for v in (915, 118, 1355, 848))).save(path)
    d.tap("info_close", 0.8)
    print(path)


def cmd_orbs() -> None:
    """Tap orbs one at a time: the board ignores taps while an orb is opening."""
    ensure_shop(False)
    tapped: list[tuple[float, float]] = []

    def is_stuck(orb: tuple[float, float]) -> bool:
        near = [t for t in tapped if abs(t[0] - orb[0]) < ORB_SAME_PX and abs(t[1] - orb[1]) < ORB_SAME_PX]
        return len(near) >= 2

    for _ in range(ORB_MAX_TAPS):
        orbs = [o for o in find_orbs(d.to_view(d.grab())) if not is_stuck(o)]
        if not orbs:
            break
        x, y = orbs[0]
        d.run(f"tap {x:.0f},{y:.0f}; wait {ORB_OPEN_WAIT_S}")
        tapped.append((x, y))
    print(f"taps: {len(tapped)}")
    report()


def settle_after(timeout: float = 20) -> None:
    view = d.wait_until(lambda v: state(v) in SETTLED_STATES, timeout)
    report(view)


def cmd_pick(card: str) -> None:
    d.run(f"tap card{card}; wait 0.6; tap confirm; wait 2")
    settle_after()


def cmd_supply(card: str) -> None:
    """«Этап снабжения»: take package 1-4 (character + item) and confirm."""
    d.run(f"tap supply{card}; wait 0.6; tap supply_confirm; wait 2")
    settle_after()


def cmd_encounter(branch: str) -> None:
    """«Узел встреч»: 1 = easy branch (left), 2 = hard branch (right)."""
    d.run(f"tap encounter{branch}; wait 0.6; tap encounter_go; wait 2")
    settle_after()


def cmd_select(card: str | None = None, total: str = "1") -> None:
    """Bond dialogs with centred character cards and a «Выбрать» button.

    companion: Himeko: Nova «Выбрать компаньона», reopens whenever an Express Cohort character is deployed.
    festivities: «Планета празднеств», choose the superstar.
    No args keeps the current pick; N M picks card N of M.
    """
    current = state(d.to_view(d.grab()))
    if current not in SELECT_DIALOGS:
        sys.exit(f"no selection dialog open: {current}")
    if card:
        x = SELECT_CENTER_X + (int(card) - (int(total) + 1) / 2) * SELECT_STEP_X
        d.run(f"tap {x:.0f},{SELECT_CARD_Y}; wait 0.8")
    d.run(f"tap {current}_pick; wait 1.5")
    settle_after()


def cmd_chest(card: str) -> None:
    """Open the equipment chest on the bench (b1-b9 given) or answer an open chest dialog: card 1-4."""
    if state(d.to_view(d.grab())) != "chest":
        sys.exit("no chest dialog open: tap the chest slot first, e.g. hsr do \"tap b9; wait 2\"")
    x = CHEST_FIRST_X + (int(card) - 1) * CHEST_STEP_X
    d.run(f"tap {x:.0f},{CHEST_Y}; wait 1.5")
    report()


def cmd_craft(src: str, dst: str) -> None:
    """Drag item SRC onto item DST (e1-e6) and confirm the synthesis dialog."""
    ensure_shop(False)
    # The confirm dialog opens just below the target item, so the ✓ button follows the target row.
    _, target_y = d.resolve(dst, d.load_points())
    d.run(f"drag {src} {dst} 700; wait 1; tap {CRAFT_OK_X},{target_y + CRAFT_OK_DY:.0f}; wait 1.5")
    report()


def cmd_unequip(*slots: str) -> None:
    """Drag the dismantling wrench onto units: their items return to the item column, no dialog."""
    ensure_shop(False)
    d.run("; ".join(f"drag wrench {s} 800; wait 1.2" for s in slots))
    report()


def cmd_cont() -> None:
    actions = {"result": "result_continue", "stagemap": "tap_continue", "preview": "preview_next",
               "invasion": "invasion_continue", "final": "result_continue"}
    current = state(d.to_view(d.grab()))
    if current not in actions:
        sys.exit(f"nothing to continue on screen: {current}")
    d.tap(actions[current], 2)
    settle_after()


def cmd_fight() -> None:
    """Start the fight, make sure auto-battle is on, wait for the result and continue."""
    d.tap("to_battle", 4)
    auto_tapped = False
    start_retries = FIGHT_START_RETRIES
    started = False
    start_deadline = time.monotonic() + FIGHT_START_TIMEOUT_S
    deadline = time.monotonic() + FIGHT_TIMEOUT_S
    while time.monotonic() < deadline:
        view = d.to_view(d.grab())
        current = state(view)
        if current != "battle" and not started and time.monotonic() > start_deadline:
            sys.exit(f"fight did not start, screen: {current} {d.save_view(view, 'stuck')}")
        started = started or current == "battle"
        if current in BOARD_STATES and start_retries > 0:
            # The first tap is lost when it lands on the «Этап подготовки» banner animation.
            start_retries -= 1
            d.tap("to_battle", 4)
        elif current == "battle" and not is_auto_on(view) and not auto_tapped:
            d.tap("battle_auto")
            auto_tapped = True
        elif current == "final":
            report(view, "final")
            print("run complete: final boss defeated")
            return
        elif current == "result":
            report(view, "result")
            d.tap("result_continue", 2)
            settle_after()
            return
        time.sleep(3)
    sys.exit("fight timeout")


def cmd_finish() -> None:
    """After the final boss: tap through result, rank-up, summary and stats screens back to the menu."""
    actions = {"final": "result_continue", "rankup": "rankup_next", "summary": "summary_next", "stats": "stats_exit"}
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        view = d.to_view(d.grab())
        current = state(view)
        if current == "menu":
            report(view)
            return
        if current in ("summary", "stats"):
            d.save_view(view, current)
        if current in actions:
            d.tap(actions[current], 3)
        else:
            time.sleep(2)
    sys.exit("finish timeout")


def cmd_start() -> None:
    """From the Currency Wars menu to the first decision of a Standard run."""
    actions = {"menu": "menu_launch", "mode": "mode_standard_go", "difficulty": "difficulty_start", "resume": "resume_continue",
               "preview": "preview_next", "stagemap": "tap_continue"}
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        view = d.to_view(d.grab())
        current = state(view)
        if current in ("choice", *BOARD_STATES):
            report(view)
            return
        if current in actions:
            d.tap(actions[current], 2.5)
        else:
            time.sleep(2)
    sys.exit("start timeout")


COMMANDS = {
    "state": cmd_state, "board": cmd_board, "shop": cmd_shop, "roll": cmd_roll, "buy": cmd_buy, "refresh": cmd_refresh,
    "xp": cmd_xp, "place": cmd_place, "sell": cmd_sell, "info": cmd_info, "orbs": cmd_orbs,
    "pick": cmd_pick, "supply": cmd_supply, "encounter": cmd_encounter,
    "select": cmd_select, "chest": cmd_chest, "craft": cmd_craft, "unequip": cmd_unequip, "cont": cmd_cont, "fight": cmd_fight, "finish": cmd_finish, "start": cmd_start,
}
