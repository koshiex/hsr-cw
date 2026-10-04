"""Offline setup for fixture tests: the 3200x2136 profile without a device, scratch files in a temp folder.

Import this module before device / screen / board so the environment is set when they read it.
"""
import os
import tempfile
from pathlib import Path

from PIL import Image

os.environ.setdefault("HSR_PROFILE", "3200x2136")
os.environ.setdefault("HSR_WORK", tempfile.mkdtemp(prefix="hsr-tests-"))

FIXTURES = Path(__file__).resolve().with_name("fixtures")


def fixture(name: str) -> Image.Image:
    """Saved screenshots at view size (1400 px wide); the account UID is blacked out."""
    return Image.open(FIXTURES / f"{name}.jpg").convert("RGB")
