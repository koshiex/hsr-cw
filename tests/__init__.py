"""Tests run offline: the 3200x2136 profile without a device, scratch files in a temp folder.

The environment is set here, before any test module imports device (which reads HSR_WORK at import).
"""
import os
import tempfile

os.environ.setdefault("HSR_PROFILE", "3200x2136")
os.environ.setdefault("HSR_WORK", tempfile.mkdtemp(prefix="hsr-tests-"))
