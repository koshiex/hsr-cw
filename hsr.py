#!/usr/bin/env python3
"""adb helper for playing Honkai: Star Rail Currency Wars from the terminal.

Coordinates are in view space: the screenshot scaled to 1400 px wide.
Slots: b1-b9 bench, f1-f4 «На поле», o1-o6 «Вне поля» (o7 with Peppy), e1-e9 items.
Every command that changes the screen prints "<state> <screenshot path>".

Look and move on:
  hsr look [--png FILE]     screen, its content (cards, board status, result, unit) and the next command
  hsr state                 screen name and the three closest templates
  hsr start                 menu -> first decision of a Standard run, or resume a saved run
  hsr fight                 start (or attach to) the fight on auto, wait for the result, then look
  hsr cont                  continue past result, stage map, opponent preview or invasion banner, then look
  hsr finish                after the final boss: rank screens and summary back to the menu

Decisions:
  hsr read                  OCR the open choice / supply / encounter / expert / chest cards, one line per card
  hsr pick N                investment environment or strategy card 1-3, confirm
  hsr supply N              «Этап снабжения»: package N of the 4 or 5 shown, confirm
  hsr encounter N           «Узел встреч»: 1 easy branch, 2 hard branch
  hsr expert N              «Приглашение эксперта»: add expert card 1-5 to the shop
  hsr select [N [M]]        bond dialog with «Выбрать» (companion, festivities): keep pick, or card N (of M)
  hsr chest N               take item 1-4 in an open equipment chest

Preparation:
  hsr prep [MAX NAME ...]   orbs, chests, optional roll for NAMES, then units/level/gold
  hsr board | shop          close / open the shop; board prints units/level/gold, shop prints gold and cards
  hsr roll MAX NAME ...     buy cards matching NAMES, reroll up to MAX times; stops below HSR_FLOOR gold (50)
  hsr buy N [N ...]         buy shop cards 1-5
  hsr refresh [TIMES]       reroll the shop
  hsr xp [TIMES]            buy XP;  hsr level N  buys XP up to level N (keeps HSR_FLOOR gold, default 0)
  hsr place SRC:DST ...     drag units or items; an occupied target swaps, an item onto a unit equips
  hsr sell SLOT ...         sell units
  hsr info SLOT             one unit: name, cost, position, bonds, roles
  hsr units [b|f|o|all]     identify every occupied slot (about 2 s per unit)
  hsr orbs                  open crystal ore orbs on the board
  hsr chests [ITEM ...]     open bench chests, take the first ITEM found (default: star, knife, skates, ...)
  hsr items                 name every item slot via tooltip OCR (slots reorder after craft / unequip)
  hsr craft A B             merge item A onto item B; slots (e1-e9) or item names, confirm
  hsr equip ITEM SLOT       equip an item (slot or name) onto a unit
  hsr unequip SLOT ...      return all items of the units to the item column (wrench)

Rewards:
  hsr missions              «Ожидаемый доход» missions per tab ([+] ready, [ ] in progress)
  hsr claim                 claim every finished mission (jade)
  hsr promo                 claim reached «Уровень продвижения» rewards

Screen and device:
  hsr text [X Y W H] [--png FILE]   OCR text boxes of the screen (or a saved screenshot), optional region
  hsr find TEXT [--png FILE]        centres of text boxes containing TEXT
  hsr tap-text TEXT [N]             tap the N-th box containing TEXT (default 1), then look
  hsr back [TIMES]                  Android BACK: closes panels and tooltips
  hsr doctor                check adb, device, resolution and foreground app
  hsr wifi IP:PORT CODE     pair over «Отладка по Wi-Fi» and connect (pairing port and code from the dialog)
  hsr shot [NAME]           screenshot
  hsr zoom X Y W H [NAME]   full-resolution crop of a view-space box
  hsr pix X Y [X Y ...]     RGB of view-space pixels
  hsr do "ACTION; ..."      tap P | drag P P [MS] | hold P [MS] | wait SEC | shot [NAME]
  hsr point NAME X Y        save a named point;  hsr points  lists them
  hsr template NAME X Y W H [PNG]   save a screen template from a screenshot (default: live)

Environment: HSR_FLOOR (gold floor for roll/level), HSR_FORCE=1 (fight with free slots),
HSR_PROFILE=WxH (offline, no device), HSR_WORK (screenshot folder, default /tmp/claude-501/hsr).
"""
import inspect
import re
import subprocess
import sys
import time

from PIL import Image

import board
import device as d
import dialogs
import flow
import ocr
import parse
import rewards
import screen

MDNS_WAIT_S = 3


def cmd_doctor() -> None:
    print(d.adb("devices", "-l").decode().strip())
    img = d.grab()
    print(f"screen {img.width}x{img.height}, profile {d.profile_dir()}, exists={d.profile_dir().exists()}")
    focus = [line.strip() for line in d.adb("shell", "dumpsys window").decode().splitlines() if "mCurrentFocus" in line]
    print(focus[0] if focus else "no focused window")
    print("game in foreground" if any(d.GAME_PACKAGE in line for line in focus) else "WARNING: game not in foreground")
    if not ocr.OCR_BIN.exists():
        print("WARNING: ./ocr missing, build it: swiftc -O ocr.swift -o ocr")


def resolve_connect_port(instance: str) -> str | None:
    """adb's own mDNS often finds nothing on macOS; ask dns-sd for the _adb-tls-connect port."""
    proc = subprocess.Popen(["dns-sd", "-L", instance, "_adb-tls-connect._tcp", "local."],
                            stdout=subprocess.PIPE, text=True)
    time.sleep(MDNS_WAIT_S)
    proc.terminate()
    match = re.search(r"can be reached at \S+:(\d+)", proc.communicate()[0])
    return match.group(1) if match else None


def cmd_wifi(pair_addr: str, code: str) -> None:
    """Pair over «Отладка по Wi-Fi» (pairing IP:PORT and code), then connect to the TLS port."""
    out = d.adb("pair", pair_addr, code).decode()
    print(out.strip())
    guid = re.search(r"guid=(adb-[\w-]+)", out)
    port = resolve_connect_port(guid.group(1)) if guid else None
    if not port:
        sys.exit("paired, but the connect port was not found; take IP:PORT from the «Отладка по Wi-Fi» screen "
                 "and run: adb connect IP:PORT")
    host = pair_addr.rsplit(":", 1)[0]
    print(d.adb("connect", f"{host}:{port}").decode().strip())


def cmd_shot(name: str = "s") -> None:
    print(d.save_view(d.grab(), name))


def cmd_zoom(x: str, y: str, w: str, h: str, name: str = "z") -> None:
    img = d.grab()
    k = img.width / d.VIEW_W
    box = tuple(round(float(v) * k) for v in (x, y, float(x) + float(w), float(y) + float(h)))
    path = d.WORK / f"{name}.png"
    img.crop(box).save(path)
    print(path)


def cmd_pix(*coords: str) -> None:
    view = screen.grab_view()
    for x, y in zip(coords[::2], coords[1::2]):
        print(x, y, d.pixel(view, float(x), float(y)))


def cmd_point(name: str, x: str, y: str) -> None:
    d.save_point(name, float(x), float(y))


def cmd_points() -> None:
    for name, (x, y) in d.load_points().items():
        print(f"{name}\t{x:g},{y:g}")


def cmd_template(name: str, x: str, y: str, w: str, h: str, png: str | None = None) -> None:
    view = Image.open(png).convert("RGB") if png else screen.grab_view()
    d.save_template(name, view, (int(x), int(y), int(w), int(h)))


def cmd_text(*args: str) -> None:
    rest, view = screen.view_from(args)
    rows = ocr.view_text(view, "ocr_text")
    if rest:
        if len(rest) != 4:
            sys.exit("usage: hsr text [X Y W H] [--png FILE]")
        x, y, w, h = (float(v) for v in rest)
        rows = [r for r in rows if parse.in_box(r, x, y, x + w, y + h)]
    for x, y, w, h, text in sorted(rows, key=lambda r: (r[1], r[0])):
        print(f"{x} {y} {w} {h}\t{text}")


def cmd_find(*args: str) -> None:
    rest, view = screen.view_from(args)
    if len(rest) != 1:
        sys.exit("usage: hsr find TEXT [--png FILE]")
    hits = parse.find(ocr.view_text(view, "ocr_find"), rest[0])
    if not hits:
        sys.exit(f"not found: {rest[0]}")
    for row in hits:
        cx, cy = parse.center(row)
        print(f"{cx:.0f},{cy:.0f}\t{row[4]}")


def cmd_tap_text(text: str, nth: str = "1") -> None:
    hits = parse.find(ocr.view_text(screen.grab_view(), "ocr_find"), text)
    if len(hits) < int(nth):
        sys.exit(f"found {len(hits)} boxes with {text!r}, wanted #{nth}")
    cx, cy = parse.center(hits[int(nth) - 1])
    d.run(f"tap {cx:.0f},{cy:.0f}; wait 1.5")
    flow.look()


def cmd_back(times: str = "1") -> None:
    for _ in range(int(times)):
        d.back()
    screen.report()


DEVICE_COMMANDS = {
    "doctor": cmd_doctor, "wifi": cmd_wifi, "shot": cmd_shot, "zoom": cmd_zoom, "pix": cmd_pix,
    "do": d.run, "point": cmd_point, "points": cmd_points, "template": cmd_template,
    "text": cmd_text, "find": cmd_find, "tap-text": cmd_tap_text, "back": cmd_back,
}
COMMANDS = {**flow.COMMANDS, **dialogs.COMMANDS, **board.COMMANDS, **rewards.COMMANDS, **DEVICE_COMMANDS}


def usage(name: str) -> str:
    lines = [line.strip() for line in __doc__.splitlines() if line.strip().startswith(f"hsr {name}")]
    return "usage: " + (lines[0] if lines else f"hsr {name}")


def main(argv: list[str]) -> None:
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        sys.exit(__doc__)
    name, args = argv[1], argv[2:]
    if name not in COMMANDS:
        sys.exit(f"unknown command: {name}\n{__doc__}")
    try:
        inspect.signature(COMMANDS[name]).bind(*args)
    except TypeError:
        sys.exit(usage(name))
    COMMANDS[name](*args)


if __name__ == "__main__":
    main(sys.argv)
