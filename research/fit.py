"""Calibration-only model selection. This module never opens the final reference rows."""

from __future__ import annotations

import itertools
import json
import time
from pathlib import Path

import numpy as np
from measure import tiles
from scipy.linalg import solve
from scipy.spatial import ConvexHull
from scipy.spatial.distance import cdist

from scanpair.reconstruction_model import evaluate, harmonics, support

ROOT = Path(__file__).resolve().parent
LAM = [0.001, 0.008, 0.04, 0.16, 0.64, 2.56, 10.24, 40.96]
ASPECT = [0.4, 1.0, 2.5]
MODES = ("linear", "unit", "mixed", "offset", "second")


def norms(x):
    return np.linalg.norm(x, axis=1)


def stats(e):
    return {
        "n": len(e),
        "median": float(np.median(e)),
        "p95": float(np.percentile(e, 95)),
        "worst": float(e.max()),
        "hits": int(np.sum(e <= 1.0)),
    }


def cost(e):
    return np.median(e) + 0.25 * np.quantile(e, 0.95)


def load_controls(raw):
    rows = {s["id"]: s for s in raw["plan"]["sites"] if s["kind"] in ("local", "broad")}
    known = {s["id"]: s["boxes"] for s in raw["pilots"]}
    if list(rows) != [r["id"] for r in raw["rows"]]:
        raise ValueError("Missing calibration attempts")
    x, y, unc, boxes, local = [], [], [], [], []
    for row in raw["rows"]:
        if row["status"] != "ok":
            continue
        site = rows[row["id"]]
        x.append(site["xyz"])
        y.append(row["reference"])
        unc.append(row["disagreement"])
        boxes.append([tiles(np.array(b)) for b in known.get(row["id"], site["boxes"])])
        local.append(site["kind"] == "local")
    return tuple(map(np.asarray, [x, y, unc, boxes, local]))


def folds(p, boxes, axis, inner=False):
    z = p[:, 2]
    phi = np.degrees(np.arctan2(p[:, 1] - axis[1], p[:, 0] - axis[0])) % 360
    out = []
    for layout in ("height", "angle"):
        if layout == "height":
            v = z
            edges = np.linspace(z.min() - 0.01, z.max() + 0.01, 5 if inner else 7)
            buffer = 128
        else:
            v = phi
            edges = np.arange(0, 361, 90 if inner else 45)
            buffer = 5
        for j, (lo, hi) in enumerate(itertools.pairwise(edges)):
            test = (v >= lo) & (v < hi)
            if not test.any():
                continue
            if layout == "height":
                train = (v < lo - buffer) | (v >= hi + buffer)
            else:
                train = (v - lo + buffer) % 360 >= hi - lo + 2 * buffer
            # Purge any training footprint within one native tile in either grid.
            held = boxes[test]
            candidates = boxes[train]
            for g in range(2):
                gaps = np.maximum(
                    held[:, None, g, 0] - candidates[None, :, g, 1],
                    candidates[None, :, g, 0] - held[:, None, g, 1],
                )
                invalid = (gaps.max(axis=2) < 64).any(axis=0)
                train[np.flatnonzero(train)[invalid]] = False
                candidates = candidates[~invalid]
            if train.sum() < 24:
                raise ValueError("Too few controls in buffered fold")
            out.append((layout, j, train, test))
    return out


def trend(x):
    return np.column_stack((np.ones(len(x)), x))


def scale(aspect):
    return np.array([4096.0, 4096.0, 4096.0 / aspect])


def fit(x, y, model, wave=None):
    """Solve a conditionally positive 3D distance kernel with an affine tail."""
    origin = x.mean(axis=0)
    spacing = scale(model["aspect"])
    u = (x - origin) / spacing
    base = trend(u)
    h = harmonics(x, wave)
    columns = np.column_stack((base, h))
    diff = y - x
    if model["lam"] is None:
        coef = np.linalg.lstsq(columns, diff, rcond=None)[0]
        knots = radial = []
    else:
        k = -cdist(u, u)
        k.flat[:: len(x) + 1] += model["lam"]
        m = columns.shape[1]
        system = np.block([[k, columns], [columns.T, np.zeros((m, m))]])
        sol = solve(system, np.vstack((diff, np.zeros((m, 3)))), assume_a="sym")
        knots = u.tolist()
        radial = sol[:-m].tolist()
        coef = sol[-m:]
    return dict(
        origin=origin.tolist(),
        scale=spacing.tolist(),
        knots=knots,
        radial=radial,
        linear=coef[:4].tolist(),
        wave=wave,
        effects=coef[4:].tolist(),
        **model,
    )


def ordinary(x, y, boxes, axis):
    """Tune smoothing and Z scale using buffered inner folds on the current training set."""
    configs = [{"lam": None, "aspect": 1.0}] + [
        {"lam": r, "aspect": f} for f in ASPECT for r in LAM
    ]
    losses = {"height": [[] for _ in configs], "angle": [[] for _ in configs]}
    for tag, _, tr, te in folds(x, boxes, axis, inner=True):
        u = (x - x[tr].mean(axis=0)) / 4096.0
        lin = trend(u[tr])
        pinv = np.linalg.pinv(lin)
        diff = y[tr] - x[tr]
        truth = y[te] - x[te]
        hat = trend(u[te]) @ pinv
        base = hat @ diff - truth
        losses[tag][0].append(norms(base))
        z = np.linalg.qr(lin, mode="complete")[0][:, 4:]
        coeff = z.T @ diff
        i = 1
        for f in ASPECT:
            v = u * np.array([1, 1, f])
            k = -cdist(v[tr], v[tr])
            w, a = np.linalg.eigh(z.T @ k @ z)
            proj = (-cdist(v[te], v[tr]) - hat @ k) @ z @ a
            rhs = a.T @ coeff
            for lam in LAM:
                losses[tag][i].append(norms(base + proj @ (rhs / (w[:, None] + lam))))
                i += 1
    risk = np.mean(
        [[cost(np.concatenate(batch)) for batch in by_model] for by_model in losses.values()],
        axis=0,
    )
    return configs[np.argmin(risk)], configs[1 + np.argmin(risk[1:])]


def wave_search(x, y, axis, radius):
    """Estimate a rotating mode using only the current training controls.

    Search both handednesses with a radially weighted periodogram, then
    refine axis, basis size and pitch by a penalized residual criterion.
    """
    center = x.mean(axis=0)
    u = trend((x - center) / 4096)
    z = x[:, 2] - center[2]
    d = y - x
    err = d - u @ np.linalg.lstsq(u, d, rcond=None)[0]
    xy = (x[:, :2] - axis) / radius
    r = np.sqrt(np.sum(xy**2, axis=1) + 0.1**2)
    periods = np.arange(700.0, 1501.0, 5.0)
    phases = np.exp(2j * np.pi * z[:, None] / periods)
    choices = []
    for hand in (-1, 1):
        factor = xy[:, 0] + 1j * hand * xy[:, 1]
        for fx in (factor, factor / r):
            proj = phases.T @ (fx[:, None] * err)
            power = (np.abs(proj) ** 2).sum(1) / (abs(fx) ** 2).sum()
            j = int(np.argmax(power))
            choices.append((float(power[j]), hand, periods[j]))
    _, hand, period = max(choices)

    def make(p, loc, mode):
        return {
            "axis": loc.tolist(),
            "hand": hand,
            "period": float(p),
            "radius": float(radius),
            "z0": float(center[2]),
            "mode": mode,
        }

    def bic(w):
        m = np.column_stack((u, harmonics(x, w)))
        res = d - m @ np.linalg.lstsq(m, d, rcond=None)[0]
        return float(
            d.size * np.log((res * res).mean() + 1.0e-16) + 3 * m.shape[1] * np.log(d.size)
        )

    grid = np.array([(i, j) for i in (-0.07, 0, 0.07) for j in (-0.07, 0, 0.07)]) * radius
    initial = [make(period, axis + delta, mode) for delta in grid for mode in MODES]
    win = min(initial, key=bic)
    fine = [
        make(p, np.array(win["axis"]), win["mode"])
        for p in np.arange(max(700, period - 7), min(1500, period + 7) + 0.1, 0.5)
    ]
    return min(fine, key=bic)


def domain(x):
    return {
        "planes": ConvexHull(x).equations.tolist(),
        "controls": x.tolist(),
        "width": 160.0,
        "gap": [1100.0, 1900.0],
    }


def wrong(w):
    return dict(w, period=w["period"] * (1.23 if w["period"] < 1200 else 0.77))


def compare(x, y, boxes, axis, radius, pitch, unc):
    """Evaluate the full tuning procedure on buffered outer folds."""
    results = []
    summary = {}
    names = ("ordinary", "affine", "spline", "wave", "opposite", "wrong", "taper")
    scores = {k: {n: np.full(len(x), np.nan) for n in names} for k in ("height", "angle")}
    for layout, j, tr, te in folds(x, boxes, axis):
        train, target = x[tr], y[tr]
        m, spline = ordinary(train, target, boxes[tr], axis)
        w = wave_search(train, target, axis, radius)

        def pred(config, rule=None, *, te=te, train=train, target=target):
            return evaluate(x[te], fit(train, target, config, rule))

        base = pred(m)
        wave = pred(m, w)
        _, _, weight = support(x[te], domain(train))
        q = {
            "ordinary": base,
            "affine": pred({"lam": None, "aspect": 1.0}),
            "spline": pred(spline),
            "wave": wave,
            "opposite": pred(m, dict(w, hand=-w["hand"])),
            "wrong": pred(m, wrong(w)),
            "taper": base + (wave - base) * weight[:, None],
        }
        errors = {k: norms(z - y[te]) for k, z in q.items()}
        for name, e in errors.items():
            scores[layout][name][te] = e
        results.append(
            {
                "layout": layout,
                "fold": j,
                "train": int(tr.sum()),
                "config": m,
                "period": w["period"],
                "hand": w["hand"],
                "held": np.flatnonzero(te).tolist(),
                "errors": {k: stats(e) for k, e in errors.items()},
            }
        )
    failures = []
    for layout, rows in scores.items():
        assert all(np.isfinite(e).all() for e in rows.values())
        report = {k: stats(e) for k, e in rows.items()}
        a, b = report["ordinary"], report["wave"]
        gain = a["median"] - b["median"]
        fs = [r["errors"] for r in results if r["layout"] == layout]
        wins = sum(r["wave"]["median"] < r["ordinary"]["median"] for r in fs)

        def flag(test, reason, layout=layout):
            if not test:
                failures.append(layout + " " + reason)

        flag(gain >= 0.10 * a["median"], "relative gain")
        flag(gain * pitch > max(0.05, unc) * pitch, "absolute gain")
        flag((b["p95"] - a["p95"]) * pitch <= 0.10 * pitch, "tail")
        flag(wins > len(fs) / 2, "fold consistency")
        summary[layout] = {
            "scores": report,
            "winning_folds": wins,
            "total_folds": len(fs),
            "median_gain_um": gain * pitch,
            "p95_change_um": (b["p95"] - a["p95"]) * pitch,
        }
    return summary, results, failures


def select(x, y, unc, boxes, pair):
    pitch = pair["pitch"]
    axis = np.array(pair["A"]["shape"][:2]) / 2
    radius = axis.mean() / 2
    cfg, spl = ordinary(x, y, boxes, axis)
    w = wave_search(x, y, axis, radius)
    phi = np.arctan2(x[:, 1] - axis[1], x[:, 0] - axis[0])
    sectors = np.bincount(((np.degrees(phi) % 360) // 45).astype(int), minlength=8)
    turns = np.ptp(x[:, 2]) / w["period"]
    n_z = len(np.unique(x[:, 2]))
    uncertainty = max(float(np.median(unc)), 0.011565)
    summary, folds_, failures = compare(x, y, boxes, axis, radius, pitch, uncertainty)
    missing = []
    if len(x) < 100:
        missing.append("controls")
    if n_z < 18:
        missing.append("heights")
    if turns < 6:
        missing.append("turns")
    if sum(sectors >= 6) < 6:
        missing.append("sectors")
    decision = "insufficient" if missing else "ordinary" if failures else "periodic"
    info = {
        "accepted": len(x),
        "distinct_z": n_z,
        "sectors": sectors.tolist(),
        "turns": float(turns),
        "median_filter_vox": float(np.median(unc)),
        "uncertainty_um": uncertainty * pitch,
        "selected": decision,
        "missing": missing,
        "failures": failures,
        "ordinary": cfg,
        "spline": spl,
        "wave": w,
        "cv": summary,
        "folds": folds_,
    }
    return info


if __name__ == "__main__":
    import sys

    key = sys.argv[1]
    data = json.loads(Path(sys.argv[2]).read_text())
    p = json.loads((ROOT / "data/pairs.json").read_text())[key]
    x, y, u, b, local = load_controls(data)
    now = time.time()
    info = select(x, y, u, b, p)
    print(key, len(x), info["ordinary"], info["wave"], info["selected"], info["failures"])
    for layout, v in info["cv"].items():
        print(
            layout,
            [
                (k, round(r["median"], 3), round(r["p95"], 3), r["hits"])
                for k, r in v["scores"].items()
            ],
        )
    print("runtime", time.time() - now)
