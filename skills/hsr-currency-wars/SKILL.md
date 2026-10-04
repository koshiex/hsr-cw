---
name: hsr-currency-wars
description: Use when asked to play, continue or automate Honkai: Star Rail «Валютные войны» (Currency Wars, 货币战争) on an Android phone or tablet connected over adb (USB or Wi-Fi), or to extend the hsr adb CLI for that mode.
---

# HSR Currency Wars over adb

## Overview

You decide; the `hsr` CLI acts. Every screen-changing command prints `<state> <screenshot>`,
so most turns need one command and one look. Fights are HSR auto-battle: never script combat.

- CLI: `~/git/hsr-cw/hsr` (no args = full help). Code: `device.py` (adb, points, templates), `cw.py` (mode commands), `ocr.py` + `ocr.swift` (macOS Vision OCR).
- Rules: `references/rules.md`. Strategy and meta: `references/meta.md`. Read meta before the first decision.

## Setup

1. Run every `hsr`/`adb` command with the sandbox disabled (Bash tool `dangerouslyDisableSandbox: true`): adb needs localhost:5037 (`could not install *smartsocket* listener: Operation not permitted`).
2. Wi-Fi: `hsr wifi IP:PORT CODE` with the pairing address and code from «Отладка по Wi-Fi → Сопряжение с помощью кода». Mac and device must share a subnet; VPN can hijack the route.
3. `hsr doctor`: device, resolution profile, game in foreground. New resolution = new `profiles/<WxH>/`: re-save points and templates.
4. If `./ocr` is missing: `swiftc -O ocr.swift -o ocr`.
5. Ask the user to enable Do Not Disturb: banners cover the top bar and break templates.

## Loop: act by state

| state | do |
|---|---|
| `menu`, `mode`, `difficulty`, `resume` | `hsr start` (also resumes a saved run) |
| `choice` | `hsr read` (card texts), then `hsr pick N` |
| `supply` | `hsr read`, then `hsr supply N` (4 or 5 cards) |
| `encounter` | `hsr read`, then `hsr encounter 1` (easy) or `2` (hard) |
| `expert` | `hsr read`, then `hsr expert N` (adds that expert to the shop) |
| `companion`, `festivities` | `hsr select` keeps pick; `hsr select N M` picks card N of M (board commands auto-close it) |
| `chest` | `hsr chest N`; `hsr chests` opens every bench chest by item preference |
| `notfull` | deploy more units (or `HSR_FORCE=1 hsr fight`) |
| `board`, `shop` | prepare (below), then `hsr fight` |
| `stagemap`, `preview`, `invasion`, `result` | `hsr cont` |
| `final` | `hsr finish` (rank-up, summary, back to menu) |
| `unitpanel` | `hsr board` closes it |
| `unknown` | `hsr shot`, read it, add a template for the new screen |

Prepare a node: `hsr orbs` → `hsr chests` → `hsr shop` (gold and card names) → `hsr roll` or `hsr buy N` →
`hsr sell`, `hsr xp`, `hsr place b5:o2 e1:f3` → `hsr items` → `hsr craft eA eB` → `hsr board` (units/level/gold) → `hsr fight`.
`hsr info SLOT` prints a unit's name, bonds and position via OCR.

Slots: `b1`-`b9` bench (bottom row, left to right), `f1`-`f4` «На поле», `o1`-`o6` «Вне поля» (`o7` with Peppy),
`e1`-`e6` item column on the right and `e7`-`e9` the second column that appears on overflow. `SRC:DST` drags SRC onto DST.
Units deployed = on-field + off-field, capped by level (`hsr board` prints `units 6/7`); on-field holds at most 4.
A full bench (9) blocks buying: `hsr sell` spare copies first.

After the run: `hsr finish`, then `hsr claim` (mission jade) and `hsr promo` (promotion rewards); `hsr missions` lists open missions.
Current progress and the to-do list: `STATUS.md`.

`hsr roll MAX NAME...`: MAX is the number of rerolls (2 gold each), not gold. Each pass buys every card
matching any NAME (no copy cap), then rerolls; it stops early when the next reroll would drop gold below
`HSR_FLOOR` (default 50 = max interest). Quote names with spaces or colons. Examples:
`hsr roll 6 "Керидра"` (keeps 50 gold), `HSR_FLOOR=0 hsr roll 15 "Химеко: Нова"` (spend everything).

## Decisions that worked (A2, Zero-Sum Game, 4.6)

- Carry: Himeko: Nova 3★ with Firestorm Surge + 2 High-frequency Chainsaw; 4 Express Cohort + 4 Skill Points; Cerydra, Sparkle, Jade off-field. Won all 15 nodes at 100 HP.
- Planes 1-2: hold 50 gold for max interest (`roll` stops at `HSR_FLOOR`, default 50). Plane 3: spend down (`HSR_FLOOR=0`).
- Level when a bond threshold or the carry needs a slot, not by default.
- Easy encounters keep the streak; hard ones are not worth it in plane 3.
- Supply: take a carry copy or the item that completes the carry's build.

## Pitfalls

- Close panels with Android BACK (`d.back()`), never with taps: with a panel open, b8/b9 land on «Подробнее»/«Продать».
- Orbs ignore instant `input tap`; `orbs` uses 120 ms presses. Some grey orbs still never open.
- Item slots reorder after every craft or unequip, and advanced items move to the end: run `hsr items` before each `craft`.
- The craft ✓ follows the target item row; `craft` handles it, raw taps do not.
- Off-field slots shift when a bond unit (Peppy) adds a 7th box; `oN` tokens adapt, raw coordinates do not.
- `roll` names: use full names ("Химеко: Нова"); "Химеко" also buys the expert Himeko.
- Free the bench before `roll` with `hsr sell`: with 9 units on the bench the shop dims and OCR reads no names.
- No strong carry 2★ by boss 1-9 means the boss 2-7 can be lost: level and spend earlier in that case.
- Card-name OCR can reverse short words or mix Latin letters; `roll` matches fuzzily at 0.8. Check `bought:`.
- `fight` exits after 40 s if the fight did not start: read `/tmp/claude-501/hsr/stuck.png`; usually an open panel or a new dialog. Handle it by the state table, then rerun `fight`.
- Placement limit counts on-field + off-field; a drag past it fails silently.
