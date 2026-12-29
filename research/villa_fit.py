"""Additional fit-only comparison with the point and deformation routines in Villa PR #2505."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from catalogue import ROOT
from fit import load_controls
from lock import unpack
from score import read_attempts, summary, write_csv

PINS = {
    "deformable": "3c6360bd97f85e4ccf3504fc0880ceee9613056a32b4469ed85b880a4bc87b4b",
    "point_fits": "533be7832f1c9c1fafca10816ce2ca96f7c0c1bfc8a5e97c0c9ca1c90aeb95a0",
    "transform_fit": "f6f386e2e73187c9d54d6630966ebe808bf6fb4108e334bee3053722435cae57",
}


def fit_only(key):
    for name, pin in PINS.items():
        path = ROOT / "vendor/villa" / (name + ".py")
        if hashlib.sha256(path.read_bytes()).hexdigest() != pin:
            raise ValueError("Changed upstream source " + name)
    from vendor.villa.deformable import fit_chosen_correction
    from vendor.villa.transform_fit import select_transform_from_points

    raw = unpack(ROOT / "data/calibration" / (key + ".json.gz"))
    a, c, *_ = load_controls(raw)
    test = [s for s in raw["plan"]["sites"] if s["kind"] not in ("local", "broad")]
    p = np.asarray([s["xyz"] for s in test])
    # The upstream session code does model selection in ZYX and deformation in XYZ.
    choice = select_transform_from_points(c[:, ::-1], a[:, ::-1])
    if choice is None or not choice.ok:
        raise ValueError(f"{key} did not pass the upstream fit checks")
    m = choice.matrix[:3][::-1][:, [2, 1, 0, 3]]
    affine = p @ m[:, :3].T + m[:, 3]
    correction = fit_chosen_correction(c, a, m)
    proposed = correction.apply(p) if correction is not None else affine
    assert np.isfinite(proposed).all()
    lam = correction.spline.lam if correction is not None else None
    print(key, len(a), choice.model, lam, flush=True)
    return key, choice.model, lam, [s["id"] for s in test], affine, proposed


def main(out, workers):
    root = ROOT / "data"
    pairs = json.loads((root / "pairs.json").read_text())
    pins = json.loads((root / "lock.json").read_text())
    rows = []
    scores = []
    with ProcessPoolExecutor(workers) as pool:
        # All correspondence fitting finishes before we access reference rows.
        predictions = list(pool.map(fit_only, pairs))
    for key, model, lam, ids, linear, proposed in predictions:
        pair = pairs[key]
        held = read_attempts(root, key, pair, pins[key])
        for tag, r, a, p in zip(ids, held, linear, proposed, strict=True):
            assert tag == r["id"]
            row = {
                "id": tag,
                "scroll": pair["scroll"],
                "kind": r["kind"],
                "model": model,
                "regularisation": lam,
            }
            for name, q in [("linear", a), ("villa", p)]:
                inside = bool((q >= 0).all() and (q <= np.asarray(pair["C"]["shape"]) - 1).all())
                ref = [r["ref_" + k] for k in "xyz"]
                e = float(np.linalg.norm(q - ref)) if inside and r["status"] == "ok" else None
                r[name + "_vox"] = row[name + "_vox"] = e
                r[name + "_available"] = row[name + "_available"] = int(inside)
                for k, v in zip("xyz", q, strict=True):
                    row[name + "_" + k] = float(v)
            rows.append(row)
        for mode in ("volume", "mesh"):
            group = [r for r in held if (r["kind"] == "mesh") == (mode == "mesh")]
            if not group:
                continue
            for name in ("linear", "villa"):
                result = summary(group, name)
                scores.append(
                    dict(
                        scroll=pair["scroll"],
                        subset=mode,
                        method=name,
                        model=model,
                        regularisation=lam if name == "villa" else None,
                        **result,
                    )
                )
    out.mkdir(exist_ok=True, parents=True)
    write_csv(out / "villa-attempts.csv", rows)
    write_csv(out / "villa.csv", scores)
    for name in ("linear", "villa"):
        for mode in ("volume", "mesh"):
            group = [
                s
                for s in scores
                if s["method"] == name
                and s["subset"] == mode
                and (mode == "mesh" or pairs[s["scroll"][5:]]["primary"])
            ]
            print(name, mode, sum(s["hits"] for s in group), "/", sum(s["attempts"] for s in group))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 9))
    args = parser.parse_args()
    main(args.out, args.workers)
