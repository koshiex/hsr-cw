---
name: hsr-currency-wars
description: Use when asked to play, continue or automate Honkai: Star Rail «Валютные войны» (Currency Wars, 货币战争) on an Android phone or tablet connected over adb (USB or Wi-Fi), or to extend the hsr adb CLI for that mode.
---

# HSR Currency Wars over adb

## Overview

You decide; the `hsr` CLI acts. `hsr look` tells what is on screen (cards, board status, result, unit)
and the next command; `fight` and `cont` end with the same output, so a turn is usually one command.
Fights are HSR auto-battle: never script combat.

- CLI: `~/git/hsr-cw/hsr` (no args = full help, wrong args = that command's usage).
- Code: `device.py` adb/points/templates, `screen.py` screen detection and recovery, `parse.py` pure OCR parsers,
  `board.py` preparation, `dialogs.py` decisions, `flow.py` look/fight/start/finish, `rewards.py`, `ocr.swift` Vision OCR.
- Rules: `references/rules.md`. Strategy and meta: `references/meta.md` (read before the first decision).
- Progress, past runs and the to-do list: `STATUS.md`. Read it first, update it at the end.

## Setup

1. Run every `hsr`/`adb` command with the sandbox disabled (Bash tool `dangerouslyDisableSandbox: true`): adb needs localhost:5037 (`could not install *smartsocket* listener: Operation not permitted`).
2. Wi-Fi: `hsr wifi IP:PORT CODE` with the pairing address and code from «Отладка по Wi-Fi → Сопряжение с помощью кода». The code changes every time; Mac and device must share a subnet; VPN can hijack the route.
3. `hsr doctor`: device, resolution profile, game in foreground, OCR helper. If `./ocr` is missing: `swiftc -O ocr.swift -o ocr`.
4. Ask the user to enable Do Not Disturb: banners cover the top bar and break templates.
5. The user may take the device away mid-run: stop at once; the game keeps the run for `hsr start`.

## Loop

`hsr look` → decide → one command. `look` prints `next:` for every known screen:

| state | command |
|---|---|
| `menu`, `mode`, `difficulty`, `resume` | `hsr start` (also resumes a saved run) |
| `choice`, `supply`, `encounter`, `expert`, `chest` | read the cards printed by `look`, then `hsr pick` / `supply` / `encounter 1\|2` / `expert` / `chest N` |
| `companion`, `festivities` | `hsr select` keeps the pick, `hsr select N` picks card N (board commands close it by themselves) |
| `board`, `shop` | prepare (below), then `hsr fight` |
| `notfull` | deploy more units, or `HSR_FORCE=1 hsr fight` |
| `result`, `stagemap`, `preview`, `invasion` | `hsr cont` |
| `final`, rank screens | `hsr finish`, then `hsr claim` (mission jade) and `hsr promo` |
| `battle` | `hsr fight` attaches and waits |
| `unitpanel` | `hsr back` |
| `unknown` | read the screenshot, `hsr text` / `hsr find TEXT`, `hsr tap-text TEXT`; add a template |

Prepare a node: `hsr prep MAX NAME...` (orbs, chests, roll, then `units 6/7 | level 7 | gold 47`) →
`hsr sell` spares → `hsr place b5:o2` → `hsr items` → `hsr craft "Перочинный нож" "Счастливая звезда"` →
`hsr equip "Огненная буря" f1` → `hsr level N` if a slot or bond threshold is needed → `hsr fight`.
`hsr units` names every unit (about 2 s each); `hsr info SLOT` names one.

Slots: `b1`-`b9` bench, `f1`-`f4` «На поле», `o1`-`o6` «Вне поля» (`o7` with Peppy), `e1`-`e6` item column and
`e7`-`e9` its overflow column. `SRC:DST` drags SRC onto DST. Units deployed (on-field + off-field) are capped by level;
on-field holds at most 4; the same character cannot be deployed twice.

`hsr roll MAX NAME...`: MAX is the number of rerolls (2 gold each), not gold. Each pass buys every card matching any
NAME, then rerolls; it stops before gold drops below `HSR_FLOOR` (default 50 = max interest) or after two unreadable
shops. Quote names with spaces or colons: `hsr roll 6 "Керидра"`, `HSR_FLOOR=0 hsr roll 15 "Химеко: Нова"`.

Offline (no device): `HSR_PROFILE=3200x2136 hsr look --png FILE` and `hsr text --png FILE` work on saved screenshots.

## Decisions that worked (A2-A3, Zero-Sum Game, 4.6)

- Carry: Himeko: Nova 3★ with Firestorm Surge + 2 High-frequency Chainsaw; Express Cohort 4 + Skill Points 4;
  Dan Heng: Imbibitor Lunae on field, Sparkle and Cerydra off-field. Two SSS runs at 100 HP.
- Planes 1-2: hold 50 gold for max interest. Plane 3: spend down (`HSR_FLOOR=0`).
- No 2★ carry by boss 1-9 means boss 2-7 can be lost: level and roll earlier then.
- Easy encounters keep the streak; a hard one is fine only with a strong board.
- Supply: a carry copy, or the knife/star/skates that completes the carry's items.

## Pitfalls

- Close panels with BACK (`hsr back`), never with taps: with a panel open, b8/b9 land on «Подробнее»/«Продать».
- Orbs ignore instant `input tap`; `orbs` uses 120 ms presses. Some grey orbs never open.
- Item slots reorder after every craft or unequip; `craft`/`equip` by item name re-read the column first.
- `roll` names: full names ("Химеко: Нова"); "Химеко" also buys the expert Himeko. Check `bought:`.
- A full bench (9) dims the shop and blocks buying: `hsr sell` spare copies before `roll`.
- `fight` exits after 40 s if the fight did not start: read `stuck.png` in the work folder, fix by the table, rerun.
- Telegram banners or other overlays make every screen `unknown`: dismiss them, then `hsr look`.
