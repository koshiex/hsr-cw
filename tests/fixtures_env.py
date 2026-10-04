"""Saved screenshots for fixture tests (view size, account UID blacked out)."""
from pathlib import Path

from PIL import Image

FIXTURES = Path(__file__).resolve().with_name("fixtures")


def fixture(name: str) -> Image.Image:
    return Image.open(FIXTURES / f"{name}.jpg").convert("RGB")
