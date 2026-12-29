"""Diagnostics only. Probe frozen field Jacobians and jumps across calibration boundaries."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from catalogue import ROOT
from lock import unpack

from scanpair.reconstruction import get_map, predict
from scanpair.reconstruction_model import evaluate, support


def derivatives(m, x, method, delta=0.25):
    # Central differences in XYZ. One 3 x 3 Jacobian per locked study address.
    delta_xyz = np.eye(3) * delta
    pairs = np.vstack([x + d for d in np.vstack([delta_xyz, -delta_xyz])])
    q = predict(pairs, m, method).xyz.reshape(6, len(x), 3)
    jac = ((q[:3] - q[3:]) / (2 * delta)).transpose(1, 2, 0)
    det = np.linalg.det(jac)
    singular = np.linalg.svd(jac, compute_uv=False)
    return {
        "probes": len(x),
        "det_min": det.min(),
        "det_max": det.max(),
        "det_le_zero": int((det <= 0).sum()),
        "min_stretch": singular.min(),
        "max_stretch": singular.max(),
    }


def boundary(m):
    """Two probes ±0.001 voxel along each hull facet normal about the facet centroid."""
    from scipy.spatial import ConvexHull

    cal = m["calibration"]
    ctrl = np.asarray(cal["controls"])
    hull = ConvexHull(ctrl)
    centers = ctrl[hull.simplices].mean(axis=1)
    normal = hull.equations[:, :3]
    q = np.stack((centers - 0.001 * normal, centers + 0.001 * normal))
    n = q.shape[1]
    p = q.reshape(-1, 3)
    depth, gap, w = support(p, cal)
    inside = (depth >= 0) & (gap <= cal["gap"][1])
    keep = inside[:n] & ~inside[n:]
    ordinary = evaluate(p, m["methods"]["ordinary"])
    increment = evaluate(p, m["methods"]["periodic"]) - ordinary
    result = {"facets": n, "bracketed": int(keep.sum())}
    for tag, weight in [("hard", inside), ("guarded", w)]:
        displacement = (ordinary + weight[:, None] * increment) - p
        jump = np.linalg.norm((displacement[:n] - displacement[n:])[keep], axis=1)
        for label, percent in (("median", 50), ("p95", 95), ("max", 100)):
            result[f"{tag}_{label}_vox"] = float(np.percentile(jump, percent))
    return result


def run(out):
    rows = []
    for key, pair in json.loads((ROOT / "data/pairs.json").read_text()).items():
        model = get_map(pair["A"]["id"])
        raw = unpack(ROOT / "data/calibration" / (key + ".json.gz"))
        x = np.asarray(
            [s["xyz"] for s in raw["plan"]["sites"] if s["kind"] not in ("local", "broad")]
        )
        for method in dict.fromkeys(("guarded", model["selected"])):
            stats = derivatives(model, x, method)
            if method == "guarded" and "periodic" in model["methods"]:
                stats.update(boundary(model))
            rows.append(dict(scroll=pair["scroll"], method=method, **stats))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)
    print("Jacobian range", min(r["det_min"] for r in rows), max(r["det_max"] for r in rows))
    print(
        "Largest displacement jump across 0.002 voxels",
        {k: max(r[k] for r in rows if k in r) for k in ("hard_max_vox", "guarded_max_vox")},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
