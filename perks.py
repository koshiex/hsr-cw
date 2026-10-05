"""«Установка преимуществ»: install every affordable advantage of the seasonal (or permanent) tree."""
import re
import sys

import device as d
import ocr
import parse
from rewards import to_menu
from screen import grab_view

TABS = {"season": (870, 109), "permanent": (527, 109)}
# Node centres of the visible part of each tree, roughly in unlock order (root first).
NODES = {
    "season": [(200, 452), (340, 345), (480, 452), (340, 557), (480, 345), (480, 557), (620, 275), (620, 380),
               (620, 520), (620, 627), (760, 452), (900, 345), (900, 557), (1005, 452), (1285, 452)],
    "permanent": [(205, 452), (378, 310), (518, 452), (378, 593), (658, 310), (728, 452), (658, 593), (868, 310),
                  (973, 452), (868, 593), (1043, 310), (1043, 593), (1288, 452)],
}
PANEL_Y0 = 730  # the selected node's description and «Установить» button
MAX_PASSES = 6


def install_selected() -> str | None:
    """Press «Установить» on the selected node; return its title, or None when it is installed or locked."""
    rows = [r for r in ocr.view_text(grab_view(), "ocr_perks") if r[1] > PANEL_Y0]
    button = parse.find(rows, "Установить")
    if not button or parse.find(rows, "Установлено"):
        return None
    title = next((r[4] for r in sorted(rows, key=lambda r: r[1]) if r[0] > 360 and re.search(r"[А-Яа-я]{3}", r[4])), "?")
    x, y = parse.center(button[0])
    d.run(f"tap {x:.0f},{y:.0f}; wait 1.5")
    after = [r for r in ocr.view_text(grab_view(), "ocr_perks") if r[1] > PANEL_Y0]
    return title if parse.find(after, "Установлено") else None  # locked or too expensive: nothing happened


def cmd_perks(tab: str = "season") -> None:
    """hsr perks [season|permanent]: install every advantage the currency pays for, cheapest path first."""
    if tab not in TABS:
        sys.exit("usage: hsr perks [season|permanent]")
    to_menu()
    d.tap("menu_perks", 2.5)
    d.run(f"tap {TABS[tab][0]},{TABS[tab][1]}; wait 2")
    installed: list[str] = []
    for _ in range(MAX_PASSES):
        before = len(installed)
        for x, y in NODES[tab]:
            d.run(f"tap {x},{y}; wait 1")
            title = install_selected()
            if title:
                installed.append(title)
                print(f"installed: {title}")
        if len(installed) == before:
            break
    currency = next((r[4] for r in ocr.view_text(grab_view(), "ocr_perks") if r[0] > 1150 and r[1] < 80
                     and r[4].strip().isdigit()), "?")
    print(f"{len(installed)} installed; currency left {currency} (nodes right of the visible tree are not tried)")
    to_menu()


COMMANDS = {"perks": cmd_perks}
