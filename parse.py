"""Pure parsers: OCR text boxes in view coordinates -> game data. No device access, no OCR calls."""
import re
from dataclasses import dataclass, field

Row = tuple[int, int, int, int, str]  # x, y, w, h, text

# Card dialogs: x centre of each card, and the band that holds card text.
CARD_COLUMNS = {
    "choice": (292, 700, 1106),
    "expert": (250, 495, 740, 985, 1230),
    "encounter": (433, 967),
    "chest": (430, 695, 958, 1222),
    "contract": (390, 635, 880, 1125),
}
CARD_TEXT_Y0, CARD_TEXT_Y1 = 140, 760
CARD_HALF_WIDTH = 190
# The expert dialog leaves the left bond panel (x < 150) visible; other dialogs cover the whole screen.
CARD_MIN_X = {"expert": 150}
CARD_MAX_Y = {"expert": 360, "contract": 370}
MAX_UNITS = 13  # level 10 plus Wealth Gems
XP_TO_NEXT = {4: 3, 6: 4, 16: 5, 20: 5, 36: 6, 40: 6, 48: 7, 52: 7, 60: 8, 72: 9}  # XP to the next level -> level (A3-A4; 20, 40 at A4-7)
NODE_TYPES = ("Битва", "Встреча", "Босс", "Награды", "Снабжение", "Стратегия")
SELECT_TEXT_Y0, SELECT_TEXT_Y1, SELECT_HALF_WIDTH = 300, 400, 105
LOOT_Y0, LOOT_Y1 = 380, 700  # one or two rows of rewards between the title and «Нажмите, чтобы закрыть»
BOND_X0, BOND_X1, BOND_Y0, BOND_Y1 = 84, 115, 115, 650
BOND_NAME_GAP = 30  # two-line names are ~20 px apart; the next bond's name is ~75 px below
UNIQUE_BONDS = ("Навигатор", "Спаситель", "Любовь", "Первый игрок", "Верховная хранительница")  # no threshold line
SUPPLY_CENTER_X, SUPPLY_STEP_X = 700, 270
SUPPLY_ITEM_Y0, SUPPLY_ITEM_Y1 = 520, 660  # one item at ~570, two items (strategy) at ~540 and ~615
SUPPLY_NAME_Y0, SUPPLY_NAME_Y1 = 425, 500  # ~470, or ~437 above two items
CHEST_FIRST_X, CHEST_STEP_X, CHEST_CARDS = 430, 265, 4
CHEST_NAME_Y0, CHEST_NAME_Y1, CHEST_NAME_MIN_X = 225, 285, 300
ITEM_TIP_MIN_X, ITEM_TIP_Y0, ITEM_TIP_Y1 = 760, 115, 190  # tooltip moves left as the item column widens
MISSION_LIST_TOP = 100
MISSION_TEXT_X0, MISSION_TEXT_X1 = 420, 900
MISSION_STATUS_MIN_X = 1150
MISSION_STATUSES = ("В процессе", "Получить", "Получено")
QUEST_COLUMN_SLACK = 12
QUEST_TEXT_SPAN = 60
MISSION_LINE_GAP = 45  # lines of one mission are 24-34 px apart, the next mission starts ~90 px lower
MISSION_STATUS_REACH = 60
RESULT_GOLD_MIN_X, RESULT_GOLD_MAX_Y = 1150, 80
PANEL_MIN_X = 900  # unit panel on the right half of the board


def center(row: Row) -> tuple[float, float]:
    x, y, w, h, _ = row
    return x + w / 2, y + h / 2


def in_box(row: Row, x0: float, y0: float, x1: float, y1: float) -> bool:
    cx, cy = center(row)
    return x0 <= cx <= x1 and y0 <= cy <= y1


def find(rows: list[Row], needle: str) -> list[Row]:
    """Rows whose text contains NEEDLE (case-insensitive), top to bottom, then left to right."""
    hits = [r for r in rows if needle.lower() in r[4].lower()]
    return sorted(hits, key=lambda r: (r[1], r[0]))


def strip_icon(text: str) -> str:
    """Bond and item rows start with an icon that OCR reads as "•", "&", ")*" or a stray letter plus space."""
    text = re.sub(r"^[^\wА-Яа-яЁё]+", "", text).strip()
    return re.sub(r"^[A-Za-zЯя]\s+(?=[А-ЯЁ])", "", text)


@dataclass(frozen=True)
class BoardStatus:
    placed: int | None = None
    limit: int | None = None
    level: int | None = None
    xp: str | None = None
    gold: int | None = None
    node: str | None = None
    node_type: str | None = None
    hp: int | None = None
    interest: int | None = None
    difficulty: int | None = None

    def __str__(self) -> str:
        def show(value: object) -> str:
            return "?" if value is None else str(value)
        head = f"node {show(self.node)} {self.node_type or ''}".rstrip()
        return (f"{head} | HP {show(self.hp)} | gold {show(self.gold)} (+{show(self.interest)} interest) | "
                f"level {show(self.level)} (xp {show(self.xp)}) | units {show(self.placed)}/{show(self.limit)} | "
                f"enemy difficulty {show(self.difficulty)}")


def parse_counter(text: str) -> tuple[int, int] | None:
    """The "placed/limit" counter. OCR adds the person icon as a leading digit ("85/5")
    and sometimes reads the slash as "1" ("8717" = icon + 7/7)."""
    text = re.sub(r"[|lI\\]", "/", text.strip())
    plain = re.search(r"(\d+)\s*/\s*(\d+)", text)  # "8 6/7" and "6/7 8" carry the counter too
    if plain:
        placed, limit = (int(v) for v in plain.groups())
        if placed > limit and placed >= 10:
            placed = int(str(placed)[1:])
        return (placed, limit) if placed <= limit <= MAX_UNITS else None
    digits = re.sub(r"\D", "", text)
    for body in (digits[1:], digits):  # with and without the icon digit
        for cut in range(1, len(body) - 1):
            if body[cut] != "1":
                continue
            placed, limit = body[:cut], body[cut + 1:]
            if placed and limit and int(placed) <= int(limit) <= MAX_UNITS:
                return int(placed), int(limit)
    return None


def board_status(rows: list[Row]) -> BoardStatus:
    """Deployed/limit counter above the field, level box bottom-left, gold on the shop button."""
    placed = limit = None
    for row in rows:
        if in_box(row, 600, 190, 800, 280):
            counter = parse_counter(row[4])
            if counter:
                placed, limit = counter
    level_text = " ".join(r[4] for r in sorted(rows, key=lambda r: (r[1], r[0])) if in_box(r, 0, 740, 170, 850))
    level_match = re.search(r"[Уу]р\.?\s*(\d+)(?!\d|\s*/)", level_text)  # never the XP numerator ("Ур. 2/36")
    xp_match = re.search(r"(\d+/\d+)", level_text)
    gold = first_int(r[4] for r in rows if in_box(r, 1280, 760, 1380, 820))
    interest = first_int(r[4] for r in rows if in_box(r, 1270, 715, 1340, 760))  # "G 4" above the gold
    health = {int(m[1]) for r in rows if in_box(r, 980, 35, 1070, 80)
              if (m := re.fullmatch(r'\D*(\d+)\s*', r[4]))}
    hp = health.pop() if len(health) == 1 else None
    difficulty = first_int(r[4] for r in rows if in_box(r, 90, 40, 180, 90))  # number on the rank badge
    node = next((m.group(1) for r in rows if in_box(r, 300, 35, 460, 85) for m in [re.search(r"(\d-\d)", r[4])] if m),
                None)
    node_type = next((r[4] for r in rows if in_box(r, 440, 62, 980, 90) and r[4] in NODE_TYPES), None)
    xp = xp_match.group(1) if xp_match else None
    level = int(level_match.group(1)) if level_match else None
    if level is None and xp:
        level = XP_TO_NEXT.get(int(xp.split("/")[1]))  # the big level digit is often missed by OCR
    return BoardStatus(placed, limit, level, xp, gold, node, node_type, hp, interest, difficulty)


def first_int(texts) -> int | None:
    for text in texts:
        digits = re.sub(r"\D", "", text)
        if digits:
            return int(digits)
    return None


@dataclass(frozen=True)
class BondRow:
    name: str
    thresholds: str  # as shown: "2/4/6/9" for an active bond, "1/3" (count/next) for an inactive one
    box: tuple[int, int, int, int]  # threshold text box, for colour checks


def bond_rows(rows: list[Row]) -> list[BondRow]:
    """Bonds in the left panel: a name (one or two lines) followed by its threshold line."""
    panel = sorted((r for r in rows if BOND_X0 <= r[0] <= BOND_X1 and BOND_Y0 < r[1] < BOND_Y1),
                   key=lambda r: r[1])
    bonds: list[BondRow] = []
    name_parts: list[str] = []
    last_name_y = None
    for x, y, w, h, text in panel:
        numbers = re.sub(r"[^\d/]", "", text)
        if re.fullmatch(r"\d+(/\d+)+/?", numbers or "-") and not any(c.isalpha() for c in text):
            # OCR sometimes misses the name line: keep the thresholds under an unknown name
            name = " ".join(name_parts)
            if name in UNIQUE_BONDS:  # unique bonds have no thresholds: these belong to the next, unread name
                bonds.append(BondRow(name, "", (0, 0, 0, 0)))
                name = ""
            bonds.append(BondRow(name or "?", clean_thresholds(numbers), (x, y, w, h)))
            name_parts = []
        elif any(c.isalpha() for c in text):
            if name_parts and last_name_y is not None and y - last_name_y > BOND_NAME_GAP:
                bonds.append(BondRow(" ".join(name_parts), "", (0, 0, 0, 0)))  # unique bond: no threshold line
                name_parts = []
            name_parts.append(text.lstrip("/|•").strip())
            last_name_y = y
    if name_parts:
        bonds.append(BondRow(" ".join(name_parts), "", (0, 0, 0, 0)))
    return bonds


def clean_thresholds(numbers: str) -> str:
    """Thresholds rise left to right; a first number above the second carries a stray icon digit ("12/4/6")."""
    parts = [p for p in numbers.split("/") if p]
    if len(parts) >= 2 and len(parts[0]) > 1 and int(parts[0]) > int(parts[1]):
        parts[0] = parts[0][1:]
    return "/".join(parts)


def supply_centers(rows: list[Row]) -> list[float]:
    """Supply shows 4 or 5 centred cards: count clusters in the character-name and item-name rows, take the larger."""
    def clusters(y0: float, y1: float) -> int:
        xs = sorted(x for x, y, w, h, _ in rows if y0 < y < y1)
        return sum(1 for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > SUPPLY_STEP_X / 2)

    count = max(clusters(SUPPLY_NAME_Y0, SUPPLY_NAME_Y1), clusters(SUPPLY_ITEM_Y0, SUPPLY_ITEM_Y1)) or 4
    return [SUPPLY_CENTER_X + (i - (count + 1) / 2) * SUPPLY_STEP_X for i in range(1, count + 1)]


def supply_picked(rows: list[Row]) -> bool:
    """«Выбрано 1/1» once a package is selected (it reads «Выбрано 0/1» before)."""
    return any(re.search(r"Выбрано\s*1\s*/\s*1", r[4]) for r in rows)


def card_columns(rows: list[Row], centers: list[float] | tuple[float, ...], min_x: float = 0) -> list[list[str]]:
    """Texts of each card, top to bottom: every row goes to the nearest card centre within the card width."""
    columns: list[list[str]] = [[] for _ in centers]
    for row in sorted(rows, key=lambda r: r[1]):
        cx, _ = center(row)
        if not CARD_TEXT_Y0 < row[1] < CARD_TEXT_Y1 or row[0] < min_x:
            continue
        nearest = min(range(len(centers)), key=lambda i: abs(centers[i] - cx))
        if abs(centers[nearest] - cx) < CARD_HALF_WIDTH:
            columns[nearest].append(row[4])
    return columns


def dialog_cards(state: str, rows: list[Row]) -> list[list[str]] | None:
    """Card texts for choice / supply / encounter / expert / chest dialogs, None for other screens."""
    if state == "chest":
        return [[name] for name in chest_names(rows)]
    centers = supply_centers(rows) if state == "supply" else CARD_COLUMNS.get(state)
    if not centers:
        return None
    # The expert dialog only covers the top of the board: board labels below it are not card text.
    rows = [r for r in rows if r[1] < CARD_MAX_Y.get(state, CARD_TEXT_Y1)]
    return card_columns(rows, centers, CARD_MIN_X.get(state, 0))


def chest_names(rows: list[Row]) -> list[str]:
    """Item names of the 4 chest cards; two-line names are joined."""
    candidates = []
    for first_x, y0, y1, min_x in (
        (CHEST_FIRST_X, CHEST_NAME_Y0, CHEST_NAME_Y1, CHEST_NAME_MIN_X),
        (365, 277, 328, 245),  # «Ящик с простым вооружением» (4.7)
    ):
        names = [""] * CHEST_CARDS
        for row in sorted(rows, key=lambda r: r[1]):
            x, y, _, _, text = row
            if y0 < y < y1 and x > min_x and "Подробнее" not in text:
                column = round((center(row)[0] - first_x) / CHEST_STEP_X)
                if 0 <= column < CHEST_CARDS:
                    names[column] = f"{names[column]} {text}".strip()
        candidates.append(names)
    return max(candidates, key=lambda names: sum(bool(name) for name in names))


def item_title(rows: list[Row]) -> list[str]:
    """Item tooltip title lines: name, then «Простая/Продвинутая экипировка»."""
    return [t for x, y, w, h, t in rows
            if x > ITEM_TIP_MIN_X and ITEM_TIP_Y0 < y < ITEM_TIP_Y1 and any(c.isalpha() for c in t)]


def mission_rows(rows: list[Row]) -> list[tuple[str, str]]:
    return [(status, text) for status, text, _, _ in mission_cards(rows)]


def mission_cards(rows: list[Row]) -> list[tuple[str, str, int, int]]:
    """(status, text, top, bottom) per mission card. Cards are split by vertical gaps between text lines (a missed
    status label must not merge two missions); each card takes the status label nearest to its centre, else "?"."""
    rows = [r for r in rows if r[1] > MISSION_LIST_TOP]
    statuses = [(center(r)[1], r[4]) for r in rows if r[0] > MISSION_STATUS_MIN_X and r[4] in MISSION_STATUSES]
    lines = sorted((r for r in rows if MISSION_TEXT_X0 < r[0] < MISSION_TEXT_X1), key=lambda r: r[1])
    groups: list[list[Row]] = []
    for line in lines:
        if groups and line[1] - groups[-1][-1][1] <= MISSION_LINE_GAP:
            groups[-1].append(line)
        else:
            groups.append([line])
    cards = []
    for group in groups:
        middle = (group[0][1] + group[-1][1] + group[-1][3]) / 2
        near = [s for y, s in statuses if abs(y - middle) <= MISSION_STATUS_REACH]
        status = min(((abs(y - middle), s) for y, s in statuses), default=(0, "?"))[1] if near else "?"
        cards.append((status, " ".join(r[4] for r in group), group[0][1], group[-1][1] + group[-1][3]))
    return cards


@dataclass(frozen=True)
class BondQuest:
    bond: str
    level: int
    purple_gold: bool  # «на ранге Фиолетовое золото и выше» (A5+)
    x: int
    y: int


def bond_quests(rows: list[Row]) -> list[BondQuest]:
    """«Соединение связи» cards: "Активируйте связь <bond>-<N>" split over 2-4 lines in one column."""
    starts = [r for r in rows if r[4].startswith("Активир")]
    quests = []
    for x, y, w, h, text in starts:
        lines = [text] + [r[4] for r in sorted(rows, key=lambda r: r[1])
                          if abs(r[0] - x) <= QUEST_COLUMN_SLACK and y < r[1] <= y + QUEST_TEXT_SPAN
                          and not r[4].startswith("Активир") and not r[4].isdigit()]
        full = " ".join(lines)
        match = re.search(r"связь\s+(.+?)-\s*(\d+)", full)
        if match:
            quests.append(BondQuest(match.group(1).strip(), int(match.group(2)), "ранге" in full, x, y))
    return quests


def result_node_hp(rows: list[Row]) -> tuple[str | None, int | None]:
    nodes = {m[1] for r in rows for m in re.finditer(r'\b([1-9]-[1-9])\b', r[4])}
    hp = set()
    for x, y, w, h, text in rows:
        label = re.search(r'[НH][РP]\s+команды\b', text, re.IGNORECASE)
        if not label:
            continue
        tail = text[label.end():].strip(' :').replace('−', '-').replace('–', '-')
        candidates = [tail] if tail else [r[4].strip().replace('−', '-').replace('–', '-') for r in rows
                                          if x + w - 8 <= r[0] <= x + w + 90 and abs(r[1] - y) <= h * 0.6]
        hp.update(int(s) for s in candidates if re.fullmatch(r'[+-]?\d+', s))
    return nodes.pop() if len(nodes) == 1 else None, hp.pop() if len(hp) == 1 else None


def result_summary(rows: list[Row]) -> str:
    """One line from the node result: won/lost, node, win streak, team HP, gold after the fight.

    A win says «Испытание завершено», a loss «Испытание окончено».
    """
    text = " ".join(r[4] for r in rows)
    outcome = "LOST" if "окончено" in text else "WON" if "завершено" in text else "?"
    node, hp = result_node_hp(rows)
    streak = re.search(r"[×x]\s?(\d+)", text)
    gold = [t for x, y, w, h, t in rows if x > RESULT_GOLD_MIN_X and y < RESULT_GOLD_MAX_Y and t.isdigit()]
    return (f"{outcome} node {node or '?'} streak x{streak.group(1) if streak else '?'} "
            f"HP {hp if hp is not None else '?'} gold {gold[0] if gold else '?'}")


def result_damage(rows: list[Row]) -> list[str | None]:
    """Read three amounts from the result card, preserving unknown and zero separately."""
    values = []
    for top in (550, 620, 690):
        candidates = [t for x, y, w, h, t in rows if 910 <= x <= 960 and top - 8 <= y <= top + 16]
        amount = next((t for t in candidates if re.fullmatch(r"\d[\d\s.,]*(?:тыс\.?|млн|млрд)?", t)), None)
        values.append(amount)
    return values


def select_cards(rows: list[Row]) -> list[list[str]]:
    """Bond pick dialogs (companion, festivities): texts of each card, centred on its «Подробнее» button.

    The card under the «Выбрано» label is the current pick and gets a "[picked]" entry.
    """
    centers = sorted(center(r)[0] for r in find(rows, "Подробнее"))
    columns: list[list[str]] = [[] for _ in centers]
    if not centers:
        return columns

    def nearest(x: float) -> int:
        return min(range(len(centers)), key=lambda i: abs(centers[i] - x))

    for row in sorted(rows, key=lambda r: r[1]):
        cx = center(row)[0]
        if SELECT_TEXT_Y0 < row[1] < SELECT_TEXT_Y1 and abs(centers[nearest(cx)] - cx) < SELECT_HALF_WIDTH:
            columns[nearest(cx)].append(strip_icon(row[4]))
    for row in find(rows, "Выбрано"):
        if row[1] < SELECT_TEXT_Y0:
            columns[nearest(center(row)[0])].append("[picked]")
    return columns


def loot_text(rows: list[Row]) -> str:
    """«Полученные предметы»: counts and item names as read (single-digit counts are often missed)."""
    return " ".join(r[4] for r in sorted(rows, key=lambda r: (r[1], r[0])) if LOOT_Y0 < r[1] < LOOT_Y1)


def rank_line(rows: list[Row]) -> str:
    """Grade and rank change from the «Оценка партии / Текущий ранг» screen."""
    keep = ("S", "A", "B", "C", "Повышение", "•", "НР", "HP")
    return " ".join(r[4] for r in sorted(rows, key=lambda r: (r[1], r[0])) if r[4].startswith(keep))


@dataclass(frozen=True)
class UnitInfo:
    name: str = "?"
    cost: int | None = None
    position: str = "?"
    roles: list[str] = field(default_factory=list)
    bonds: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        cost = f"{self.cost}" if self.cost is not None else "?"
        return f"{self.name} (cost {cost}, {self.position}) | {', '.join(self.bonds) or '-'} | {', '.join(self.roles)}"


def unit_panel(rows: list[Row]) -> UnitInfo:
    """Name, cost, position, roles and bonds from the unit panel that opens on the right of the board."""
    panel = [r for r in rows if r[0] > PANEL_MIN_X]
    name = " ".join(r[4] for r in sorted(panel, key=lambda r: (r[1], r[0]))
                    if 1000 <= r[0] <= 1270 and 140 <= r[1] <= 200)
    cost_rows = [r[4] for r in panel if r[0] > 1300 and 140 <= r[1] <= 200 and r[4].isdigit()]
    position = next((r[4] for r in panel if 1030 <= r[0] <= 1060 and 200 <= r[1] <= 230), "?")
    roles = [r[4] for r in panel if r[0] > 1160 and 200 <= r[1] <= 230]
    bonds = [strip_icon(r[4]) for r in sorted(panel, key=lambda r: (r[1], r[0])) if 240 <= r[1] <= 305]
    return UnitInfo(name or "?", int(cost_rows[0]) if cost_rows else None, position, roles, [b for b in bonds if b])
