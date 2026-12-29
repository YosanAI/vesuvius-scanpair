"""Local inspection windows. The optional public requests contain only CT object byte ranges."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .native import Reader, a_hash
from .reconstruction import MAPS, checked, load_source

WINDOW_INDEX = "ea138987518c7ea9c6468b115a3ece8200c1d230384e93b75b8951d8e59b6880"
SIDE = 96


def window_plan(mesh, model, provenance, uv):
    """Use the same pilot crop line as the study. No tested alignment chooses the C view."""
    pins = checked(MAPS / "windows.json", WINDOW_INDEX)[model["key"]]
    for k, which in zip("AC", ("source", "target"), strict=True):
        volume = pins[k]
        if volume["id"] != model[which] or volume["shape"] != model[which + "_shape"]:
            raise ValueError("Inconsistent inspection volume")
    u, v = uv
    if (
        any(type(i) is not int for i in (u, v))
        or not 0 <= u < mesh.valid.shape[1]
        or not 0 <= v < mesh.valid.shape[0]
        or not mesh.valid[v, u]
    ):
        raise ValueError("Choose a valid source vertex in zero-based U V (column row) order")
    p = mesh.xyz[v, u].astype(float)
    if np.any(p > np.array(model["source_shape"]) - 1):
        raise ValueError("Vertex outside the source frame")
    corner = np.floor(p).astype(int) + 1 - SIDE // 2
    change = round(float(np.polyval(pins["seed"], np.floor(p[2]) + 0.5)))
    origins = [corner, corner + [0, 0, change]]
    for i, k in enumerate("AC"):
        if np.any(origins[i] < 0) or np.any(origins[i] + SIDE > pins[k]["shape"]):
            raise ValueError("Choose a vertex at least 48 voxels from both volume edges")
    info = {
        "schema": "scanpair.window.v1",
        "source_volume": model["source"],
        "target_volume": model["target"],
        "map_sha256": model["sha256"],
        "input_sha256": provenance["input_sha256"],
        "uv": list(uv),
        "source": p.tolist(),
        "origins": [x.tolist() for x in origins],
        "side": SIDE,
        "layout": "A,C uint8 ZYX level 0",
        "pitch_um": model["pitch_um"],
        "license": "Vesuvius Challenge CC BY-NC 4.0. Native inspection crops. See NOTICE.md.",
    }
    return pins, info


def encode(info, crops):
    """Bounded wire format. JSON line, two fixed-size uint8 cubes, raw SHA-256 trailer."""
    if len(crops) != 2:
        raise ValueError("Expected two cubes")
    for crop in crops:
        if crop.shape != (SIDE,) * 3 or crop.dtype != np.uint8 or not crop.any():
            raise ValueError("Empty or invalid CT window")
    metadata = {**info, "raw_sha256": [a_hash(c) for c in crops]}
    header = json.dumps(metadata, separators=(",", ":"), allow_nan=False).encode()
    if len(header) > 4096:
        raise ValueError("Window metadata too large")
    body = header + b"\n" + b"".join(c.tobytes() for c in crops)
    return body + hashlib.sha256(body).digest()


def export_window(
    path, output, uv, cache, source=None, target=None, confirm_level_zero=False, public=False
):
    path, output, cache = map(Path, (path, output, cache))
    if output.suffix.lower() != ".spct" or output.is_symlink() or output.exists():
        raise ValueError("Choose a fresh output file with extension .spct")
    if any(path.resolve() in (p.resolve(), *p.resolve().parents) for p in (cache, output)):
        raise ValueError("Keep both the window and the cache outside the source mesh")
    info_inputs = load_source(path, source, target, confirm_level_zero)
    pins, info = window_plan(*info_inputs, uv)

    def read(k):
        reader = Reader(pins[k], cache, offline=not public)
        lo = np.array(info["origins"]["AC".index(k)])
        return reader.crop(lo, lo + SIDE)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            (a, an), (c, cn) = pool.map(read, "AC")
    except FileNotFoundError as e:
        raise ValueError("Incomplete CT cache. Use --public to request public CT ranges.") from e
    info["absent_tiles"] = [an, cn]
    data = encode(info, [a, c])
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as d:
        temp = Path(d) / "window"
        temp.write_bytes(data)
        if temp.read_bytes() != data:
            raise OSError("Window readback failed")
        # Link only if a destination still does not exist.
        os.link(temp, output)
    return {**info, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
