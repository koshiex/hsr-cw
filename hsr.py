#!/usr/bin/env python3
"""adb helper for playing Honkai: Star Rail Currency Wars from the terminal.

Coordinates are in view space: the screenshot scaled to 1400 px wide.
Every command that changes the screen prints "<state> <screenshot path>".

Currency Wars:
  hsr start                 menu -> first decision of a Standard run, or resume a saved run
  hsr state                 detect the current screen
  hsr board | shop          close / open the shop and screenshot; shop also prints gold and card names (OCR)
  hsr roll MAX NAME ...     buy cards matching NAMES, reroll up to MAX times; stops below HSR_FLOOR gold (50)
  hsr buy N [N ...]         buy shop cards 1-5 (opens the shop)
  hsr refresh [TIMES]       reroll the shop
  hsr xp [TIMES]            buy XP
  hsr place SRC:DST ...     drag: b1-b9 bench, f1-f4 field, o1-o6 off-field, e1-e6 items (item onto unit equips)
  hsr sell SLOT ...         sell units (b1-b9, f1-f4, o1-o6)
  hsr info SLOT             unit detail panel, full-resolution crop
  hsr orbs                  open all crystal ore orbs on the board
  hsr read                  OCR the open choice / supply / encounter / chest cards, one line per card
  hsr pick N                choose card 1-3 on an investment screen and confirm
  hsr supply N              «Этап снабжения»: take package N (4 or 5 shown) and confirm
  hsr expert N              «Приглашение эксперта»: add expert card 1-5 to the shop
  hsr encounter N           «Узел встреч»: 1 easy branch, 2 hard branch
  hsr select [N M]          bond dialog with «Выбрать» (companion, festivities superstar): keep pick or card N of M
  hsr items                 name every item slot (e1-e6 right column, e7-e9 left column) via tooltip OCR
  hsr craft eA eB           drag item eA onto item eB and confirm; run items first, slots shift after changes
  hsr unequip SLOT ...      return all items of the units to the item column (wrench)
  hsr chest N               in an open equipment chest dialog take item 1-4 (open it: hsr do "tap b9; wait 2")
  hsr chests [ITEM ...]     open every bench chest, take the first ITEM found (default: knife, star, skates, ...)
  hsr cont                  continue past result, stage map, opponent preview or invasion banner
  hsr fight                 start the fight on auto, wait for the result, continue
  hsr finish                after the final boss: through rank-up and summary back to the menu
  hsr missions              list «Ожидаемый доход» missions per tab ([+] ready, [ ] in progress)
  hsr claim                 claim every finished mission (jade) and return to the menu
  hsr promo                 claim reached «Уровень продвижения» rewards

Device:
  hsr doctor                check adb, device, resolution and foreground app
  hsr wifi IP:PORT CODE     pair over «Отладка по Wi-Fi» and connect (pairing port and code from the dialog)
  hsr shot [NAME]           screenshot
  hsr zoom X Y W H [NAME]   full-resolution crop of a view-space box
  hsr pix X Y [X Y ...]     RGB of view-space pixels
  hsr do "ACTION; ..."      tap P | drag P P [MS] | hold P [MS] | wait SEC | shot [NAME]
  hsr point NAME X Y        save a named point;  hsr points  lists them
  hsr template NAME X Y W H [PNG]   save a screen template from a screenshot (default: live)
"""
import re
import subprocess
import sys
import time

from PIL import Image

import cw
import device as d

MDNS_WAIT_S = 3


def cmd_doctor() -> None:
    print(d.adb("devices", "-l").decode().strip())
    img = d.grab()
    print(f"screen {img.width}x{img.height}, profile {d.profile_dir()}, exists={d.profile_dir().exists()}")
    focus = [line.strip() for line in d.adb("shell", "dumpsys window").decode().splitlines() if "mCurrentFocus" in line]
    print(focus[0] if focus else "no focused window")
    print("game in foreground" if any(d.GAME_PACKAGE in line for line in focus) else "WARNING: game not in foreground")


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
    view = d.to_view(d.grab())
    for x, y in zip(coords[::2], coords[1::2]):
        print(x, y, d.pixel(view, float(x), float(y)))


def cmd_point(name: str, x: str, y: str) -> None:
    d.save_point(name, float(x), float(y))


def cmd_points() -> None:
    for name, (x, y) in d.load_points().items():
        print(f"{name}\t{x:g},{y:g}")


def cmd_template(name: str, x: str, y: str, w: str, h: str, png: str | None = None) -> None:
    view = Image.open(png).convert("RGB") if png else d.to_view(d.grab())
    d.save_template(name, view, (int(x), int(y), int(w), int(h)))


COMMANDS = {
    **cw.COMMANDS,
    "doctor": cmd_doctor, "wifi": cmd_wifi, "shot": cmd_shot, "zoom": cmd_zoom, "pix": cmd_pix,
    "do": d.run, "point": cmd_point, "points": cmd_points, "template": cmd_template,
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]](*sys.argv[2:])
