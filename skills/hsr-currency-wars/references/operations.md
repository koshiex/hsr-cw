# Расширенный справочник CLI и архив игровых наблюдений

## Overview

You decide; the `hsr` CLI acts. `hsr look` tells what is on screen and the next command; `fight`, `cont` and
`start` end with the same output, so a turn is usually one command. Fights are HSR auto-battle: never script combat.

- CLI: `~/git/hsr-cw/hsr` (no args = full help, wrong args = that command's usage).
- Code: `device.py` adb/points/templates, `screen.py` screen detection and recovery, `parse.py` pure OCR parsers,
  `board.py` preparation and board readout, `dialogs.py` decisions, `flow.py` look/fight/start/finish, `rewards.py`.
- Rules: `rules.md` (section 0 = facts checked in the client). Strategy: `meta.md`.
- Progress, past runs and the to-do list: `STATUS.md`. Read it first, update it at the end.
- Use the client's Russian names everywhere (`roll`, `craft`, `chests` match OCR text): «Искорка» and «Искра»,
  «Химеко: Нова» and «Химеко» are different cards.

## Сезон 4.7

С 11 ноября 2026 года актуален сезон «Путешествие в картину» (Voyage Into the Canvas). В нём появились Escapade и Plot Armor, переработаны связи, стоимость персонажей, роли на поле и вне поля, усиления и экипировка. [Описание сезона HoYoverse](https://www.hoyolab.com/article/47271769).

Начальные разделы `rules.md` и `meta.md` описывают сезон 4.7. В конце каждого файла сохранён архив 4.6. В 4.7 ориентируйся на карточки в клиенте. Если `hsr look` показывает `unknown` или предлагает действие, которого нет на экране, используй `hsr shot` и `hsr text` для диагностики. На планшете 3200×2136 проверены меню, стандартный режим, сложность и выбор инвестиционной среды. После выбора может появиться баннер «Случайность этой партии». На экране Химекошки нажми «Нажмите, чтобы продолжить» в центре, ниже текста баннера. Затем открывается начальное снабжение. На «Закулисном чаепитии» `hsr choose 1` открывает разговор, `hsr choose 2` открывает лечение. На первом посещении пройди подсвеченные шаги обучения. Для лечения затем вызови `hsr cont` на экране «Насладитесь чаепитием». В проверенной партии лечение восстановило 20 HP. После лечения открой награду чаепития. Перед боссом 1-9 экран «Выбор протагониста» принимает `hsr lead SLOT 1|2`. Например, `hsr lead f3 1` выбирает персонажа в третьем слоте на поле и левую Броню протагониста. При активации «Переплетения грёз» выбери двух разных персонажей по списку `hsr look` командой `hsr dream N M`. Далее подготовься и запусти `hsr fight`. Если поток кадров недоступен, используй `HSR_NO_STREAM=1 hsr look` для прямого захвата.

### Короткий цикл для агента

- Для вызова из кода используй `hsr observe`: одна строка JSON с состоянием и следующей командой. На поле она содержит HP, уровень, слоты, связи, кейсы, число орбов, предстоящий выбор протагониста, предметы и повышения Проектором. Неизвестная величина равна `null`. При `blocked=notification` дождись исчезновения системной плашки и снова вызови `hsr observe`. На неизвестном экране используй `hsr look` и узкий `hsr text X Y W H --confidence`. Для сохранённого кадра добавь `--png FILE`. Для сравнения сохрани полный JSON, например `hsr observe > /tmp/hsr-before.json`, затем вызови `hsr observe --since /tmp/hsr-before.json`. При том же экране ответ содержит только изменившиеся поля в `changed`; при переходе вернётся полный новый экран. `hsr units b --fast` использует имена уже прочитанных портретов и открывает панели для остальных. `hsr units b` перечитывает полные панели со связями. После обновления один раз прочитай нужный ряд полностью, чтобы пополнить кэш образцами для поиска с допуском на шум сжатия. Старые записи узнаются по точному совпадению. При противоречии между близкими портретами быстрый режим открывает панель. Если поток после действия показывает старое положение, перепроверь с `HSR_NO_STREAM=1`: время публикации декодированного кадра не измеряет задержку отрисовки до захвата.
- `hsr affixes` возвращает сохранённые предпросмотры этой партии. `hsr history` печатает JSONL с вызванными решениями (`request`), прочитанными результатами узлов (`result`) и итогом партии (`final`). Запись request отражает намерение; успешную покупку или экипировку проверяй по выводу самой команды.
- Начинай с `hsr look`. После `fight`, `cont`, `pick`, `lead` и других команд, которые уже печатают новое состояние и `next:`, используй этот вывод. Повторяй `look` при пустых карточках, после ошибки или если экран сменился.
- `hsr prep MAX ИМЯ...` собирает руду, открывает кейсы, покупает нужные копии и печатает итог поля. В этом вызове промежуточные ряды магазина скрыты. `hsr roll` показывает их, когда нужно проанализировать магазин.
- Пакетируй совместимые перемещения в `hsr place SRC:DST ...`. Если действие открыло новый выбор, разберись с ним до остальных перемещений. По завершении боя читай итог одного вызова `hsr fight`.
- Для расходника сначала прочитай всплывающую подсказку. «Плавильная печь» на предмете меняет его на случайный предмет того же типа, а на персонаже снимает и превращает все его предметы. Сохраняй удачные комплекты. «Карта привилегии» превращает продвинутый предмет в особый. Перетащи её на персонажа через `hsr place X,Y:SLOT`, затем выбери один из его предметов командой `hsr choose N` по карточкам из `hsr look`. «Талисман удачи» предлагает четыре рекомендованных продвинутых предмета для выбранного персонажа. После перетаскивания используй `hsr chest N`. Карта и талисман могут положить результат в колонку: после выбора состояние `inventory` показывает слот для `hsr equip`. Ответ `equipped` подтверждает перенос. При `unknown` сверь инвентарь через `hsr items` и значки под портретом через `hsr ready` или `hsr shot`. Перед боссом посчитай копии каждого основного бойца, включая скамейку (1★ = 1, 2★ = 3). Ранг виден по числу золотых или голубых звёзд под портретом. При `?★` команда `observe` даёт `null`. Если указаны `unreadable_copies`, проверь звёзды перечисленных копий перед применением Проектора. «Проектор сотрудника» даёт копию 1★ для персонажа базовой стоимости ≤3. При 8/9 копий и свободном месте это гарантированное повышение до 3★. Перетащи расходник на бойца и проверь слияние. Координаты расходников уточняй по текущему экрану: ряд расширяется и позиции меняются.

### Как сохранить темп партии

После стартовых узлов наград проверь фактическую боевую силу основного атакующего. Ранняя 2★, подходящий ряд и собранный предмет помогают пережить первые бои. Сверяй покупки с тем, сколько копий героя уже есть на поле и скамейке. Перед боссом вызови `hsr ready`: он ищет Проектор, готовые повышения, инвентарь и свободные места. Для неизвестного портрета сверяй слот через `hsr info SLOT`. После каждого LOST вызови `hsr shop-review`: в отчёте пять карт текущего ряда, цены, баланс, список целей, результат и вырезки магазина и урона. Купи нужное через `hsr buy N [N...]` или `hsr roll 0 ИМЯ...`, затем выполни `hsr shop-review --accept`. Подтверждение относится к одному поражению. До него CLI останавливает ручное обновление, поиск с обновлениями и запуск нового боя. После проигрыша прочитай тройку значений damage в результате. `hsr last-damage` выводит путь к последней вырезке с портретами и цифрами. По ней можно отличить урон персонажа от значка связи. `ΔHP` в `hsr history` берёт HP непосредственно перед этим боем и после него. При `unknown` одно из показаний отсутствует. Лечение и бонусы между узлами входят в предбоевое значение. Решение потратить на опыт сравни с гарантированным усилением через копию, предмет или переход порога связи.

При `bought: unconfirmed` сверь слот магазина и звёзды героя перед следующей покупкой. Награда «Звезда к звезде» за слияние может увеличить баланс сразу после оплаты.

Экономика партии зависит от аффиксов. `hsr roll` и `hsr level` читают стоимость действия, бесплатные обновления и изменение баланса. При изменении аффикса в событии перечитай его текст. Перед выбором состава оцени, что даёт химера и когда наступит её награда. Платный реролл брони оправдан, если хотя бы один из эффектов заметно меняет основной урон, выживаемость или экономику.

### Проверка перед каждым боем

`hsr look` на поле показывает узел, скамейку, состав, связи, руду и свободные предметы. Сверь отчёт с экраном, если команда вывела `?` или предложила действие, которого нет в клиенте. Проверь весь список перед `hsr fight`, в том числе после снабжения, чаепития и перехода между измерениями.

| Что проверить | Где смотреть и что делать |
|---|---|
| Руда | `ORE ORBS` в отчёте и светящиеся круги справа на поле. Собери через `hsr orbs`. Если скамейка заполнена, открой кейсы или продай лишних персонажей. Повтори сбор, пока видимых орбов не останется. |
| Кейсы и жетоны | `bN:chest` в отчёте, кнопка «Открыть» на скамейке. Нажми карточку и прочитай варианты через `hsr look`, затем `hsr chest N` для нужного предмета или команду из `next:` для другого типа награды. Для пакетного открытия укажи приоритеты `hsr chests ИМЯ...`. После открытия проверь скамейку и предметы снова. |
| Протагонист и броня | Кнопка «Выберите протагониста» справа над магазином. Сопоставь эффект обеих карточек с ролью персонажа. Применяй реролл, если хватает отображаемых монет и текущие эффекты не подходят. Команды ниже. |
| Химера и прочие сезонные выборы | На предпросмотре и над полем прочитай название, эффект, условие активации и доступные варианты. Проверь, не ждёт ли экран подтверждения. Используй команду из `next:`. Для неизвестного экрана открой кадр, прочитай `hsr text` и запиши проверенный переход в скилл. |
| Экипировка и расходники | `ITEMS … unequipped`, колонка справа и расходники над ней. `hsr items` показывает названия. Сверь рецепт или подсказку клиента, собери экипировку через `hsr craft A B`, назначь её через `hsr equip NAME SLOT` и проверь результат. |
| Состав и магазин | Сверь лимит высадки, звёзды, подходящий ряд (`!` указывает на штраф) и активные пороги связей. Проверь магазин на копии ключевых персонажей. Если активировались «Серебряные рельсы Освоения», прочитай отдельный «Магазин Освоения». Кнопка открытия слева на поле, рядом с эмблемой поезда. Для первой бесплатной карточки используй `hsr rail-buy unlock`. Затем `hsr look` в магазине показывает остаток отдельной валюты и предложения, `hsr rail-buy 1..4` нажимает соответствующую карточку слева направо. Сверь остаток и смену карточки после покупки. `hsr back` закрывает магазин. Если строка магазина пустая после перехода, повтори чтение после анимации. |

Каждое действие может открыть новый выбор. Прочитай вывод команды и вернись к проверке поля после подтверждения. Перед боссом проверь все пункты повторно. `hsr fight` останавливается, если после сбора руды OCR ещё видит кейс на скамейке. Если что-то оставляешь сознательно, зафиксируй причину в заметках партии.

### Броня протагониста и руда

1. На поле выполни `hsr look`. Если есть `ORE ORBS`, собери их через `hsr orbs`. При «Зона подготовки заполнена» продай запасного через `hsr sell bN` и повтори сбор. Руда может сразу занять освободившийся слот. Продолжай после успешного завершения команды, число нажатий само по себе сбор не подтверждает.
2. Если `next:` сообщает о выборе протагониста, вызови `hsr lead-open`. Он откроет окно и вернёт варианты брони. На планшете кнопка «Выберите протагониста» находится справа над магазином, на месте «К сражению».
3. `hsr lead-reroll N` читает цену выбранной карты и баланс. Для одного обновления передай предел цены: `hsr lead-reroll 2 1` разрешает потратить до одной сезонной монеты на правую карту. Перед следующим обновлением сверь новую цену. Команда назначения `lead SLOT N` требует видимого подтверждения выбранного бойца и стороны карты перед последним нажатием.
4. `hsr lead o2 2` выбирает правую броню, перетаскивает персонажа из второго слота вне поля в центр и подтверждает. `f1..f4` и `o1..o6` нумеруются слева направо. Команда возвращает поле. После подготовки снова вызови `hsr fight`.

На узле 2-1 обучение может подсветить значок Брони слева вверху поля. `hsr armor` открывает «Подробности о Броне протагониста и Случайности» и оставляет панель открытой. Команда показывает сезонную валюту вверху, носителя и эффект каждой открытой Брони, цену повторного выбора и поручение Бессмертного Волка. На проверенном кадре вторая ячейка открывалась на 2-7. Для портрета, которого CLI ещё не узнаёт, выводится `?`. Сверь его с полем.

Если носитель сменился в составе или другой персонаж чаще применяет нужную атаку, сравни ожидаемую пользу с ценой. Например, `hsr armor-reselect 1 1` разрешает открыть выбор носителя первой Брони по цене одной единицы сезонной валюты. Команда повторно сверяет ячейку, цену и баланс перед нажатием, затем передаёт выбор агенту. Прочитай открывшийся экран и выбери подходящего бойца. После назначения снова открой `hsr armor` и сверь портрет и остаток. Для выхода с панели используй `hsr back`. Сохранённый кадр можно прочитать через `hsr armor --png FILE`.

## Setup

1. The CLI needs ADB access and macOS Vision. If the environment restricts either one, use its normal approval mechanism.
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
and `fight` presses them before the battle. The 4.7 detector checks the right edge even when extra item columns are occupied. A full bench blocks unit orbs. The banner «Зона подготовки заполнена» makes `hsr orbs`, `hsr prep` and `hsr fight` fail with a nonzero exit code. A remaining detected orb also makes them fail even when the banner has faded:
`hsr sell` spares, open chests (`hsr chests`), then `hsr orbs` again.

**Equip every item.** Items left in the column do nothing; the readout prints `ITEMS N unequipped` while any are
there. Craft pairs (`hsr craft A B`, recipes in rules.md §0) and `hsr equip NAME SLOT` before each fight.

Prepare a node: `hsr prep MAX NAME...` (orbs, chests, roll, readout) → `hsr sell` spares → `hsr place b5:o2` →
`hsr craft "Перочинный нож" "Роликовые коньки"` → `hsr equip "Огненная буря" f1` → `hsr level N` → `hsr fight`.

Slots: `b1`-`b9` bench, `f1`-`f4` «На поле», `o1`-`o6` «Вне поля» (`o7` with Peppy), items `e1`-`e6` right column,
`e7`-`e12` middle, `e13`-`e18` left. Consumables (furnace, projector) sit above the items: drag them with
`hsr place 1262,160:e2` (furnace onto an item) or `hsr place 1262,160:b3` (projector onto a unit). Deployed units (field + off-field) are capped by level; the field holds at most 4;
the same character cannot be deployed twice. `hsr place` reports `moved` after matching both slots on a fresh board. If a move is unconfirmed, the batch stops; inspect the two slots with `hsr units --fast` before retrying. After a sale, `sold` confirms the original unit left the slot. If ore immediately refills it, the replacement portrait and increased gold must both be visible. After synthesis, `crafted in eN` gives the new item slot after the column reorders. Use that slot with `hsr equip eN SLOT`. If synthesis is unconfirmed, inspect `hsr items` first.

Items: tap an item for its tooltip: it lists every recipe that uses it («Список доступного для синтеза»). Verified
recipes are in rules.md §0. In a unit panel «Рекомендуемая экипировка» → «Синтез» builds a recommended item from
the column straight onto that unit. Supply characters arrive with their items equipped.

`hsr roll MAX NAME...` buys matching cards and verifies each purchase. Paid rerolls in `roll` and `prep`, and XP purchases
in `level` and `xp`, keep 50 gold by default for maximum interest. Manual `hsr refresh [TIMES]` can spend down to zero
when `HSR_FLOOR` is unset. An explicit `HSR_FLOOR` sets the reserve for all these commands. For example,
`HSR_FLOOR=10 hsr refresh 3` keeps at least 10 gold after every paid reroll, and `HSR_FLOOR=0 hsr refresh 3` allows
spending to zero. Free rerolls work at any balance. Quote card names with spaces or colons.

Offline (no device): `HSR_PROFILE=3200x2136 hsr look --png FILE` and `hsr text --png FILE` work on saved screenshots.

## Jade plan

**For a run whose explicit goal is jade and rank:** Skip trials and tasks that pay no jade (wish trials, «Переплетение связей»,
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
