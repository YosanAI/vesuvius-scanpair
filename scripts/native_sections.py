"""Export a measured axial CT plane in A coordinates and its registered B samples.

The plane stays fixed when changing surface depth. It is independent of the
curved x/layer and y/layer sections derived from the sampled stacks.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from build_examples import CASES, METHODS, ROOT, Public, records
from scipy import ndimage as ndi

from scanpair import A, B, volumes
from scanpair.trace import geometry
from scanpair.transforms import catalog, forward
from scanpair.volumes import array_hash, sha


def acquire(source, key, row, root, expected=None):
    seg = row["segment"]
    original = source.original(seg)
    x, y, w, h = row["box"]
    patch = geometry(original, (x + w // 2, y + h // 2, 1, 1), [15], A)[0]
    center = patch.positions[0, 0]
    native = np.rint(center).astype(int)
    start = native - [64, 64, 0]
    stop = start + [128, 128, 1]
    # z is constant in A. Each map supplies a different curved sample in B.
    yy, xx = np.indices((128, 128))
    xyz = np.column_stack([xx.ravel(), yy.ravel(), np.zeros(128 * 128)]) + start
    names = METHODS if key != "edge" else ("direct",)
    p = np.stack([forward(xyz, k) for k in names])
    lo = np.floor(p.min((0, 1))).astype(int)
    hi = np.ceil(p.max((0, 1))).astype(int) + 1

    def read(label, vol, lower, upper):
        if expected is None:
            return volumes.crop(vol, lower, upper, workers=source.workers)
        return source.block(key + "-axial-" + label, vol, [lower, upper], expected[label]["hash"])

    a = read("A", A, start, stop)
    b = read("B", B, lo, hi)

    def sample(region, locations):
        return ndi.map_coordinates(
            region,
            (locations - lo).T[::-1],
            order=1,
            output=np.float32,
            mode="constant",
            prefilter=False,
        )

    images = [a[0]]
    for positions in p:
        data = np.rint(sample(b, positions)).clip(0, 255).astype("u1")
        data[sample(b > 0, positions) < 0.999999] = 0
        images.append(data.reshape(128, 128))
    payload = np.stack(images)
    root.mkdir(exist_ok=True, parents=True)
    (root / "axial.bin").write_bytes(gzip.compress(payload.tobytes(), compresslevel=7, mtime=0))
    d = {
        "A": {"bounds": [start.tolist(), stop.tolist()], "hash": array_hash(a)},
        "B": {"bounds": [lo.tolist(), hi.tolist()], "hash": array_hash(b)},
        "channels": ["original", *names],
        "samples": array_hash(payload),
        "center": center.tolist(),
        "sha256": sha((root / "axial.bin").read_bytes()),
    }
    if expected is not None:
        # Different CPU vector instructions can change the final digits.
        if not np.allclose(center, expected["center"], atol=1e-8, rtol=0):
            raise ValueError("Different axial centre for " + key)
        for k in ["A", "B", "channels", "samples"]:
            if d[k] != expected[k]:
                raise ValueError("Different axial samples for " + key)
    (root / "axial.json").write_text(json.dumps(d, indent=2) + "\n")
    print(key, "axial", array_hash(payload), flush=True)


def run(out, source, check=True):
    cases = {s["id"]: s for s in records("windows")}
    cases["edge"] = catalog()["example"]
    for key in CASES:
        ref = ROOT / "demo/public/data" / key / "axial.json"
        expected = json.loads(ref.read_bytes()) if check else None
        acquire(source, key, cases[key], out / key, expected)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="new output directory")
    p.add_argument("--cache", type=Path, default=ROOT / "cache")
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    if args.out.exists() or args.out.is_symlink():
        p.error("Choose a new output directory")
    run(args.out, Public(args.cache, offline=args.offline))
