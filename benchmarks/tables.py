"""Write one row per window and one per attempted CT position, including rejections."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
from metrics import ROOT, evaluate, positions, records
from run import sensitivity

from scanpair.transforms import METHODS


def export_csv(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def table_windows():
    sites = records("windows")
    with np.load(ROOT / "scores.npz", allow_pickle=False) as z:
        m, c = z["matrices"], z["coverage"]
    overlap = set(sensitivity(sites, m)["coarse"]["omitted"])
    rows = []
    for i, site in enumerate(sites):
        row = {
            "window": site["id"],
            "segment": site["segment"],
            "x": site["box"][0],
            "y": site["box"][1],
            "common": c[i, 0],
            "guarded": c[i, 1],
            "coarse_overlap": int(site["id"] in overlap),
            "w058": int(site["trace_warning"]),
        }
        for key in ("direct", "spline", "composed", "affine"):
            result = evaluate(m[i : i + 1, METHODS.index(key), 0])
            row[key + "_r"] = f"{result['texture']:.8f}"
            for axis in ("forward", "reverse"):
                row[key + "_" + axis] = result[axis]["exact"]
        rows.append(row)
    return rows


def table_positions():
    sites = records("positions")
    with np.load(ROOT / "controls.npz", allow_pickle=False) as z:
        dist, valid = positions(sites, z["pose"])
    rows = []
    accepted = iter(dist.T)
    for site, ok in zip(sites, valid, strict=True):
        x, y, z = site["xyz"]
        row = {"position": site["id"], "a_x": x, "a_y": y, "a_z": z, "status": site["status"]}
        errors = dict(zip(METHODS, next(accepted), strict=True)) if ok else {}
        for key in ("direct", "spline", "composed", "affine"):
            row[key + "_b_voxels"] = f"{errors[key]:.8f}" if ok else ""
        rows.append(row)
    return rows


def generate(directory):
    directory.mkdir(parents=True, exist_ok=False)
    export_csv(directory / "windows.csv", table_windows())
    export_csv(directory / "positions.csv", table_positions())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory")
    generate(parser.parse_args().out)
