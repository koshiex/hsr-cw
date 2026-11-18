"""Cache verified unit panel reads for matching portrait artwork on the same profile."""
import hashlib
import json
import tempfile
from functools import lru_cache

import numpy as np

import device as d
from pathlib import Path


def portrait_key(view, token):
    from readiness import portrait
    face = portrait(view, token).astype("uint8")
    digest = hashlib.sha256(face.tobytes()).hexdigest()
    # Keep the full digest for exact matches and a 4x4 RGB thumbnail for compression noise.
    thumb = face.reshape(4, 4, 4, 4, 3).mean(axis=(1, 3)).round().astype("uint8")
    return f"{d.profile_dir().name}-{token[0]}-{digest}-{thumb.tobytes().hex()}"


def read_info(path):
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if isinstance(stored, str):  # caches written before the position field
        return {'name': stored} if stored else {}
    return stored if isinstance(stored, dict) else {}


@lru_cache(maxsize=1024)
def thumbnail(encoded):
    return np.frombuffer(bytes.fromhex(encoded), dtype=np.uint8).astype(np.int16)


def portrait_info(key):
    folder = d.WORK / "portraits"
    exact = read_info(folder / (key + ".json"))
    if exact:
        return exact
    prefix, digest, encoded = key.rsplit("-", 2)
    legacy = read_info(folder / (f"{prefix}-{digest}.json"))
    if legacy:
        return legacy
    target = thumbnail(encoded)
    match = None
    for path in folder.glob(prefix + "-*-*.json"):
        sample = path.stem.rsplit("-", 1)[-1]
        if len(sample) != len(encoded):
            continue
        try:
            delta = np.abs(target - thumbnail(sample))
        except ValueError:
            continue
        if delta.max() > 6 or delta.mean() > 1.5:
            continue
        candidate = read_info(path)
        if not candidate.get("name") or (match and candidate != match):
            return {}
        match = candidate
    return match or {}


def cached(key):
    name = portrait_info(key).get('name')
    return name if isinstance(name, str) and name else None


def cached_position(key):
    position = portrait_info(key).get('position')
    return position if isinstance(position, str) and position else None


def remember(key, info):
    if info is None or info.name == "?" or info.position == "?":
        return
    folder = d.WORK / "portraits"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False) as file:
        json.dump({'name': info.name, 'position': info.position}, file, ensure_ascii=False)
    Path(file.name).replace(folder / (key + ".json"))
