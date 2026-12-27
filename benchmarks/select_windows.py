"""Recreate the fixed validation sites from geometry and prior footprints.

Only the original public meshes are read. This script does not open any
candidate surface layers, native CT blocks, or similarity matrices.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
from metrics import ROOT, records
from public import Public, require

from scanpair import A, B
from scanpair.surface import locations
from scanpair.trace import geometry
from scanpair.transforms import METHODS, catalog
from scanpair.volumes import SHAPES

SIZE = 128


def candidates(segment, width, height):
    keys = []
    for y in range(0, height - SIZE + 1, 64):
        for x in range(0, width - SIZE + 1, 64):
            key = f"E131/1/{segment}/{y}/{x}".encode()
            keys.append((hashlib.sha256(key).hexdigest(), x, y))
    return sorted(keys)


def gap(a, b):
    """Maximum signed axial separation of two half-open boxes."""
    return np.maximum(a[0] - b[1], b[0] - a[1]).max()


def consider(x, y, old, chosen, prior, src, grids, controls):
    point = np.array([x, y])
    patch = np.stack([point, point + SIZE])
    if any(gap(patch, p) < 64 for p in old):
        return "near old window", None
    if any(np.max(np.abs(point - v)) < 320 for v in chosen):
        return "same surface spacing", None
    mask = grids["direct"].valid
    if not mask[
        max(0, y // 20 - 2) : (y + SIZE) // 20 + 3, max(0, x // 20 - 2) : (x + SIZE) // 20 + 3
    ].any():
        return "empty geometry", None
    box = [x, y, SIZE, SIZE]
    center = ((y + SIZE / 2) * 0.05, (x + SIZE / 2) * 0.05)
    supported = locations(grids["direct"], (SIZE, SIZE), center).valid
    if not supported.any():
        return "empty support", None
    if supported.mean() < 0.98:
        return "limited geometry", None
    a = locations(src, (SIZE, SIZE), center)
    require(a.valid[supported].all(), "Missing reference geometry")
    bounds = np.array(a.bounds(15.0))
    if np.any(bounds[0] < 0) or np.any(bounds[1] > SHAPES[A]):
        return "source bounds", None
    diff = np.maximum(bounds[0] - controls, controls - bounds[1])
    if diff.max(axis=1).min() < 64:
        return "near fitted point", None
    boxes = []
    for mesh in grids.values():
        field, _, native = geometry(mesh, box, np.arange(31), B)
        if not np.array_equal(field.valid, supported):
            return "alternative domain", None
        boxes.append(native)
    lo, hi = np.min(np.array(boxes)[:, 0], axis=0), np.max(np.array(boxes)[:, 1], axis=0)
    if (hi - lo).max() > 256 or np.prod(hi - lo) > 16777216:
        return "target size", None
    if any(gap(bounds, other) < 0 for other in prior):
        return "overlapping native source", None
    prior.append(bounds)
    chosen.append(point)
    return None, {"box": box, "A_box": bounds.tolist(), "B_box": [lo.tolist(), hi.tolist()]}


def select(source):
    with np.load(ROOT / "controls.npz", allow_pickle=False) as z:
        controls = z["xyz"]
    with np.load(ROOT / "footprints.npz", allow_pickle=False) as z:
        prior_uv = z["prior_uv"]
    info = catalog()
    ids = sorted(set(info["segments"]) - {info["example"]["segment"]})
    audit = {}
    selected = []
    prior = []
    for i, seg in enumerate(ids):
        rec = info["segments"][seg]
        src = source.original(seg)
        grids = {name: source.mesh(seg, name) for name in METHODS}
        prev = prior_uv[prior_uv[:, 0] == int(seg), 1:]
        old = np.stack([prev[:, :2], prev[:, :2] + prev[:, 2:]], axis=1)
        keys = candidates(seg, rec["cols"], rec["rows"])
        prefix = hashlib.sha256()
        skip = Counter()
        chosen = []
        for key, x, y in keys:
            if len(chosen) == 3:
                break
            prefix.update((key + "\n").encode())
            reason, data = consider(x, y, old, chosen, prior, src, grids, controls)
            if reason:
                skip[reason] += 1
            else:
                selected.append({"segment": seg, "id": f"R{i:02d}.{len(chosen) - 1}", **data})
        audit[seg] = {
            "width": rec["cols"],
            "height": rec["rows"],
            "total": len(keys),
            "examined": skip.total() + len(chosen),
            "selected": len(chosen),
            "skipped": dict(skip),
            "previous": len(prev),
            "prefix_hash": prefix.hexdigest(),
        }
        print(seg, len(chosen), "selected from", audit[seg]["examined"], "examined", flush=True)
    return audit, selected


def verify(source):
    audit, selected = select(source)
    expected = json.loads((ROOT / "selection.json").read_text())
    for seg, r in audit.items():
        require(r == expected[seg], f"Changed candidate history on {seg}: {r}")
    windows = records("windows")
    require(len(windows) == len(selected), "Window count changed")
    for ref, actual in zip(windows, selected, strict=True):
        require(all(ref[k] == v for k, v in actual.items()), f"Different site at {actual['id']}")
    print("Verified site choice, order and both native bounds for", len(selected), "windows")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=ROOT.parent / "cache")
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    verify(Public(args.cache, offline=args.offline))
