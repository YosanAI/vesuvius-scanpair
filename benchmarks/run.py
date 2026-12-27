"""Replay the frozen PHerc1447 measurements, optionally checking native public data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from metrics import (
    QUERY,
    ROOT,
    evaluate,
    positions,
    records,
    spacing,
    summarize_positions,
    summarize_windows,
)
from public import Public, require

from scanpair import A, B, points
from scanpair.field import Map, fit
from scanpair.transforms import METHODS, _Reconstruction, catalog, direct, forward
from scanpair.volumes import PITCH


def refit(controls, rows):
    """Repeat all fits except the independent C→A calibration, which stays fixed."""
    p, q = controls["xyz"], controls["target"]
    target = controls["seeds"] + controls["offsets"] @ controls["pose"][:, :3].T
    require(np.max(abs(q - target)) < 1e-8, "Control observations differ")
    x = np.array([r["xyz"] for r in rows])
    c = _Reconstruction()
    linear = np.linalg.lstsq(np.column_stack([p, np.ones(len(p))]), q, rcond=None)[0]

    def between(x):
        return np.column_stack([x, np.ones(len(x))]) @ linear

    plain = Map(fit(p, q, 0.01))
    field = Map(fit(p, q, 0.03, 1053.445349415101))
    via = Map(fit(c.inverse(p), q, 0.01))
    inputs = np.vstack([p, x])
    diff = {}
    for key, res in zip(
        METHODS,
        [field(inputs), between(inputs), plain(inputs), via(c.inverse(inputs))],
        strict=True,
    ):
        diff[key] = float(np.max(np.abs(res - forward(inputs, key))))
        require(diff[key] < 1e-6, f"{key} refit disagrees")
    y, z = points(x)
    reverse, _ = points(y, B, A)
    jac = direct().jacobian(x)
    det = np.linalg.det(jac)
    singular = np.linalg.svd(jac, compute_uv=False)
    require(
        (det > 0).all() and np.max(abs(reverse - x)) < 1e-6 and z.all(),
        "Map direction or inversion",
    )
    return {
        "controls": len(p),
        "refit_max_abs_component": diff,
        "max_cycle_component": float(np.max(abs(reverse - x))),
        "pitch_ratio": PITCH[A] / PITCH[B],
        "sampled_singular_range": [float(singular.min()), float(singular.max())],
        "sampled_determinant_range": [float(det.min()), float(det.max())],
    }


def uncertainty(sites, mats):
    # Resample whole segments. The 28 layers are dependent.
    seg = np.array([s["segment"] for s in sites])
    keys = np.unique(seg)
    texture = mats[:, :, 0, QUERY, QUERY].mean(axis=2)
    draws = np.random.default_rng(131).integers(0, len(keys), size=(20000, len(keys)))
    out = {}
    for i, name in enumerate(METHODS[1:], 1):
        gain = texture[:, 0] - texture[:, i]
        d = np.array([gain[seg == k].mean() for k in keys])
        boot = d[draws].mean(axis=1)
        loo = (d.sum() - d) / (len(d) - 1)
        out[name] = {
            "segment_mean_gain": dict(zip(keys, d.tolist(), strict=True)),
            "descriptive_interval": np.percentile(boot, [2.5, 97.5]).tolist(),
            "leave_one_segment_out": dict(zip(keys, loo.tolist(), strict=True)),
            "leave_one_segment_out_range": [float(loo.min()), float(loo.max())],
        }
    return out


def sensitivity(sites, mats):
    # Deliberately use per-window totals here since exclusions unbalance groups.
    bounds = np.array([[s["A_box"], s["B_box"]] for s in sites])
    with np.load(ROOT / "footprints.npz", allow_pickle=False) as f:
        prior = f["coarse"]
        hit = (
            (
                (bounds[:, None, :, 0] < prior[None, :, :, 1])
                & (bounds[:, None, :, 1] > prior[None, :, :, 0])
            )
            .all(-1)
            .any(axis=(1, 2))
        )
    warning = np.array([s["trace_warning"] for s in sites])
    results = {}
    for name, exclude in [("coarse", hit), ("w058", warning), ("both", hit | warning)]:
        result = {key: evaluate(mats[~exclude, j, 0]) for j, key in enumerate(METHODS)}
        results[name] = {
            "omitted": [s["id"] for s, e in zip(sites, exclude, strict=True) if e],
            "queries": int(np.sum(~exclude) * len(QUERY)),
            "methods": result,
        }
    return results


def prespecified(summary):
    d = summary["methods"]["direct"]
    rates = [d[v] for v in ("forward", "reverse")]
    n = summary["queries"]
    comparisons = summary["direct_vs"]
    planned = sum(
        row["selected"] for row in json.loads((ROOT / "selection.json").read_text()).values()
    )
    scope = (
        summary["windows"] >= 32
        and summary["segments"] >= 13
        and summary["windows"] >= 0.8 * planned
        and summary["windows"] == planned
    )
    # Both the archived mean criterion and the stricter per-window reading
    # of the original lateral threshold are reported.
    lateral = summary["eligible_lateral_windows"] >= 24 and d["lateral_gain"] >= 0.20
    return {
        "scope": scope,
        "planned": planned,
        "depth": scope
        and lateral
        and summary["within_one_stable_segments"] >= 0.8 * summary["segments"]
        and all(
            r["exact"] / n >= 0.75
            and r["within_one"] / n >= 0.95
            and r["mean_neighbor_margin"] >= 0.02
            and r["mean_reverse_depth_margin"] >= 0.10
            for r in rates
        ),
        "lateral": lateral,
        "lateral_per_window": summary["direct_lateral_above_threshold"] >= 24,
        "texture": {
            key: scope
            and comparisons[key]["texture_gain"] >= threshold
            and comparisons[key]["segments"]["win"] >= 0.60 * summary["segments"]
            for key, threshold in {"affine": 0.15, "spline": 0.012, "composed": 0.005}.items()
        },
    }


def public_positions(public, rows, pose, select):
    subset = rows if select is None else [r for r in rows if r["id"] in select]
    require(subset and (select is None or len(subset) == len(set(select))), "Unknown position")
    fresh = []
    for r in subset:
        f = public.position(r, pose)
        require(f["status"] == r["status"], f"Local match gate differs at {r['id']}")
        fresh.append(f)
        print(f"Position {r['id']:03d}  {f['status']}", flush=True)
    if not any(f["status"] == "ok" for f in fresh):
        return {"checked": len(fresh), "accepted": 0}
    d, valid = positions(fresh, pose)
    ref, _ = positions(subset, pose)
    delta = float(abs(ref - d).max())
    require(delta < 1e-4 and np.array_equal(d > 1, ref > 1), "Local discrepancy changed")
    return dict(max_distance_change=delta, **summarize_positions(fresh, d, valid))


def run(args):
    rows = records("positions")
    sites = records("windows")
    with (
        np.load(ROOT / "controls.npz", allow_pickle=False) as c,
        np.load(ROOT / "scores.npz", allow_pickle=False) as z,
    ):
        m = z["matrices"]
        d, v = positions(rows, c["pose"])
        out = {
            "registration": refit(c, rows),
            "positions": summarize_positions(rows, d, v),
            "windows": summarize_windows(sites, m, z["coverage"], z["lateral"]),
            "footprints": spacing(rows, sites, c["xyz"]),
            "sensitivity": sensitivity(sites, m),
            "uncertainty": uncertainty(sites, m),
        }
        out["checks"] = prespecified(out["windows"])
        if args.public or args.cached:
            p = Public(args.cache, workers=args.workers, offline=bool(args.cached))
            source = "local_inputs" if args.cached else "verified_inputs"
            out[source] = {}
            if (
                args.public == "grids"
                or args.cached == "grids"
                or "all" in (args.public, args.cached)
            ):
                out[source]["grids"] = p.verify_grids(catalog()["segments"])
            if (args.public or args.cached) in ("positions", "all"):
                out[source]["positions"] = public_positions(p, rows, c["pose"], args.position)
            if (args.public or args.cached) in ("windows", "all"):
                require(set(args.window or []) <= {s["id"] for s in sites}, "Unknown window")
                out[source]["windows"] = p.verify_windows(sites, z, args.window)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group()
    for key in ("public", "cached"):
        src.add_argument(
            "--" + key,
            choices=("grids", "positions", "windows", "all"),
            help="check raw inputs (public fills missing cache entries, cached is offline)",
        )
    p.add_argument("--cache", type=Path, default=ROOT.parent / "cache")
    p.add_argument("--window", action="append", help="select a window ID for raw verification")
    p.add_argument(
        "--position", action="append", type=int, help="select a position ID for raw verification"
    )
    p.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    p.add_argument("--json", type=Path, help="write detailed results to a new file")
    args = p.parse_args()
    if (args.position and (args.public or args.cached) not in ("positions", "all")) or (
        args.window and (args.public or args.cached) not in ("windows", "all")
    ):
        p.error("Choose the matching --public or --cached group to request raw inputs")
    results = run(args)
    pos, win = results["positions"], results["windows"]
    print("Offline replay of local offsets and score matrices")
    print("Method        >1 B voxel   Median     A→B     B→A    Texture")
    for key in METHODS:
        a = pos["methods"][key]
        b = win["methods"][key]
        print(
            f"{key:<12} {a['above_one']:>8}/{a['n']}  {a['median']:>7.4f}  "
            f"{b['forward']['exact']:>6}  {b['reverse']['exact']:>6}   {b['texture']:>8.5f}"
        )
    print(
        f"{win['queries']:,} queries in {win['windows']} windows on {win['segments']} traces. {len(records('positions')) - pos['status']['ok']} local matches rejected."
    )
    for key, r in win["direct_vs"].items():
        print(
            f"Direct vs {key}: Δr {r['texture_gain']:+.5f}, "
            f"{r['windows']['win']} wins, {r['windows']['loss']} losses, {r['windows']['tie']} ties"
        )
    print("Two surface windows overlap coarse search footprints. See --json for exclusions.")
    for name in ["local_inputs", "verified_inputs"]:
        if name in results:
            print(name, json.dumps(results[name], indent=2))
    if args.json:
        with args.json.open("x") as f:
            json.dump(results, f, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
