"""Read «Подробности о Броне протагониста и Случайности» and explicitly reopen a carrier choice."""
import re
import sys
from dataclasses import dataclass

import numpy as np
from PIL import Image

import device as d
import ocr
import parse
import readiness
from screen import game_text, armor_entry_visible, grab_view, state, view_from


@dataclass
class ArmorSlot:
    title: str = ""
    carrier: str | None = None
    effect: str = ""
    unlock: str = ""
    price: int | None = None
    button: tuple[int, int] | None = None


@dataclass
class Details:
    node: str
    balance: int | None
    slots: list[ArmorSlot]
    task: str

    def lines(self) -> list[str]:
        lines = [f"Узел {self.node or '?'} · сезонная валюта {self.balance if self.balance is not None else '?'}"]
        for i, slot in enumerate(self.slots, 1):
            if slot.unlock:
                lines.append(f"{i}. Броня откроется на узле {slot.unlock}")
                continue
            cost = slot.price if slot.price is not None else "?"
            lines.append(f"{i}. {slot.title or '?'} · носитель {slot.carrier or '?'} · смена {cost}")
            if slot.effect:
                lines.append(slot.effect)
        if self.task:
            lines.append(self.task)
        return lines


def carrier(view: Image.Image, cx: int) -> str | None:
    icon = readiness.signature(view, cx, 280, 23, 23, 20)
    return readiness.recognize(icon, d.profile_dir(), {"armor-hysilens": "Гисиленса"}, threshold=12) or None


def read_slot(view: Image.Image, rows: list, cx: int) -> ArmorSlot:
    def in_card(y0, y1):
        return [row for row in rows if parse.in_box(row[:5], cx - 148, y0, cx + 148, y1)]
    def text(selected):
        return " ".join(r[4] for r in selected)
    unlock = re.search(r"узел\s*(\d+[-–]\d+)\s*откроет", text(in_card(445, 545)).casefold())
    if unlock:
        return ArmorSlot(unlock=unlock[1].replace("–", "-"))
    title = text(in_card(362, 405))
    slot = ArmorSlot(title=title, carrier=carrier(view, cx) if title else None,
                    effect=text([r for r in in_card(414, 566) if r[5] >= 0.5]))
    buttons = in_card(599, 645)
    action = [r for r in buttons if re.search("выбрать|протагониста", r[4], re.IGNORECASE)]
    if "выбратьпротагониста" not in ocr.normalize(text(action)):
        return slot
    white = np.asarray(view.crop((cx - 97, 607, cx + 98, 637)).convert("RGB")).min(axis=2)
    if (white > 160).mean() < 0.5:
        return slot
    # This number sits beside × on the purchase button. Verify it with a separately enlarged digit crop.
    price = re.search(r"[×xх✕]\s*(\d+)", text(buttons), re.IGNORECASE)
    digit = ocr.labelled_digits(view, (cx - 52, 600, 31, 40), "armor_price", dark=True,
                                min_confidence=ocr.MIN_PRICE_CONFIDENCE)
    if price and digit and int(price[1]) == int(digit):
        slot.price = int(digit)
    x, y = parse.center(action[0][:5])
    slot.button = (round(x), round(y))
    return slot


def wolf_task(view: Image.Image, rows: list) -> str:
    body = [r for r in rows if parse.in_box(r[:5], 380, 785, 1135, 840)]
    text = " ".join(r[4] for r in body).replace("Поручение:", "Поручение: ").replace(":  ", ": ")
    marker = re.search(r"Текущ\w*", text, re.IGNORECASE)
    if not marker:
        return text
    ratio = re.compile(r"\b\d+\s*/\s*\d+\b")
    row = next((r for r in reversed(body) if ratio.search(r[4])), None)
    values = []
    if row:
        x, y, w, h = row[:4]
        # The bottom half of the last line can be clipped by the assignment panel. Compare a tight
        # crop with a wider one; on the 2-1 fixture full-screen OCR misreads 1/1 as 1/9.
        for left, top, right, bottom in ((11, 7, 10, 5), (110, 8, 93, 7)):
            crop = view.crop((max(380, x - left), y - top, min(1135, x + w + right), y + h + bottom))
            crop = crop.resize((crop.width * 4, crop.height * 4), Image.Resampling.LANCZOS)
            with ocr.ocr_image(crop, "wolf_progress") as path:
                found = {match[0].replace(" ", "") for *_, s, confidence in ocr.scored_boxes(path)
                         if confidence >= ocr.MIN_PRICE_CONFIDENCE for match in ratio.finditer(s)}
            if len(found) == 1:
                values.append(found.pop())
    progress = values[0] if len(values) == 2 and values[0] == values[1] else "?"
    return text[:marker.start()].rstrip(". ") + f" · прогресс {progress}"


def inspect(view: Image.Image, *, include_task: bool = True) -> Details:
    rows = sorted(game_text(view, "armor_details", (245, 25, 1150, 852), scored=True),
                  key=lambda row: (row[1], row[0]))
    node = next((r[4] for r in rows if parse.in_box(r[:5], 314, 25, 399, 84) and re.fullmatch(r"\d+-\d+", r[4])), "")
    digits = ocr.labelled_digits(view, (1083, 52, 38, 36), "armor_balance", min_confidence=ocr.MIN_PRICE_CONFIDENCE)
    task = wolf_task(view, rows) if include_task else ""
    return Details(node, int(digits) if digits else None, [read_slot(view, rows, cx) for cx in (540, 860)], task)


def tutorial_prompt(view: Image.Image) -> bool:
    rows = game_text(view, "armor_tutorial", (100, 170, 1300, 870))
    text = " ".join(row[4] for row in rows).casefold()
    return "брон" in text and "протагонист" in text and any(s in text for s in ("нажм", "коснит", "откр", "повторн"))


def open_details() -> Image.Image:
    view = grab_view(fresh=True)
    current = state(view)
    if current == "armor_details":
        return view
    if current not in ("board", "armor_tutorial"):
        sys.exit(f"Ожидалось поле или окно Брони, текущий экран {current}.")
    if current == "board" and not armor_entry_visible(d.match_templates(view)):
        sys.exit("На поле не виден значок Брони. Откройте «Подробности о Броне» и повторите hsr armor.")
    d.tap("125,145", 1)
    details = d.wait_until(lambda v: state(v) == "armor_details", timeout=6, interval=0.4)
    if details is None:
        sys.exit("Окно Брони не подтвердилось. Проверьте hsr look.")
    return details


def cmd_armor(*args: str) -> None:
    if args:
        if len(args) != 2 or args[0] != "--png":
            sys.exit("usage: hsr armor [--png FILE]")
        with d.saved_profile(args[1]):
            _, view = view_from(args)
            if state(view) != "armor_details":
                sys.exit("На сохранённом кадре нет открытого окна Брони.")
            info = inspect(view)
    else:
        info = inspect(open_details())
    print("\n".join(info.lines()))


def cmd_armor_reselect(slot: str, expected_price: str | None = None) -> None:
    index = d.to_int(slot, "slot", 1, 2)
    expected = d.to_int(expected_price, "price", 0, 999) if expected_price is not None else None
    details = inspect(open_details(), include_task=False)
    item = details.slots[index - 1]
    if item.unlock or not item.title or item.button is None:
        sys.exit(f"Ячейка {index} пока закрыта или кнопка выбора не прочитана.")
    if details.balance is None or item.price is None:
        sys.exit("Цена смены или остаток валюты не подтверждены. Проверьте hsr armor.")
    if expected is not None and expected != item.price:
        sys.exit(f"Текущая цена {item.price}, ожидалась {expected}.")
    if item.price > details.balance:
        sys.exit(f"Смена стоит {item.price}, в наличии {details.balance}.")
    fresh = grab_view(fresh=True)
    if state(fresh) != "armor_details":
        sys.exit("Перед нажатием окно Брони закрылось.")
    checked = inspect(fresh, include_task=False)
    latest = checked.slots[index - 1]
    if (latest.button is None or latest.price != item.price or checked.balance != details.balance
            or latest.title != item.title or latest.carrier != item.carrier):
        sys.exit("Перед нажатием изменились броня, цена или остаток. Повторно прочитайте hsr armor.")
    x, y = latest.button
    print(f"Ячейка {index}: показанная цена {item.price}, до выбора в наличии {details.balance}.")
    d.tap(f"{x},{y}", 1)
    after = d.wait_until(lambda v: state(v) not in ("armor_details", "unknown"), timeout=6, interval=0.4)
    if after is None:
        view = grab_view(fresh=True)
        if state(view) == "armor_details":
            sys.exit("Переход не подтвердился. Перед повтором сверьте экран и остаток через hsr armor.")
        after = view
    if state(after) != "protagonist":
        print("Экран выбора протагониста пока не подтверждён. Сверьте открывшееся окно перед следующим действием.")
    import flow
    flow.look(after)


COMMANDS = {"armor": cmd_armor, "armor-reselect": cmd_armor_reselect}
