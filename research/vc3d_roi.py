"""Build sparse, native level-zero VC3D inspection volumes using the demo's real target voxels."""

from __future__ import annotations

import argparse
import gzip
import json
from itertools import product
from pathlib import Path

import numpy as np
from catalogue import ROOT, digest, write
from lock import unpack

SITES = {"1447": ["1447-1047", "1447-1070"], "0343": ["0343-0892"]}


def build(key, out, samples, raw=None):
    pair = json.loads((ROOT / "data/pairs.json").read_text())[key]
    vol = pair["C"]
    w, h, d = vol["shape"]
    path = out / (vol["id"] + ".zarr")
    level = path / "0"
    level.mkdir(parents=True, exist_ok=False)
    write(path / ".zgroup", {"zarr_format": 2})
    write(path / ".zattrs", {})
    write(
        path / "meta.json",
        {
            "type": "vol",
            "uuid": vol["id"],
            "name": vol["id"],
            "format": "zarr",
            "width": w,
            "height": h,
            "slices": d,
            "voxelsize": pair["pitch"],
            "min": 0,
            "max": 255,
        },
    )
    write(
        level / ".zarray",
        {
            "zarr_format": 2,
            "shape": [d, h, w],
            "chunks": [64] * 3,
            "dtype": "|u1",
            "compressor": None,
            "fill_value": 0,
            "order": "C",
            "filters": None,
            "dimension_separator": ".",
        },
    )
    plan = unpack(ROOT / "data/calibration" / f"{key}.json.gz")["plan"]["sites"]
    measurements = unpack(ROOT / "data/observations" / f"{key}.json.gz")["rows"]
    pins = {}
    for sid in SITES[key]:
        site = next(s for s in plan if s["id"] == sid)
        observation = next(s for s in measurements if s["id"] == sid)
        box = np.asarray(site["boxes"][1])
        if raw:
            data = (raw / f"{sid}.raw").read_bytes()
        else:
            data = gzip.decompress((samples / f"{sid}.bin").read_bytes())
        raw_pin = next(
            r for r in json.loads((ROOT / "data/captures.json").read_text()) if r["id"] == sid
        )
        if digest(data) != raw_pin["raw_sha256"]:
            raise ValueError("Native ROI digest mismatch")
        cube = np.frombuffer(data, "u1").reshape(2, 128, 128, 128)[1]
        lo = box.mean(0).astype(int) - 64
        hi = lo + 128
        if digest(cube[40:88, 40:88, 40:88].tobytes()) != observation["hashes"][1]:
            raise ValueError("Target patch mismatch")
        keys = product(
            *(range(i, j) for i, j in zip(lo[::-1] // 64, (hi[::-1] + 63) // 64, strict=True))
        )
        digests = {}
        for tile in keys:
            tile_lo = np.array(tile) * 64
            a, b = np.maximum(lo[::-1], tile_lo), np.minimum(hi[::-1], tile_lo + 64)

            def sub(origin, a=a, b=b):
                return tuple(slice(i, j) for i, j in zip(a - origin, b - origin, strict=True))

            dest = np.zeros((64,) * 3, dtype="u1")
            dest[sub(tile_lo)] = cube[sub(lo[::-1])]
            name = ".".join(map(str, tile))
            if (level / name).exists():
                raise ValueError("Overlapping tiles")
            (level / name).write_bytes(dest.tobytes())
            digests[name] = digest(dest.tobytes())
        pins[sid] = {
            "segment": site["segment"],
            "uv": site["uv"],
            "target": observation["reference"],
            "lower_xyz": lo.tolist(),
            "upper_exclusive_xyz": hi.tolist(),
            "target_patch_sha256": observation["hashes"][1],
            "tiles": digests,
        }
        print(sid, site["segment"], site["uv"], pins[sid]["target"], flush=True)
    write(out / f"{key}-tiles.json", pins)
    print(path, "Native sparse Zarr. Outside the named ROIs the volume is blank.", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key", choices=SITES)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--samples", type=Path, default=ROOT.parent / "demo/public/transfer/ct")
    p.add_argument("--raw", type=Path, help="use freshly captured .raw cube pairs")
    args = p.parse_args()
    build(args.key, args.out, args.samples, args.raw)
