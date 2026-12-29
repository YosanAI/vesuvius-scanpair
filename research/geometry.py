"""Round-trip public tifxyz files and compare the same UV faces in A and C."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import tifffile
from catalogue import ROOT, collect_meshes
from scipy.ndimage import label

from scanpair.mesh import read
from scanpair.reconstruction import export_mesh


def quads(valid):
    return valid[:-1, :-1] & valid[1:, :-1] & valid[:-1, 1:] & valid[1:, 1:]


def normals(grid, mask):
    """Area vectors for two consistently oriented triangles split on the NW–SE diagonal."""
    a = grid[:-1, :-1][mask].astype(float)
    b = grid[:-1, 1:][mask] - a
    c = grid[1:, 1:][mask] - a
    d = grid[1:, :-1][mask] - a
    return np.vstack((np.cross(b, c), np.cross(c, d))) * 0.5


def length(v):
    return np.linalg.norm(v, axis=-1)


def inspect(before, after, regions, pitch):
    if before.scale != after.scale or before.xyz.shape != after.xyz.shape:
        raise ValueError("UV topology changed")
    if np.any(after.valid & ~before.valid):
        raise ValueError("A missing input vertex was filled")
    initial = quads(before.valid)
    retained = quads(after.valid)
    supported = after.valid & (regions != 5)
    interior = quads(supported)
    scale = (pitch / 1000) ** 2
    full_area = length(normals(before.xyz, initial)).sum() * scale
    kept_a = normals(before.xyz, retained)
    kept_c = normals(after.xyz, retained)
    viable = (length(kept_a) > 1e-8) & (length(kept_c) > 1e-8)
    reversed_ = ((kept_a * kept_c).sum(axis=1) <= 0) & viable
    # Flag large *changes* of the displacement field across short grid edges.
    delta = after.xyz.astype(float) - before.xyz
    changes = []
    for axis in (0, 1):
        both = np.diff(after.valid.astype(int), axis=axis) == 0
        both &= np.take(after.valid, range(1, after.valid.shape[axis]), axis=axis)
        changes.extend(length(np.diff(delta, axis=axis)[both]))
    return {
        "source_components": label(before.valid)[1],
        "target_components": label(after.valid)[1],
        "strict_components": label(supported)[1],
        "source_quads": int(initial.sum()),
        "target_quads": int(retained.sum()),
        "strict_quads": int(interior.sum()),
        "source_mm2": full_area,
        "retained_source_mm2": length(kept_a).sum() * scale,
        "target_mm2": length(kept_c).sum() * scale,
        "strict_source_mm2": length(normals(before.xyz, interior)).sum() * scale,
        "reversed": int(reversed_.sum()),
        "degenerate": int((~viable).sum()),
        "edges": len(changes),
        "edge_change_max_vox": float(max(changes, default=0)),
        "edge_change_gt_2": int((np.asarray(changes) > 2).sum()),
    }


def run(cache, outputs, out, fetch=False):
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    if fetch:
        collect_meshes(cache, pairs)
        if pairs != json.loads((ROOT / "data/pairs.json").read_text()):
            raise ValueError("The source files differ from the registered dataset")
    rows = []
    for key, pair in pairs.items():
        for seg in pair["meshes"]:
            name = seg + ".tifxyz"
            path = cache / "meshes" / name
            src = read(path)
            for variant in ("auto", "campbell") if key == "0211" else ("auto",):
                dest = outputs / variant / name
                rec = export_mesh(path, dest, method=variant)
                dst = read(dest)
                regions = tifffile.imread(dest / "region.tif")
                if (
                    dst.meta["coordinates"]["volume_uuid"] != pair["C"]["id"]
                    or rec["segment"] != seg
                    or rec["source_volume"] != pair["A"]["id"]
                    or rec["counts"]["retained"] != int(dst.valid.sum())
                    or not np.all(dst.xyz[~dst.valid] == -1)
                    or not np.all(dst.xyz[dst.valid] <= np.asarray(pair["C"]["shape"]) - 1)
                ):
                    raise ValueError(f"Readback mismatch in {seg}")
                metrics = inspect(src, dst, regions, pair["pitch"])
                row = dict(
                    scroll=pair["scroll"],
                    segment=seg,
                    variant=variant,
                    method=rec["method"],
                    **rec["counts"],
                    **metrics,
                    grid_sha256=rec["output_grid_sha256"],
                )
                rows.append(row)
                print(
                    key,
                    seg,
                    variant,
                    row["retained"],
                    row["valid_source"],
                    row["reversed"],
                    flush=True,
                )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--fetch", action="store_true", help="retrieve and check missing public meshes"
    )
    args = parser.parse_args()
    run(args.cache, args.outputs, args.out, args.fetch)
