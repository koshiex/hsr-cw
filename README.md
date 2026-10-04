# hsr-cw

Terminal helper for playing Honkai: Star Rail on an Android device over adb:
fast screenshots, batched taps and drags, named screen points per resolution.

## Setup

```sh
uv venv .venv
uv pip install --python .venv/bin/python pillow numpy
```

Requires `adb` in `PATH`, USB debugging enabled and the device authorised (`adb devices`).

## Usage

```sh
./hsr doctor                       # device, resolution, foreground app
./hsr shot s1                      # /tmp/claude-501/hsr/s1.png, 1400 px wide
./hsr do "tap shop; wait 1; drag b2 f1; shot s2"
./hsr zoom 170 722 460 125         # full-resolution crop for small text
./hsr points                       # named points for this resolution
```

Coordinates are in screenshot space (1400 px wide). Named points live in
`profiles/<width>x<height>.json`; add new ones with `./hsr point NAME X Y`.
