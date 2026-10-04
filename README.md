# hsr-cw

Terminal helper for playing Honkai: Star Rail Currency Wars on an Android device over adb:
fast screenshots, screen-state detection, batched taps and drags, shop OCR, auto-battle fights.

## Setup (macOS)

```sh
uv venv .venv
uv pip install --python .venv/bin/python pillow numpy
swiftc -O ocr.swift -o ocr        # Vision OCR helper for shop names and gold
```

Requires `adb` in `PATH`, USB debugging enabled and the device authorised (`adb devices`).
Wi-Fi: `./hsr wifi IP:PORT CODE` with the pairing address and code from the device's wireless debugging dialog.

## Usage

```sh
./hsr doctor                       # device, resolution, foreground app
./hsr start                        # menu -> first decision of a run
./hsr shop                         # gold and shop card names
./hsr roll 10 "Химеко: Нова"       # reroll and buy matching cards, keep 50 gold (HSR_FLOOR)
./hsr place b5:o2 e1:f3            # drag units and items
./hsr fight                        # auto-battle, wait for the result, continue
./hsr                              # full command list
```

Coordinates are in screenshot space (1400 px wide). Named points and screen templates live in
`profiles/<width>x<height>/`; add new ones with `./hsr point` and `./hsr template`.

## Tests

```sh
.venv/bin/python -m unittest
```
