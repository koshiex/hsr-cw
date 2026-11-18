#!/usr/bin/env python3
"""adb helper for playing Honkai: Star Rail Currency Wars from the terminal.

Coordinates are in view space: the screenshot scaled to 1400 px wide.
Slots: b1-b9 bench, f1-f4 «На поле», o1-o6 «Вне поля» (o7 with Peppy), e1-e18 items.
Game commands end with "<state> <screenshot path>"; fight, cont and start end with a full look.
The «Вне поля» box count (6, or 7 with Peppy) is handled for o-slots automatically.

Look and move on:
  hsr look [--png FILE]     screen and its content: board readout (node, HP, gold, interest, streak, level,
                            units, stars, wrong-row "!", bonds), shop cards, dialog cards, result; next command
  hsr observe [--png FILE] [--since JSON]  one compact JSON observation: shop price/free resets, strategy resets, final outcome; --since gives changes
  hsr last-damage            cropped portraits and damage values from the last node result
  hsr affixes                recorded opponent preview effects in this run
  hsr history               past choices and reached outcomes, one JSON event per line
  hsr ready [--png FILE]    projector promotions, inventory and free equipment slots on the board
  hsr state                 screen name and the three closest templates
  hsr start                 menu -> first decision of a Standard run, or resume a saved run
  hsr fight                 start (or attach to) the fight on auto, wait for the result, then look
  hsr cont                  continue past result, stage map, opponent preview or invasion banner, then look
  hsr finish                after the final boss: rank screens and summary back to the menu

Decisions:
  hsr read                  OCR the open choice / supply / encounter / expert / chest cards, one line per card
  hsr strategy-reroll N [N ...]   use a displayed free reset on selected strategy cards 1..3
  hsr pick N                investment environment or strategy card 1-3, confirm
  hsr supply N              «Этап снабжения»: package N of the 4 or 5 shown, confirm
  hsr encounter N           «Узел встреч»: 1 easy branch, 2 hard branch
  hsr expert N              «Приглашение эксперта»: card 1-5 (an expert to the shop; card 5 may be «Лучше монеты»)
  hsr select [N [M]]        bond dialog with «Выбрать» (companion, festivities): keep pick, or card N (of M);
                            board commands decide it themselves (keep the pick, else card 1)
  hsr chest N               take item 1-4 in an open equipment chest
  hsr contract N            «Контракт стоимостью N» from a bench token: take character 1-4
  hsr choose 1|2            two-card dialogs: Silver Wolf 999 hack («Я стану дизайнером игр»), wish trial
  hsr dream N M                 choose two characters for «Переплетение грёз»
  hsr rail-buy unlock|1|2|3|4   choose a rail shop offer
  hsr lead-open                 open pending protagonist selection; never starts battle
  hsr lead-reroll 1|2 [MAX_PRICE] show price and balance, or spend up to MAX_PRICE on one refresh
  hsr armor [--png FILE]         open or read armor, carrier, price, unlock and Wolf assignment
  hsr armor-reselect SLOT [PRICE]  reopen the carrier choice at the verified price
  hsr lead SLOT 1|2              confirm the deployed carrier and selected armor after both are identified
                            («Испытания желаний», Грааль судьбы)

Preparation:
  hsr prep [MAX NAME ...]   orbs, chests, optional roll for NAMES, then the board readout
  hsr board | shop          close / open the shop; board prints the board readout, shop gold and cards
  hsr roll MAX NAME ...     buy matching cards and verify each purchase. Reroll up to MAX times. Paid rerolls
                            keep HSR_FLOOR (default 50). Free rerolls work at any balance. A full bench stops the search.
  hsr shop-review [--accept] inspect the current shop and last loss, then acknowledge before refresh or fight
  hsr buy N [N ...]         buy shop cards 1-5 and verify the purchase
  hsr refresh [TIMES]       reroll manually and verify each refresh. With HSR_FLOOR unset or 0, use available gold.
                            HSR_FLOOR=10 hsr refresh 3 keeps 10 gold. Free rerolls work at any balance.
  hsr xp [TIMES]            buy XP at the current price; hsr level N stops at level N. Both keep HSR_FLOOR.
  hsr place SRC:DST ...     drag units or items; an occupied target swaps, an item onto a unit equips
  hsr sell SLOT ...         sell units, stopping if a sale is unconfirmed
  hsr info SLOT             one unit: name, cost, position, bonds, roles
  hsr units [b|f|o|all] [--fast]  full unit panels or cached names and live stars
  hsr orbs                  open crystal ore orbs on the board
  hsr chests [ITEM ...]     open bench chests, take the first ITEM (client names, e.g. "Перочинный нож");
                            defaults to HSR_ITEMS. With no match the chest stays open for hsr chest N.
  hsr items                 name every item slot via tooltip OCR (slots reorder after craft / unequip)
  hsr craft A B             merge two items by slot or name, verify the resulting inventory and report the product slot
  hsr equip ITEM SLOT       equip an item (slot or name) onto a unit
  hsr unequip SLOT ...      return all items of the units to the item column (wrench)
  hsr track bond NAME       track a bond from the bond panel (shop cards get a marker; guide task)
  hsr track items SLOT      track the unit's recommended equipment (item choices get a marker; guide task)
  hsr track ok              press ✓ on tracked-synthesis hints (only these count for the guide; fight does it too)

Rewards:
  hsr missions [TAB ...]    «Ожидаемый доход» missions per tab 1-7: [+] ready, [x] claimed, [ ] in progress
  hsr claim                 claim every finished mission (jade)
  hsr promo                 claim reached «Уровень продвижения» rewards
  hsr bondquests [--all]    «Соединение связи»: claim finished bond-threshold quests (20 jade each, the board
                            at the moment of the win counts), list the open ones
  hsr weekly                «Награды за очки»: weekly point milestones (225 jade, a Star Rail Pass at 18000)
  hsr perks [season|permanent]  «Установка преимуществ»: install every affordable advantage

Screen and device:
  hsr stream start|stop|status       live h264 frames instead of screencap (Wi-Fi: ~0.5 s instead of ~6 s)
  hsr text [X Y W H] [--confidence] [--png FILE]   OCR text boxes of the screen (or a saved screenshot), optional region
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

Environment: HSR_FLOOR (gold reserve, default 50 for roll and XP, 0 for manual refresh), HSR_FORCE=1 (fight with free slots),
HSR_ITEMS (comma-separated chest item preferences), HSR_PICK=ask (place leaves bond dialogs open),
HSR_PROFILE=WxH (offline, no device), HSR_WORK (screenshot folder, default /tmp/claude-501/hsr).
"""
import dataclasses
import json
import inspect
import re
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

import board
import armor
import device as d
import dialogs
import flow
import ocr
import parse
import readiness
import roster_cache
import run_history
import rewards
import screen
import stream
import perks
import track

MDNS_WAIT_S = 3


def cmd_doctor() -> None:
    print(d.adb("devices", "-l").decode().strip())
    print(f"target device: {d.serial() or 'the only one connected'} (HSR_SERIAL overrides)")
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
    left, top, width, height = (d.to_float(v, label, 0, 2000) for v, label in ((x, "X"), (y, "Y"), (w, "W"), (h, "H")))
    img = d.grab()
    k = img.width / d.VIEW_W
    box = tuple(round(v * k) for v in (left, top, left + width, top + height))
    path = d.work_path(f"{name}.png")
    img.crop(box).save(path)
    print(path)


def cmd_pix(*coords: str) -> None:
    if not coords or len(coords) % 2:
        sys.exit("usage: hsr pix X Y [X Y ...]")
    points = [(d.to_float(x, "X", 0, 1399), d.to_float(y, "Y", 0, 933)) for x, y in zip(coords[::2], coords[1::2])]
    view = screen.grab_view()
    for x, y in points:
        print(f"{x:g} {y:g}", d.pixel(view, x, y))


def cmd_point(name: str, x: str, y: str) -> None:
    d.save_point(name, d.to_float(x, "X", 0, 1400), d.to_float(y, "Y", 0, 934))


def cmd_points() -> None:
    for name, (x, y) in d.load_points().items():
        print(f"{name}\t{x:g},{y:g}")


def cmd_template(name: str, x: str, y: str, w: str, h: str, png: str | None = None) -> None:
    """Save a template from a live screenshot or a PNG of any size (rescaled to view space)."""
    with d.saved_profile(png):
        _, view = screen.view_from(("--png", png) if png else ())
        box = tuple(d.to_int(v, label, 0, 2000) for v, label in ((x, "X"), (y, "Y"), (w, "W"), (h, "H")))
        if (d.templates_dir() / f"{name}.png").exists():
            print(f"replacing template {name}")
        d.save_template(name, view, box)


def cmd_text(*args: str) -> None:
    rest, view = screen.view_from(args)
    scored = "--confidence" in rest
    rest = [arg for arg in rest if arg != "--confidence"]
    region = None
    if rest:
        if len(rest) != 4:
            sys.exit("usage: hsr text [X Y W H] [--confidence] [--png FILE]")
        x, y, w, h = (d.to_float(v, "region", 0, 2000) for v in rest)
        region = tuple(round(v) for v in (x, y, x + w, y + h))
    try:
        rows = screen.game_text(view, "ocr_text", region, scored=scored)
    except screen.NotificationVisible as error:
        print(error)
        return
    for row in sorted(rows, key=lambda r: (r[1], r[0])):
        x, y, w, h, text = row[:5]
        confidence = f" {row[5]:.2f}" if scored else ""
        print(f"{x} {y} {w} {h}{confidence}\t{text}")


def cmd_affixes() -> None:
    print(json.dumps(board.saved_affixes(), ensure_ascii=False))


def cmd_observe(*args: str) -> None:
    """Return one observation without tapping or saving a full-screen OCR transcript."""
    args = list(args)
    previous = None
    if "--since" in args:
        index = args.index("--since")
        try:
            previous = json.loads(Path(args[index + 1]).read_text(encoding="utf-8"))
        except (IndexError, OSError, ValueError) as error:
            sys.exit(f"invalid --since file: {error}")
        if not isinstance(previous, dict) or "state" not in previous or "changed" in previous:
            sys.exit("--since needs a full hsr observe JSON object")
        del args[index:index + 2]
    if args and (len(args) != 2 or args[0] != "--png"):
        sys.exit("usage: hsr observe [--png FILE] [--since JSON]")
    with d.saved_profile(args[1] if args else None):
        _, view = screen.view_from(args)
        current = screen.state(view)
        data = {"state": current}
        try:
            if current == "board":
                rows = screen.game_text(view, "ocr_observe")
                data.update(dataclasses.asdict(board.full_status(view, rows)))
                report = readiness.inspect_board(view, rows)
                units = {}
                chests = sorted(board.chest_slots(view, rows))
                for token in board.slot_tokens("all", view):
                    if token in chests or not board.occupied(view, token):
                        continue
                    name = report.names.get(token) or roster_cache.cached(roster_cache.portrait_key(view, token))
                    units[token] = {"stars": board.stars(view, token), "name": name}
                    if token[0] != "b" and board.misplaced(view, token):
                        units[token]["wrong_row"] = True
                data.update(free_bench=report.free_bench, orbs=len(board.find_orbs(view)),
                            chests=chests, units=units, items=report.items,
                            equipped=report.equipped, projector=report.projector, promotions=report.promotions,
                            bonds=[board.bond_line(view, bond) for bond in parse.bond_rows(rows)],
                            protagonist=screen.launch_button(view, rows) == "lead")
                if report.unreadable_copies:
                    data["unreadable_copies"] = report.unreadable_copies
            elif current == "shop":
                cards = screen.game_shop_cards(view)
                text = ocr.refresh_button_text(view)
                price = ocr.refresh_price(view, text)
                count = re.search(r"\d+", text)
                free = (int(count[0]) if count else None) if price == 0 else (0 if price is not None else None)
                data.update(cards=cards, gold=ocr.gold(view), refresh_price=price, free_refreshes=free)
            elif current == "choice":
                rows = screen.game_text(view, "ocr_look")
                data["details"] = [f"  {i}: {' | '.join(card)}"
                                   for i, card in enumerate(parse.dialog_cards(current, rows), 1)]
                data["strategy_resets"] = [dialogs.strategy_resets(rows, i) for i in range(3)]
            elif current == "final":
                screen.check_notification(view)
                data.update(outcome="LOST" if flow.run_lost(view) else "WON", details=[])
            elif current == "unknown":
                screen.game_banner_rows(current, view)
            else:
                data["details"] = flow.game_details(current, view)
            data["next"] = flow.NEXT_STEP.get(current, "hsr look")
            if current == "choice":
                resettable = [str(i) for i, n in enumerate(data["strategy_resets"], 1) if n]
                data["next"] = "hsr pick N"
                if resettable:
                    data["next"] += " / hsr strategy-reroll " + " ".join(resettable)
            if data.get("protagonist"):
                data.update(blocked="protagonist", next="hsr lead-open")
            if current == "protagonist":
                data.update(blocked="protagonist", next="hsr lead SLOT 1|2 or hsr lead-reroll N")
        except screen.NotificationVisible:
            data = {"state": current, "blocked": "notification", "details": [screen.NOTIFICATION_NOTICE], "next": "hsr look"}
        if previous is not None and previous["state"] == current:
            data = json.loads(json.dumps(data))
            changed = {key: value for key, value in data.items() if key != "state" and previous.get(key) != value}
            for removed in previous.keys() - data.keys():
                changed[removed] = None
            data = {"state": current, "changed": changed}
        print(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def cmd_find(*args: str) -> None:
    rest, view = screen.view_from(args)
    if len(rest) != 1:
        sys.exit("usage: hsr find TEXT [--png FILE]")
    hits = parse.find(screen.game_text(view, "ocr_find"), rest[0])
    if not hits:
        sys.exit(f"not found: {rest[0]}")
    for row in hits:
        cx, cy = parse.center(row)
        print(f"{cx:.0f},{cy:.0f}\t{row[4]}")


def cmd_tap_text(text: str, nth: str = "1") -> None:
    index = d.to_int(nth, "N", 1, 50)
    if not text.strip():
        sys.exit("TEXT must not be empty")
    hits = parse.find(screen.game_text(screen.grab_view(), "ocr_find"), text)
    if len(hits) < index:
        sys.exit(f"found {len(hits)} boxes with {text!r}, wanted #{index}")
    cx, cy = parse.center(hits[index - 1])
    d.run(f"tap {cx:.0f},{cy:.0f}; wait 1.5")
    flow.look()


def cmd_back(times: str = "1") -> None:
    for _ in range(d.to_int(times, "TIMES", 1, 5)):
        d.back()
    screen.report()


DEVICE_COMMANDS = {
    "doctor": cmd_doctor, "wifi": cmd_wifi, "shot": cmd_shot, "zoom": cmd_zoom, "pix": cmd_pix,
    "do": d.run, "point": cmd_point, "points": cmd_points, "template": cmd_template,
    "affixes": cmd_affixes, "history": run_history.show, "last-damage": run_history.last_damage, "observe": cmd_observe, "text": cmd_text, "find": cmd_find, "tap-text": cmd_tap_text, "back": cmd_back,
}
COMMANDS = {**stream.COMMANDS, **flow.COMMANDS, **dialogs.COMMANDS, **board.COMMANDS, **armor.COMMANDS, **rewards.COMMANDS, **track.COMMANDS, **perks.COMMANDS,
            **DEVICE_COMMANDS}


def usage(name: str) -> str:
    pattern = re.compile(rf"\bhsr {re.escape(name)}(\s|$)")
    lines = [line.strip() for line in __doc__.splitlines() if pattern.search(line)]
    return "usage: " + (lines[0] if lines else f"hsr {name}")


def main(argv: list[str]) -> None:
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return
    name, args = argv[1], argv[2:]
    if name not in COMMANDS:
        sys.exit(f"unknown command: {name}\n{__doc__}")
    try:
        inspect.signature(COMMANDS[name]).bind(*args)
    except TypeError:
        sys.exit(usage(name))
    if name in {"pick", "strategy-reroll", "supply", "encounter", "lead", "lead-reroll", "rail-buy", "armor-reselect", "dream", "expert", "contract",
                "choose", "chest", "select", "place", "equip", "craft", "buy", "sell", "level", "roll", "prep"}:
        run_history.record("request", [name, *args])
    COMMANDS[name](*args)


if __name__ == "__main__":
    main(sys.argv)
