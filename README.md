# hsr-cw

Terminal helper for playing Honkai: Star Rail Currency Wars on an Android device over adb:
screen detection, OCR of cards and shop, batched taps and drags, auto-battle fights, reward collection.

## Setup (macOS)

```sh
uv venv .venv
uv pip install --python .venv/bin/python pillow numpy
swiftc -O ocr.swift -o ocr        # Vision OCR helper
```

Requires `adb` in `PATH`, USB debugging enabled and the device authorised (`adb devices`).
Wi-Fi: `./hsr wifi IP:PORT CODE` with the pairing address and code from the device's wireless debugging dialog.

## Usage

```sh
./hsr doctor                       # device, resolution, foreground app, OCR helper
./hsr start                        # menu -> first decision of a run (or resume)
./hsr look                         # what is on screen and the next command
./hsr observe                      # one JSON observation for agents
./hsr ready                        # before fighting: items, copies, projector
./hsr prep 6 "Химеко: Нова"        # orbs, chests, roll for a card, board status
./hsr fight                        # auto-battle, wait for the result, look
./hsr                              # full command list
```

Coordinates are in screenshot space (1400 px wide). Named points and screen templates live in
`profiles/<width>x<height>/`; add new ones with `./hsr point` and `./hsr template`.
Inspect a saved frame with `./hsr look --png screenshot.png`. If multiple profiles match the image dimensions, select one with `HSR_PROFILE=3200x2136`.

The [agent skill](skills/hsr-currency-wars/SKILL.md) covers the current season, decisions and failure recovery. `./hsr observe --since previous.json` returns changed fields on the same screen. `./hsr history` prints local requests and observed combat results.

## Layout

| file | role |
|---|---|
| `hsr.py` | entry point, help, device and screen-inspection commands |
| `device.py` | adb, screenshots, input batches, points, templates |
| `screen.py` | which screen is shown, closing panels and dialogs, slot geometry |
| `parse.py` | pure parsers from OCR boxes to game data |
| `board.py` | preparation phase: shop, units, items, orbs, chests |
| `dialogs.py` | decision dialogs |
| `flow.py` | look, fight, start, finish |
| `rewards.py` | missions and promotion rewards |
| `ocr.py`, `ocr.swift` | macOS Vision OCR |

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -t .
```

`tests/fixtures/` holds saved screenshots (account UID blacked out); OCR tests skip without macOS and `./ocr`.
