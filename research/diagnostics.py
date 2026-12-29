"""Disaggregate coverage, precision and gate decisions without choosing any new models."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from catalogue import ROOT
from comparisons import load
from lock import unpack
from score import write_csv


def calibration(pairs):
    for key, pair in pairs.items():
        row = json.loads((ROOT / "data/selection" / f"{key}.json").read_text())
        raw = unpack(ROOT / "data/calibration" / f"{key}.json.gz")
        plan = raw["plan"]
        sites = [s for s in plan["sites"] if s["kind"] in ("broad", "local")]
        assert len(sites) == len(raw["rows"])
        n_local = sum(
            s["kind"] == "local" and r["status"] == "ok"
            for s, r in zip(sites, raw["rows"], strict=True)
        )
        # Upper bound on every native tile, including longer pilot windows.
        lim = pair["A"]["shape"][2] * 2 / 3
        high = [
            max((s["boxes"][i][1][2] + 63) // 64 * 64 for s in sites + raw["pilots"])
            for i in [0, 1]
        ]
        c_limit = lim + np.polyval(plan["seed"], lim)
        assert high[0] < lim and high[1] < c_limit - 80
        for layout, validation in row["cv"].items():
            s = validation["scores"]
            periods = [f["period"] for f in row["folds"] if f["layout"] == layout]
            hands = [f["hand"] for f in row["folds"] if f["layout"] == layout]
            assert len(hands) == validation["total_folds"]
            yield {
                "scroll": pair["scroll"],
                "layout": layout,
                "pitch_um": pair["pitch"],
                "attempts": len(sites),
                "accepted": row["accepted"],
                "local_accepted": n_local,
                "heights": row["distinct_z"],
                "sectors_min": min(row["sectors"]),
                "turns": row["turns"],
                "a_tile_end": high[0],
                "a_third_start": lim,
                "c_tile_end": high[1],
                "c_third_estimate": c_limit,
                "candidate_period": row["wave"]["period"],
                "candidate_hand": row["wave"]["hand"],
                "fold_period_min": min(periods),
                "fold_period_max": max(periods),
                "same_hand_folds": hands.count(row["wave"]["hand"]),
                "median_filter_vox": row["median_filter_vox"],
                "uncertainty_um": row["uncertainty_um"],
                "ordinary_median_um": s["ordinary"]["median"] * pair["pitch"],
                "wave_median_um": s["wave"]["median"] * pair["pitch"],
                "median_gain_pct": 100 * (1 - s["wave"]["median"] / s["ordinary"]["median"]),
                "median_gain_um": validation["median_gain_um"],
                "p95_change_um": validation["p95_change_um"],
                "winning_folds": validation["winning_folds"],
                "total_folds": validation["total_folds"],
                "gate": row["selected"],
                "reasons": " / ".join(row["missing"] + row["failures"]),
            }


def summarize(rows, cohort, support, model):
    v = np.array([float(r[model] or "inf") for r in rows])
    base = np.array([float(r["extended"] or "inf") for r in rows])
    um = v * np.array([float(r["pitch_um"]) for r in rows])
    ref = np.array([r["status"] == "ok" for r in rows])
    assert np.array_equal(np.isfinite(v), ref)
    assert np.array_equal(np.isfinite(base), ref)
    worst_id = rows[np.where(ref, um, -1).argmax()]["id"]
    increase = np.where(ref, v, 0) - np.where(ref, base, 0)
    loss = np.where(ref, increase, -np.inf).argmax()
    return {
        "cohort": cohort,
        "support": support,
        "model": model,
        "attempts": len(rows),
        "refs": int(ref.sum()),
        "hits_half": int((v <= 0.5).sum()),
        "hits": int((v <= 1).sum()),
        "hits_8um": int((um <= 8).sum()),
        "over_two": int((ref & (v > 2)).sum()),
        "median_um": np.median(um[ref]),
        "p95_um": np.quantile(um[ref], 0.95),
        "worst_um": um[ref].max(),
        "worst_id": worst_id,
        "gain_vs_extended": int(((v <= 1) & (base > 1)).sum()),
        "loss_vs_extended": int(((v > 1) & (base <= 1)).sum()),
        "largest_change_vox": increase[loss],
        "change_id": rows[loss]["id"] if increase[loss] > 0 else "",
    }


def run(src, out):
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    groups = defaultdict(list)
    choices = {(r["scroll"], r["subset"]): r for r in load(src / "per-scroll.csv")}
    headline = json.loads((src / "comparisons.json").read_text())
    for r, v in zip(load(src / "attempts.csv"), load(src / "villa-attempts.csv"), strict=True):
        assert r["id"] == v["id"]
        subset = "mesh" if r["kind"] == "mesh" else "volume"
        sel = choices[r["scroll"], subset]
        r.update(v)
        for label in ("standard", "extended", "prior", "default", "ordinary", "policy"):
            tag = sel["shipped"] if label == "default" else sel.get(label + "_fit", label)
            r[label] = r[tag + "_vox"]
        groups[sel["cohort"] + "_" + subset].append(r)
        if subset == "mesh":
            groups["all_mesh"].append(r)
    values = []
    for key, rows in groups.items():
        for support, g in [
            ("all", rows),
            ("supported", [r for r in rows if r["interior"] == "True"]),
            ("outside", [r for r in rows if r["interior"] != "True"]),
        ]:
            expected = headline[key] if support == "all" else headline[key]["common"][support]
            for m in ("ordinary", "standard", "extended", "prior", "policy", "default"):
                result = summarize(g, key, support, m)
                assert result["hits"] == expected[m]
                values.append(result)
    out.mkdir(exist_ok=True, parents=True)
    write_csv(out / "tolerances.csv", values)
    write_csv(out / "gates.csv", list(calibration(pairs)))
    print("Checked gate decisions, tile extents and error distributions for each comparison.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=ROOT / "results")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.source, a.out)
