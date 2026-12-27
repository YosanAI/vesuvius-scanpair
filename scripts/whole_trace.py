"""Build or check the complete 31-layer pair for PHerc1447 segment 20250702235910.

Allow about 2 GB of disk for input cache and output. Only the verified
public inputs are downloaded. Rerun with the same cache to resume.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import numcodecs
import numpy as np
import zarr

from scanpair import A, B, volumes
from scanpair.export import ngff_metadata
from scanpair.inputs import Inputs
from scanpair.trace import credit, geometry, render, segment_record, transfer
from scanpair.volumes import PITCH, URLS, array_hash

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from public import Public, require

SEG = "20250702235910"
LAYERS = np.arange(31)
SHAPE = (31, 2980, 3240)
TILE = (31, 256, 256)
PLAN = ROOT / "benchmarks/whole.json"


def plan():
    spec = json.loads(PLAN.read_bytes())
    require(spec["segment"] == SEG and tuple(spec["shape"]) == SHAPE, "Wrong surface")
    boxes = [v["box"] for v in spec["tiles"].values()]
    _, height, width = SHAPE
    expected = [
        [x, y, min(256, width - x), min(256, height - y)]
        for y in range(0, height, 256)
        for x in range(0, width, 256)
    ]
    require(boxes == expected, "Expected the complete nonoverlapping raster")
    return spec


def original(source, objects, box):
    x, y, w, h = box
    url = segment_record(SEG)["surface"] + "/0/"
    keys = [".zarray"] + [
        f"0.{i}.{j}"
        for i in range(y // 128, (y + h - 1) // 128 + 1)
        for j in range(x // 128, (x + w - 1) // 128 + 1)
    ]
    saved = {}
    for key in keys:
        pin = objects[key]
        # Reproduce the pinned snapshot. Only its 232 known absences are filled.
        if pin is None:
            data = b""
        else:
            data = source.verified(
                SEG + "-" + key,
                pin["h"],
                lambda key=key, pin=pin: volumes.fetch(url + key, limit=pin["n"])[0],
            )
        saved["a_" + key] = np.frombuffer(data, "u1")
    io = Inputs(saved)
    a, presence = io.layers(SEG, box, LAYERS)
    require(io.objects == {k: objects[k] for k in keys}, "Bad source objects")
    return a, presence


def resampled(source, mesh, key, r):
    box = r["box"]
    if "native" not in r:
        return np.zeros((31, box[3], box[2]), "u1")
    field, depths, (lo, hi) = geometry(mesh, box, LAYERS)
    require(np.array_equal([lo, hi], r["bounds"]), "Native bounds differ")
    raw = source.block("whole-" + key, B, r["bounds"], r["native"])
    return render(field, depths, raw, lo)[0]


def metadata(spec):
    return {
        "format": "scanpair-whole-1",
        "segment": SEG,
        "volumes": [A, B],
        "method": "direct",
        "axes": "channel,layer,y,x",
        "pitch_um": [PITCH[A], PITCH[B]],
        "energy_keV": [116, 99],
        "box_xywh": [0, 0, SHAPE[2], SHAPE[1]],
        "layers": [0, 30],
        "signed_normal_um": ((15 - LAYERS) * PITCH[A]).tolist(),
        "normal": "column tangent cross row tangent",
        "support_classes": ["neither", "A only", "B only", "both"],
        "counts": spec["counts"],
        "paired_all_layers": spec["paired_all_layers"],
        "source": segment_record(SEG)["surface"],
        "native": URLS[B],
        "grid_sha256": segment_record(SEG)["grid"],
        "absent_A_objects": [k for k, v in spec["objects"].items() if v is None],
        "absent_A_tile_size": [31, 128, 128],
        "credit": credit(SEG),
        "changes": "Original A layers and a new B resampling on transferred vertices, plus support labels.",
        "license": "https://creativecommons.org/licenses/by-nc/4.0/",
        "warning": "Positive sample support cannot establish sheet identity or ink.",
    }


def check_tile(row, a, b, labels):
    for name, data in [("A", a), ("B", b), ("support", labels)]:
        require(
            data.dtype == np.uint8 and array_hash(data) == row[name],
            f"{name} differs at {row['box']}",
        )
    require(np.array_equal((a > 0) + 2 * (b > 0), labels), "Incorrect support")


def section(row):
    x, y, w, h = row["box"]
    return (slice(None), slice(y, y + h), slice(x, x + w))


def verify(folder, spec):
    group = zarr.open_group(folder, mode="r", zarr_format=2)
    a = group["0"]
    b = group["labels/support/0"]
    require(a.shape == (2, *SHAPE) and b.shape == SHAPE, "Wrong dimensions")
    for name, data in ngff_metadata(metadata(spec)):
        if name.endswith(".zattrs"):
            require(
                json.loads((folder / name).read_bytes()) == json.loads(data), "Changed metadata"
            )
    counts = np.zeros(4, dtype="i8")
    through = 0
    for row in spec["tiles"].values():
        idx = section(row)
        x, y = a[(slice(None), *idx)]
        support = b[idx]
        check_tile(row, x, y, support)
        counts += np.bincount(support.ravel(), minlength=4)
        through += int((support == 3).all(axis=0).sum())
    require(
        counts.tolist() == spec["counts"] and through == spec["paired_all_layers"], "Counts changed"
    )
    print(
        "Verified",
        len(spec["tiles"]),
        "tiles. Support 0 through 3",
        counts.tolist(),
        "and",
        through,
        "jointly supported columns.",
    )


def write_tiles(folder, source, spec):
    mesh, _ = transfer(source.original(SEG), SEG)
    metadata_bytes = ngff_metadata(metadata(spec))
    for name, value in metadata_bytes:
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(value)
    group = zarr.open_group(folder, mode="r+", zarr_format=2)
    codec = numcodecs.Zlib(level=4)
    images = group.create_array(
        "0", shape=(2, *SHAPE), dtype="u1", chunks=(1, *TILE), compressor=codec, fill_value=0
    )
    labels = group["labels/support"].create_array(
        "0", shape=SHAPE, dtype="u1", chunks=TILE, compressor=codec, fill_value=0
    )
    for i, (key, r) in enumerate(spec["tiles"].items(), 1):
        a, present = original(source, spec["objects"], r["box"])
        b = resampled(source, mesh, key, r)
        support = ((a > 0) & present).astype("u1") + 2 * (b > 0).astype("u1")
        check_tile(r, a, b, support)
        idx = section(r)
        images[(slice(None), *idx)] = np.stack([a, b])
        labels[idx] = support
        print(f"{i:3d} / {len(spec['tiles'])}   {key}", flush=True)


def build(target, source, spec):
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".whole-") as tmp:
        staged = Path(tmp) / "pair.ome.zarr"
        write_tiles(staged, source, spec)
        verify(staged, spec)
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        os.rename(staged, target)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="New OME-Zarr directory")
    mode.add_argument("--check", type=Path, help="Check an existing output without network access")
    p.add_argument("--cache", type=Path, default=ROOT / "cache")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    args = p.parse_args()
    spec = plan()
    if args.check is not None:
        verify(args.check, spec)
    else:
        source = Public(args.cache, args.workers, offline=args.offline)
        build(args.out, source, spec)


if __name__ == "__main__":
    main()
