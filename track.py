"""Tracking: bonds (shop cards with the bond get a marker) and a unit's recommended equipment."""
import sys

import device as d
import ocr
import parse
from screen import close_layers, ensure_shop, grab_view, report, slot

BOND_ICON_X = 65  # bond icons in the left panel; the name text starts at x ~100
BOND_NAME_MAX_X = 300
PANEL_WAIT_S = 1.5


def tap_text(text: str, wait: float = PANEL_WAIT_S) -> bool:
    hits = parse.find(ocr.view_text(grab_view(), "ocr_track"), text)
    if not hits:
        return False
    x, y = parse.center(hits[0])
    d.run(f"tap {x:.0f},{y:.0f}; wait {wait}")
    return True


def follow() -> str:
    """Press «Следить» on the open panel; «Отменить» means it is tracked already (never pressed)."""
    rows = ocr.view_text(grab_view(), "ocr_track")
    if parse.find(rows, "Отменить"):
        return "already tracked"
    hits = parse.find(rows, "Следить")
    if not hits:
        return "no «Следить» button on the panel"
    x, y = parse.center(hits[0])
    d.run(f"tap {x:.0f},{y:.0f}; wait 1")
    return "tracked"


def track_bond(name: str) -> str:
    ensure_shop(False)
    rows = [r for r in ocr.view_text(grab_view(), "ocr_track") if r[0] < BOND_NAME_MAX_X]
    hits = [r for r in rows if ocr.matches(r[4], [name])]
    if not hits:
        shown = ", ".join(b.name for b in parse.bond_rows(rows))
        sys.exit(f"bond {name!r} not in the bond panel (shown: {shown or 'none'}); the panel lists active bonds only")
    _, y = parse.center(hits[0])
    d.run(f"tap {BOND_ICON_X},{y:.0f}; wait {PANEL_WAIT_S}")
    return follow()


def track_items(token: str) -> str:
    ensure_shop(False)
    d.run(f"tap {slot(token, grab_view())}; wait {PANEL_WAIT_S}")
    if not tap_text("Рекомендуемая"):
        return "no «Рекомендуемая экипировка» button: is there a unit in that slot?"
    return follow()


def cmd_track(kind: str, target: str) -> None:
    """hsr track bond NAME | hsr track items SLOT: bond tracking marks matching shop cards; equipment tracking
    marks the unit's recommended items in item choices. The guide counts both."""
    if kind == "bond":
        result = track_bond(target)
    elif kind == "items":
        result = track_items(target)
    else:
        sys.exit("usage: hsr track bond NAME | hsr track items SLOT")
    print(f"{kind} {target}: {result}")
    close_layers()
    report()


COMMANDS = {"track": cmd_track}
