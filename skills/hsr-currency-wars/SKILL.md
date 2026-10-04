---
name: hsr-currency-wars
description: Use when asked to play, continue or automate Honkai: Star Rail «Валютные войны» (Currency Wars, 货币战争) on an Android phone or tablet connected over adb, or to extend the hsr adb CLI for that mode.
---

# HSR Currency Wars over adb

## Overview

You play through screenshots and taps. The `hsr` CLI does the device work:
fast screenshots, batched taps and drags, named screen points per resolution.
You decide at the planning screens. Fights are standard HSR turn-based combat on auto.

CLI: `~/git/hsr-cw/hsr` (run `hsr` without arguments for help).
Rules: `references/rules.md`. Strategy: `references/meta.md`. Screen map: `references/screens.md`.

## Setup

1. Run every `hsr` and `adb` command with the sandbox disabled. adb needs a socket on
   localhost:5037; inside the sandbox it fails with
   `could not install *smartsocket* listener: Operation not permitted`.
2. `hsr doctor` — device, resolution, profile file, game in foreground.
3. Screenshots go to `/tmp/claude-501/hsr/<name>.png`, 1400 px wide. Read them with the Read tool.
   Do not rely on `$TMPDIR`: it differs between sandboxed and unsandboxed shells.
4. Ask the user to enable Do Not Disturb: notification banners cover the top bar.

## Loop

1. `hsr shot` and read the screen.
2. Decide, then send the whole turn as one batch:
   `hsr do "tap shop; wait 0.8; tap shop2; wait 0.6; tap shop; wait 1; drag b5 f2 700; wait 1; shot s"`.
3. Read the final shot and verify the result before the next batch.
4. Fight: `tap to_battle`, then tap `battle_auto` if the auto icon is not gold.
   Poll with `hsr do "wait 25; shot s"` until «Испытание завершено», then `tap result_continue`.
   Do not script fights further: auto-battle is the agreed approach.

## Quick reference (3200x2136 profile, view coordinates)

| Point | What |
|---|---|
| `shop` | open or close the shop («Магазин» / «Скрыть») |
| `shop1`..`shop5` | shop cards (top row, shop open) |
| `refresh`, `buy_xp` | reroll shop, buy XP («Покупка опыта») |
| `b1`..`b9` | bench (bottom row) |
| `f1`..`f4` | «На поле» slots, shop closed |
| `o1`..`o6` | «Вне поля» slots, shop closed |
| `to_battle` | «К сражению» |
| `battle_auto`, `battle_speed` | in-fight auto and speed toggles |
| `result_continue` | «Продолжить испытание» |
| `card1`..`card3`, `strat1`..`strat3`, `confirm` | start investment and strategy choices |

`hsr points` lists all points. Save new ones with `hsr point NAME X Y`.

## Common mistakes

- Taps during transitions are lost. After any screen change take a new shot before acting.
- Board slot positions shift while the shop is open. Drag with the shop closed.
- The deploy counter («4/4») covers «На поле» and «Вне поля» together. A drag beyond the limit fails silently.
- Drag onto an occupied slot swaps the units.
- A card with a green circle in the shop progresses a bond you already have (не подтверждено).
