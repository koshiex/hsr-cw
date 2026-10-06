---
name: hsr-currency-wars
description: Use when asked to play, continue or automate Honkai: Star Rail «Валютные войны» (Currency Wars, 货币战争) on an Android phone or tablet connected over adb (USB or Wi-Fi), or to extend the hsr adb CLI for that mode.
---

# HSR Currency Wars over adb

## Overview

You decide; the `hsr` CLI acts. `hsr look` tells what is on screen and the next command; `fight`, `cont` and
`start` end with the same output, so a turn is usually one command. Fights are HSR auto-battle: never script combat.

- CLI: `~/git/hsr-cw/hsr` (no args = full help, wrong args = that command's usage).
- Code: `device.py` adb/points/templates, `screen.py` screen detection and recovery, `parse.py` pure OCR parsers,
  `board.py` preparation and board readout, `dialogs.py` decisions, `flow.py` look/fight/start/finish, `rewards.py`.
- Rules: `references/rules.md` (section 0 = facts checked in the client). Strategy: `references/meta.md`.
- Progress, past runs and the to-do list: `STATUS.md`. Read it first, update it at the end.
- Use the client's Russian names everywhere (`roll`, `craft`, `chests` match OCR text): «Искорка» and «Искра»,
  «Химеко: Нова» and «Химеко» are different cards.

## Setup

1. Run every `hsr`/`adb` command with the sandbox disabled (Bash tool `dangerouslyDisableSandbox: true`): adb needs localhost:5037, and Vision OCR cannot load its model inside the sandbox (`ocr failed`).
2. Wi-Fi: `hsr wifi IP:PORT CODE` with the pairing address and code from «Отладка по Wi-Fi → Сопряжение с помощью кода». The code changes every time; Mac and device must share a subnet; VPN can hijack the route.
3. `hsr doctor`: device, resolution profile, game in foreground, OCR helper. If `./ocr` is missing: `swiftc -O ocr.swift -o ocr`.
   Then `hsr stream start` (needs `ffmpeg`): live frames in ~0.5 s instead of ~6 s screencaps over Wi-Fi.
   The daemon restarts the 3-minute recording by itself; `hsr stream status` shows the frame age.
   USB works too (`adb devices` lists the tablet's serial); when Wi-Fi drops, ask for a cable or a new pairing code.
   After any reconnect: `hsr stream stop; hsr stream start` (the daemon records the old device).
4. Ask the user to enable Do Not Disturb: banners cover the top bar and make every screen `unknown`.
5. The user may take the device away mid-run: stop at once; the game keeps the run for `hsr start`.

## Loop

`hsr look` → decide → one command. `look` prints `next:` for every known screen:

| state | command |
|---|---|
| `menu`, `mode`, `difficulty`, `resume` | `hsr start` (also resumes; prints opponent previews it passes) |
| `choice`, `supply`, `encounter`, `expert`, `chest` | read the cards printed by `look`, then `hsr pick` / `supply` / `encounter 1\|2` / `expert` / `chest N` |
| `companion`, `festivities` | `look` shows each card and `[picked]`; `hsr select` keeps it, `hsr select N` picks card N |
| `board`, `shop` | prepare (below), then `hsr fight` |
| `notfull` | deploy more units (board commands cancel the warning), or `HSR_FORCE=1 hsr fight` |
| `result`, `stagemap`, `preview`, `invasion` | `hsr cont` (banners are printed before they are passed) |
| `final`, rank screens | `fight` says won or LOST; `hsr finish`, then the rewards round (Jade plan) |
| `hack` (Silver Wolf 999), `wish` (Грааль судьбы «Испытания желаний») | `look` prints both cards, `hsr choose 1\|2`; board commands stop on them |
| `battle` | `hsr fight` attaches and waits |
| `unitpanel` | `hsr back` |
| `unknown` | read the screenshot, `hsr text` / `hsr find TEXT`, `hsr tap-text TEXT`; add a template |

Board readout (`look`, `board`, `prep`), three lines from one screenshot:
```
node 2-5 Встреча | HP 100 | gold 47 (+4 interest) | level 7 (xp 0/48) | units 6/7 | enemy difficulty 30 | streak 8
field f1:1★ f2:1★! f3:2★ f4:1★ | off o1:2★ o2:2★ | bench b1:1★ b2:1★ b8:1★ b9:1★ (4/9)
bonds: Навигатор; Пробитие 2/4/6/9 (on 2); Экипаж экспресса 2/4/6 (on 2); Сяньчжоу 1/3 (off); ...
```
`!` = unit in the wrong row (red position icon, empowerment lost: move it). `(off)` bonds show count/next threshold.
Names are not in the readout: `hsr units` (about 2 s per unit) or `hsr info SLOT`.

**Ore every node.** Crystal ore orbs (blue and grey balls on the right half of the board) carry gold, items,
consumables and units; unopened ore is lost value. The readout prints `ORE ORBS N: hsr orbs` while any are left,
and `fight` presses them before the battle. A full bench blocks unit orbs (`orbs left: N (bench full…)`):
`hsr sell` spares, open chests (`hsr chests`), then `hsr orbs` again.

**Equip every item.** Items left in the column do nothing; the readout prints `ITEMS N unequipped` while any are
there. Craft pairs (`hsr craft A B`, recipes in rules.md §0) and `hsr equip NAME SLOT` before each fight.

Prepare a node: `hsr prep MAX NAME...` (orbs, chests, roll, readout) → `hsr sell` spares → `hsr place b5:o2` →
`hsr craft "Перочинный нож" "Счастливая звезда"` → `hsr equip "Огненная буря" f1` → `hsr level N` → `hsr fight`.

Slots: `b1`-`b9` bench, `f1`-`f4` «На поле», `o1`-`o6` «Вне поля» (`o7` with Peppy), items `e1`-`e6` right column,
`e7`-`e12` middle, `e13`-`e18` left. Consumables (furnace, projector) sit above the items: drag them with
`hsr place 1262,160:e2` (furnace onto an item) or `hsr place 1262,160:b3` (projector onto a unit). Deployed units (field + off-field) are capped by level; the field holds at most 4;
the same character cannot be deployed twice (the drag silently does nothing: check `units` in the readout).

Items: tap an item for its tooltip: it lists every recipe that uses it («Список доступного для синтеза»). Verified
recipes are in rules.md §0. In a unit panel «Рекомендуемая экипировка» → «Синтез» builds a recommended item from
the column straight onto that unit. Supply characters arrive with their items equipped.

Gold: `roll MAX NAME...` always buys matching cards and verifies each purchase; it rerolls (2 gold) only while gold
stays at `HSR_FLOOR` (default 50 = max interest). `level N` and `xp` also keep `HSR_FLOOR`. Spend down with
`HSR_FLOOR=0` (plane 3, or when the carry is missing). Quote names with spaces or colons.

Offline (no device): `HSR_PROFILE=3200x2136 hsr look --png FILE` and `hsr text --png FILE` work on saved screenshots.

## Jade plan

**Priority: jade and rank only.** Skip trials and tasks that pay no jade (wish trials, «Переплетение связей»,
most mission tabs, guide tasks without jade): take them only when they come for free on the way. Do not spend
turns or gold chasing them. Jade sources, in order: bond quests on the final board, chapter rewards of the guide
(100 each), «Обычное испытание» missions, promotion levels 30/55/…, weekly points.

- Biggest source: «Соединение связи», 20 jade per bond threshold active **at the moment a run is won**.
  Finished quests are not paid until claimed: `hsr bondquests` claims them (red «!» on the jade icon) and lists
  the open ones. Before the final boss (3-7) rearrange the board to light as many open
  thresholds as possible: sell or bench units that only feed done bonds, deploy ones that complete open bonds.
- At A5+ a lit threshold usually pays twice: the base quest and its «(A5+)» copy (run 12: Belobog 4 + Grail 4 =
  80 jade). Prefer thresholds that still have both open.
- Top two quests per bond also count in Quick game (shorter runs, no rank change); the rest need Standard.
- From Purple Gold (A5) each bond card has a third quest for its top threshold at A5+, and the «Высшая партия»
  missions open: same final-board planning, more jade.
- After every run: `hsr finish` → `hsr claim` → `hsr promo` → `hsr bondquests` → `hsr weekly`.
- Once per season, and when the currency grows: `hsr perks` (seasonal advantage tree; permanent tree with
  `hsr perks permanent`). The weekly 18000 points pay 225 jade and a Star Rail Pass.
- Guide (Руководство) tasks need the tracking features: `hsr track bond NAME` twice for «2 связи одновременно».
  For «синтезируйте 5 продвинутых»: `hsr track items SLOT`, then wait for the hint at the top right (two simple
  items = tracked item → unit portrait, ✓ and «Отменить»). Only ✓ there counts (3/5 → 4/5); plain crafts and
  «Синтез» in the recommended panel did not. Tracking switches off when that unit's three slots are full: track
  another unit then. While the hint is open it covers the top of the item column.

## Decisions that worked (A2-A5, Zero-Sum Game, 4.6)

- Carry: «Химеко: Нова» 3★ with «Огненная буря» + 2 «Высокочастотная бензопила»; «Экипаж экспресса» 4 + «Очки навыков» 4;
  «Дань Хэн: Пожиратель Луны» on the field, «Искорка» and «Керидра» off-field. Two SSS runs at 100 HP.
- At A2-A3 the strongest board and the streak mattered more than interest; hold 50 gold only once the carry is 2★.
- No 2★ carry by boss 1-9 means boss 2-7 can be lost (run 3): level and roll earlier then.
- Easy encounters keep the streak. From A4 encounters have a minimum progress (miss = no reward, bigger HP loss):
  take the hard branch only with a strong board.
- A4: «Уникальные акции Охота на волков» start → Цзяоцю, Фэйсяо, Линша, Цзинлю, Яньцин, Юньли (Охота 6),
  Ratio 3★ on the field, every item equipped (wolves gain XP from items): SSS at 100 HP.
- A5 is a big step: HP starts at 80, a 2★ team lost plane 2 with Фаенон (run 6). Run 7 held 100 HP with
  Аглая 2★ from «Повышение боевой мощи», «Движение звёзд» (a cost-1 unit 3★ each fight), all units 2★ by plane 3.
  Фаенон's «Спаситель» copies field bond effects but does not count toward thresholds.
- A5 encounters in plane 3: a lost encounter III **and** a lost encounter II both cost 60 HP on 3-5 (runs 7 and
  10). Take encounter I there unless the board wins with HP to spare; a 1★-heavy board then dies on 3-7 (run 10).
- Lost A5 runs (10, 13) both lost plane-1 fights with 1★ cost-1/2 boards; losses grow per plane (~6, ~12-16, ~20 HP),
  so an early loss streak is fatal by plane 3. Won runs had a 2★+ core by 1-6 (strategy units, contracts, Acheron 2★
  from «Осадка талантов»). Buy copies before XP: `level` spends the gold first.
- Plane-3 boss 3-7 at A5 needs mostly 2★ units with items; level 9 and three 2★ carries were not enough in run 10.
- «Временный контракт» gives 8 «Проектор сотрудника» for one node: drag one onto a unit of cost ≤3
  (`hsr place 1192,165:f2`, the projector sits left of the furnace) to get a 1★ copy. Run 8 made Rin 3★, Хохо,
  Gilgamesh and Керидра 2★ from one strategy. Free bench slots first.
- Wish trials (Грааль судьбы 2+: Rin, Gilgamesh, Saber): «Купите 12 опыта» is free value; «потеряйте 10 HP за 2 битвы»
  pays 20 free rerolls: `roll` uses free rerolls past `HSR_FLOOR` (read from the shop's refresh button).
- Final-board planning by bond quests works: run 9 (FUA 7 with Ratio off-field, KMM 3 via Topaz from «Наём
  эксперта+» contracts) paid 100 jade in one win. Units in the wrong row still count for bonds.
- In-run «Руководства» (top bar, 1118,55) lists team guides matched to your units; «Использовать руководство»
  marks those units in the shop (guide chapter 3 task). The encounter screen also has «К меню подготовки».
- Strategies that paid off: «Повышение боевой мощи» (2★ cost-1 carry that grows every node), «Движение звёзд»
  (a deployed cost-1 unit is 3★ in every fight), «Оптовый торговец оружием» (one simple item of each type after the
  next boss: ~9 items), «Достаточный капитал+» (+45 gold in plane 3: levels for more bond slots), «Бесплатный обед»
  (11 free rerolls), «Фокус на настоящем» (next purchase becomes 2★: buy a key unit right after), «Бесконечный цикл»
  (Фаенон copies at each plane), «Пёс Асты!» (Peppy: extra off-field slot).
- From A4 there are two affixes, from A6 three: read the printed preview/invasion text; meta.md §6 lists affixes that
  justify a restart (no restart command yet).

## Pitfalls

- Close panels with BACK (`hsr back`), never with taps: with a panel open, b8/b9 land on «Подробнее»/«Продать».
- Orbs ignore instant `input tap`; `orbs` presses one orb at a time for 120 ms on a fresh frame (they drift).
- Item slots reorder after every craft or unequip; `craft`/`equip` by item name re-read the column first.
- A full bench (9) blocks buying; `roll` stops when a purchase does not go through: `hsr sell` spares, then roll.
- Read every command's output before the next one. Chaining `fight` right after `supply`/`encounter` skipped
  carry copies in the shop twice. After a dialog: `look`, then shop decisions, then `fight`.
- «Бесплатное обновление N» on the shop: the next N rerolls cost nothing; gold does not drop.
- An ore unit with a full bench blocks «К сражению» («Зона подготовки заполнена»); `fight` says so: sell, then fight.
- «Кость произвольности» needs a unit with three empty item slots («Условия не выполнены» otherwise); it adds two
  random advanced items. «Пробный» on a card only means the account does not own that character (trial build).
- If adb loses the device mid-fight, `fight` used to watch a frozen stream frame; now stale frames (>20 s) are
  dropped and the command fails on screencap. An emulator is never picked on its own (HSR_SERIAL to force it).
- `fight` exits after 40 s if the fight did not start: read `stuck.png` in the work folder, fix by the table, rerun.
- Bond dialogs that pop up during `place` are decided automatically (keep the pick, else card 1). When the pick
  matters: `HSR_PICK=ask hsr place b3:f2` leaves the dialog open, then `hsr look` and `hsr select N`.
