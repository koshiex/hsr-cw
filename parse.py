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
}
CARD_TEXT_Y0, CARD_TEXT_Y1 = 140, 760
CARD_HALF_WIDTH = 190
# The expert dialog leaves the left bond panel (x < 150) visible; other dialogs cover the whole screen.
CARD_MIN_X = {"expert": 150}
MAX_UNITS = 13  # level 10 plus Wealth Gems
SUPPLY_CENTER_X, SUPPLY_STEP_X = 700, 270
SUPPLY_ITEM_Y0, SUPPLY_ITEM_Y1 = 560, 615
CHEST_FIRST_X, CHEST_STEP_X, CHEST_CARDS = 430, 265, 4
CHEST_NAME_Y0, CHEST_NAME_Y1, CHEST_NAME_MIN_X = 225, 285, 300
ITEM_TIP_MIN_X, ITEM_TIP_Y0, ITEM_TIP_Y1 = 880, 115, 190  # tooltip moves left when items fill two columns
MISSION_LIST_TOP = 100
MISSION_TEXT_X0, MISSION_TEXT_X1 = 420, 900
MISSION_STATUS_MIN_X = 1150
MISSION_STATUSES = ("В процессе", "Получить", "Получено")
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

    def __str__(self) -> str:
        def show(value: object) -> str:
            return "?" if value is None else str(value)
        return (f"units {show(self.placed)}/{show(self.limit)} | level {show(self.level)} "
                f"(xp {show(self.xp)}) | gold {show(self.gold)}")


def parse_counter(text: str) -> tuple[int, int] | None:
    """The "placed/limit" counter. OCR adds the person icon as a leading digit ("85/5")
    and sometimes reads the slash as "1" ("8717" = icon + 7/7)."""
    text = re.sub(r"[|lI\\]", "/", text.strip())
    plain = re.fullmatch(r"\D*(\d+)\s*/\s*(\d+)\D*", text)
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
    level_match = re.search(r"[Уу]р\.?\s*(\d+)", level_text)
    xp_match = re.search(r"(\d+/\d+)", level_text)
    gold_digits = [re.sub(r"\D", "", r[4]) for r in rows if in_box(r, 1280, 760, 1380, 820)]
    gold = next((int(g) for g in gold_digits if g), None)
    return BoardStatus(placed, limit, int(level_match.group(1)) if level_match else None,
                       xp_match.group(1) if xp_match else None, gold)


def supply_centers(rows: list[Row]) -> list[float]:
    """Supply shows 4 or 5 centred cards; count them by the item-name row under the portraits."""
    xs = sorted(x for x, y, w, h, _ in rows if SUPPLY_ITEM_Y0 < y < SUPPLY_ITEM_Y1)
    count = sum(1 for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > SUPPLY_STEP_X / 2) or 4
    return [SUPPLY_CENTER_X + (i - (count + 1) / 2) * SUPPLY_STEP_X for i in range(1, count + 1)]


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
    centers = supply_centers(rows) if state == "supply" else CARD_COLUMNS.get(state)
    return card_columns(rows, centers, CARD_MIN_X.get(state, 0)) if centers else None


def chest_names(rows: list[Row]) -> list[str]:
    """Item names of the 4 chest cards; two-line names are joined."""
    names = [""] * CHEST_CARDS
    for row in sorted(rows, key=lambda r: r[1]):
        x, y, w, h, text = row
        if CHEST_NAME_Y0 < y < CHEST_NAME_Y1 and x > CHEST_NAME_MIN_X and "Подробнее" not in text:
            column = round((center(row)[0] - CHEST_FIRST_X) / CHEST_STEP_X)
            if 0 <= column < CHEST_CARDS:
                names[column] = f"{names[column]} {text}".strip()
    return names


def item_title(rows: list[Row]) -> list[str]:
    """Item tooltip title lines: name, then «Простая/Продвинутая экипировка»."""
    return [t for x, y, w, h, t in rows
            if x > ITEM_TIP_MIN_X and ITEM_TIP_Y0 < y < ITEM_TIP_Y1 and any(c.isalpha() for c in t)]


def mission_rows(rows: list[Row]) -> list[tuple[str, str]]:
    """(status, text) per mission card: text lines go to the status label nearest by height."""
    rows = [r for r in rows if r[1] > MISSION_LIST_TOP]
    statuses = [(center(r)[1], r[4]) for r in rows if r[0] > MISSION_STATUS_MIN_X and r[4] in MISSION_STATUSES]
    cards: dict[float, list[str]] = {y: [] for y, _ in statuses}
    for row in sorted(rows, key=lambda r: r[1]):
        if statuses and MISSION_TEXT_X0 < row[0] < MISSION_TEXT_X1:
            nearest = min(statuses, key=lambda st: abs(st[0] - center(row)[1]))[0]
            cards[nearest].append(row[4])
    return [(status, " ".join(cards[y])) for y, status in statuses]


def result_summary(rows: list[Row]) -> str:
    """One line from «Испытание завершено»: node, win streak, team HP, gold after the fight."""
    text = " ".join(r[4] for r in rows)
    node = re.search(r"\b(\d-\d)\b", text)
    streak = re.search(r"[×x]\s?(\d+)", text)
    hp = re.search(r"[НH]Р команды\s*(\d+)", text)
    gold = [t for x, y, w, h, t in rows if x > RESULT_GOLD_MIN_X and y < RESULT_GOLD_MAX_Y and t.isdigit()]
    return (f"node {node.group(1) if node else '?'} streak x{streak.group(1) if streak else '?'} "
            f"HP {hp.group(1) if hp else '?'} gold {gold[0] if gold else '?'}")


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
