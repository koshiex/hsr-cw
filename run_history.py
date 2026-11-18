"""A compact local gameplay record, scoped by device and confirmed new-run boundaries."""
import fcntl
import json
import re
from typing import NamedTuple

import board
from screen import game_text
import parse


def path():
    return board.affix_path().with_suffix(".history.jsonl")


def observations(file):
    file.seek(0)
    entries = []
    for line in file:
        try:
            value = json.loads(line)
        except ValueError:
            value = None
        entries.append(value if isinstance(value, list) and len(value) == 2 else ['unknown', None])
    return entries


def append(file, entries, event, value):
    last = next((entry for entry in reversed(entries) if entry[0] != 'request'), None)
    if event in ('request', 'start') or last != [event, value]:
        file.write(json.dumps([event, value], ensure_ascii=False, separators=(',', ':')) + '\n')


def record(event, value):
    # Only callers' structured game data is accepted. No full-screen OCR or images.
    with path().open("a+", encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        append(file, observations(file), event, value)


def record_preflight(status, *, retry=False):
    # An automatic retry at the same board can land on a brief animation that hides HP.
    with path().open('a+', encoding='utf-8') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        entries = observations(file)
        if retry and status.hp is None and preflight_hp(entries, status.node) is not None:
            return
        append(file, entries, 'preflight', [status.node, status.hp])


def preflight_hp(entries, node):
    if not node:
        return None
    for event, value in reversed(entries):
        if event in ('start', 'final', 'unknown'):
            break
        if event == 'result' and isinstance(value, str):
            previous = re.search(r'\bnode (\d+-\d+)\b', value)
            if previous and previous[1] != node:
                break
        if event == 'preflight':
            if isinstance(value, list) and len(value) == 2 and value[0] == node and type(value[1]) is int:
                return value[1]
            break
    return None


def show():
    file = path()
    if file.exists():
        print(file.read_text(encoding="utf-8"), end="")


class ShopReview(NamedTuple):
    result: str = ''
    targets: tuple[str, ...] = ()
    pending: str = ''


def shop_review_state(entries):
    start = next((i + 1 for i in range(len(entries) - 1, -1, -1)
                  if entries[i][0] in ('start', 'final', 'unknown')), 0)
    result = result_node = prepared_node = accepted = ''
    targets = ()
    for index, (event, value) in enumerate(entries[start:], start):
        if event == 'preflight' and isinstance(value, list) and value:
            prepared_node = value[0] or ''
        elif event == 'result' and isinstance(value, str):
            observed = re.match(r'^(WON|LOST|\?) node (\d+-\d+|\?)(?:\s|$)', value)
            if not observed:
                continue
            node = observed[2] if observed[2] != '?' else prepared_node or result_node or f'unknown-{index}'
            if observed[1] == '?' and result_node == node and result.startswith(('LOST ', 'WON ')):
                continue  # a second, unreadable observation of the same result
            result, result_node = value, node
        elif event == 'shop-reviewed':
            accepted = value
        elif event == 'request' and isinstance(value, list) and len(value) > 2 and value[0] in ('roll', 'prep'):
            targets = tuple(name for name in value[2:] if isinstance(name, str))
    hp = re.search(r'\bHP (-?\d+)\b', result)
    key = ''
    if result.startswith('LOST ') and (not hp or int(hp[1]) > 0):
        key = f'{start}/{result_node}'
    return ShopReview(result, targets, key if key != accepted else '')


def current_shop_review():
    # Avoid resolving a device when no match history has been created yet.
    if not any(board.d.WORK.glob('*.history.jsonl')):
        return ShopReview()
    history = path()
    if not history.is_file():
        return ShopReview()
    with history.open(encoding='utf-8') as file:
        fcntl.flock(file, fcntl.LOCK_SH)
        return shop_review_state(observations(file))


def accept_shop_review(expected):
    with path().open('a+', encoding='utf-8') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        entries = observations(file)
        if shop_review_state(entries).pending != expected:
            raise SystemExit('Результат изменился. Повторите hsr shop-review.')
        append(file, entries, 'shop-reviewed', expected)


def result_lines(rows, entries):
    summary = parse.result_summary(rows)
    node, after = parse.result_node_hp(rows)
    values = parse.result_damage(rows)
    before = preflight_hp(entries, node)
    delta = after - before if before is not None and after is not None else None
    change = f'{delta:+d} ({before} → {after})' if delta is not None else 'unknown'
    lines = [summary + f' | ΔHP {change} | damage ' + ' / '.join(value or '?' for value in values)]
    if delta is not None and delta < 0 and after > 0 and (-delta >= 20 or -delta >= after):
        lines.append('Тяжёлая потеря HP. hsr last-damage — путь к вырезке урона, hsr ready — доступные усиления перед следующим боем.')
    if summary.startswith('LOST ') and (after is None or after > 0):
        lines.append('После поражения проверьте текущие карты и урон через hsr shop-review до обновления магазина или боя.')
    return lines


def record_result(view, rows=None):
    if rows is None:
        rows = game_text(view, 'ocr_result')
    # The game uses portraits and bond symbols, so preserve those instead of guessing names from damage.
    history = path()
    with history.open('a+', encoding='utf-8') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        entries = observations(file)
        lines = result_lines(rows, entries)
        # Preserve the matching panel when a re-read of the same result lost its title.
        if not lines[0].startswith('? ') or shop_review_state([*entries, ['result', lines[0]]]).result == lines[0]:
            view.crop((835, 475, 1110, 750)).save(history.with_suffix('.damage.png'))
        append(file, entries, 'result', lines[0])
    return '\n'.join(lines)


def last_damage():
    panel_path = path().with_suffix(".damage.png")
    if not panel_path.is_file():
        raise SystemExit("no observed result for this device")
    print(panel_path)
