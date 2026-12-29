"""Larger post-score surface illustrations. Surround a fixed site by eight adjacent blocks."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
from sections import (
    PAIRS,
    RADIUS,
    SAMPLES,
    STEP,
    XY,
    Reader,
    gather,
    get_map,
    load,
    sample_grid,
    surface_area,
    transfer_grid,
)

ROOT = Path(__file__).resolve().parent
CASES = {
    "0343-0892": ["source", "affine", "ordinary", "guarded"],
    "1447-1047": ["source", "ordinary", "guarded", "legacy"],
}
STRIDE = 2 * RADIUS
WIDTH = STRIDE * STEP


def at(site, row, col):
    return dict(site, uv=(np.asarray(site["uv"]) + [col * STRIDE, row * STRIDE]).tolist())


def extract(tag, cache, out, workers, offline):
    """Read only the adjacent triangles and three corresponding XY windows per volume."""
    site = next(s for s in SAMPLES["sites"] if s["id"] == tag)
    pair = PAIRS[site["key"]]
    model = get_map(pair["A"]["id"], pair["C"]["id"])
    meta = {
        "site": tag,
        "methods": CASES[tag],
        "map": model["sha256"],
        "original": model["source"],
        "alternate": model["target"],
        "pitch_um": model["pitch_um"],
        "uv": site["uv"],
        "segment": site["segment"],
        "area_mm2": 0,
        "blocks": [],
        "cuts": [],
    }
    layers = {k: np.zeros((3 * WIDTH + 1,) * 2, np.uint8) for k in CASES[tag]}
    for side, methods in (("A", ["source"]), ("C", CASES[tag][1:])):
        reader = Reader(pair[side], cache, offline=offline)
        for row in [-1, 0, 1]:
            for col in [-1, 0, 1]:
                tile = at(site, row, col)
                original = load(tile)
                if side == "A":
                    meta["area_mm2"] += surface_area(original, model["pitch_um"])
                coords = {}
                for method in methods:
                    grid = original if side == "A" else transfer_grid(original, model, method)[0]
                    coords[method] = sample_grid(grid)
                points = [p[ok] for p, ok in coords.values()]
                # Use the public center-window offset on all three cuts. No method moves C.
                if row == col:
                    center = np.rint(original.xyz[RADIUS, RADIUS]).astype(int)
                    assert (center >= 0).all()
                    if side == "C":
                        center += np.subtract(site["origins"][1], site["origins"][0])
                    if row == 0:
                        center = np.asarray(site["origins"][int(side == "C")]) + site["side"] // 2
                    y, x = np.mgrid[-XY // 2 : XY // 2, -XY // 2 : XY // 2]
                    plane = (np.stack([x, y, np.zeros_like(x)], axis=-1) + center).reshape(-1, 3)
                    points.append(plane)
                sample, proof = gather(reader, points, workers)
                meta["blocks"].append(dict(side=side, uv=tile["uv"], **proof))
                if row == col:
                    layers[f"{side}_xy{row + 1}"] = sample(plane).reshape(XY, XY)
                    meta["cuts"].append({"side": side, "uv": tile["uv"], "xyz": center.tolist()})
                # Sample each cell half-open so a hole on either block stays a hole.
                h, w = WIDTH + int(row == 1), WIDTH + int(col == 1)
                i, j = (row + 1) * WIDTH, (col + 1) * WIDTH
                for name, (p, ok) in coords.items():
                    valid = ok[:h, :w]
                    target = layers[name][i : i + h, j : j + w]
                    target[valid] = sample(p[:h, :w][valid])
                print(
                    tag,
                    side,
                    tile["uv"],
                    proof["tiles"],
                    "indexed blanks",
                    proof["absent"],
                    flush=True,
                )
                del sample
        reader.tile.cache_clear()
    meta["layers"] = {k: sha256(v.tobytes()).hexdigest() for k, v in layers.items()}
    out.mkdir(exist_ok=True, parents=True)
    np.savez_compressed(out / (tag + ".npz"), **layers)
    (out / (tag + ".json")).write_text(json.dumps(meta, separators=(",", ":")) + "\n")
    print("Sampled", meta["area_mm2"], "source mm²", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3, choices=range(1, 9))
    p.add_argument("--offline", action="store_true")
    p.add_argument("sites", nargs="*", help="One or more of " + ", ".join(CASES))
    args = p.parse_args()
    if set(args.sites) - CASES.keys():
        p.error("Unknown illustration")
    for name in args.sites or CASES:
        extract(name, args.cache, args.out, args.workers, args.offline)
