"""Replay Ryan Campbell's published alternating-height affine test using his frozen matrices."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from catalogue import CAMPBELL, PRIMARY, ROOT, cached

PIN = "e77b990e261f8105adbf8a997ded98beabed18c550ec0e839cf0e48b6431bd1a"


def replay(path, out):
    wide = json.loads(cached(path, CAMPBELL + "scripts/tf/wide.json", PIN))
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    results = []
    for key in PRIMARY:
        name = "PHerc" + key
        rec = wide[name]
        proposals, raw, accepted = rec["n"]
        rows = np.asarray(rec["rows"])
        good = rows[(rows[:, 7] > 0.60) & (rows[:, 8] == 0)]
        assert proposals == 64 and len(rows) == raw and len(good) == accepted
        test = good[good[:, 0] % 2 == 1]
        assert len(test) == rec["n_test"]
        old, new = test[:, 1:4], test[:, 4:7]  # ZYX voxel centres
        pred = np.column_stack([new, np.ones(len(test))]) @ np.asarray(rec["M_fit"])
        err = np.linalg.norm(pred - old, axis=1)
        stats = np.percentile(err, [50, 95, 100])
        np.testing.assert_allclose(
            stats, [rec["test_med"], rec["test_p95"], rec["test_max"]], atol=1e-11, rtol=0
        )
        # The public *all-height* C→A fit and the portable A→C inverse must compose.
        all_matrix = np.asarray(rec["M_all"]).T[::-1][:, [2, 1, 0, 3]]
        inverse = np.asarray(pairs[key]["campbell"]["matrix"])
        compose = np.vstack((inverse, [0, 0, 0, 1])) @ np.vstack((all_matrix, [0, 0, 0, 1]))
        np.testing.assert_allclose(compose, np.eye(4), atol=1e-9, rtol=0)
        results.append(
            {
                "scroll": name,
                "proposals": proposals,
                "returned": raw,
                "accepted": accepted,
                "held_odd": len(err),
                "median_A": stats[0],
                "p95_A": stats[1],
                "max_A": stats[2],
                "hits_odd": int((err <= 1).sum()),
                "total_original_tested": rec["n_test"],
            }
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    print(
        "Campbell C to A, no refit",
        {
            k: sum(r[k] for r in results)
            for k in ("proposals", "returned", "accepted", "held_odd", "hits_odd")
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", type=Path, default=ROOT / "data/campbell/wide.json")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    replay(args.wide, args.out)
