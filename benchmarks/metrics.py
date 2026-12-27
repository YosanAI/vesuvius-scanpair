"""Independent scoring of surface stacks, native positions and overlap."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

from scanpair.transforms import METHODS, forward

ROOT = Path(__file__).resolve().parent
QUERY = np.delete(np.arange(31), [11, 15, 19])
EXTRA = np.array([11, 15, 19])


def records(name):
    return [json.loads(x) for x in (ROOT / (name + ".jsonl")).read_text().splitlines()]


def standardize(rows):
    """Unit vectors give Pearson correlations by a single dot product."""
    x = rows.astype("f8")
    x -= x.mean(axis=1, keepdims=True)
    norm = np.linalg.norm(x, axis=1, keepdims=True)
    if not (norm > 0).all():
        raise ValueError("Undefined correlation for a flat layer")
    return x / norm


def bandpass(image):
    layers = image.astype(float)
    return ndi.gaussian_filter(layers, (0.7, 0.7), axes=(1, 2), radius=3) - ndi.gaussian_filter(
        layers, (3.5, 3.5), axes=(1, 2), radius=14
    )


def guard(stacks, seen):
    """Require full support on all 155 images and the filter footprint."""
    common = seen & (stacks > 0).all(axis=(0, 1))
    interior = ndi.minimum_filter(common.astype("u1"), size=29, mode="constant", cval=0).astype(
        bool
    )
    return common, interior


def score(stacks, seen):
    if stacks.shape != (5, 31, 128, 128) or stacks.dtype != np.uint8 or seen.shape != (128, 128):
        raise ValueError("Expected five stacks and their source object presence")
    common, mask = guard(stacks, seen.astype(bool))
    if mask.sum() < 4096:
        raise ValueError("Insufficient shared interior")
    # Both endpoints of the displaced control must pass the same guard.
    y, x = np.where(mask[:, :-20] & mask[:, 20:])
    if len(x) < 1024:
        raise ValueError("Insufficient lateral control")
    filtered = [bandpass(z) for z in stacks]
    mats = np.empty((4, 2, 31, 31), float)
    for mode, images in enumerate((filtered, stacks)):
        a = standardize(images[0][:, mask])
        for m, b in enumerate(images[1:]):
            mats[m, mode] = a @ standardize(b[:, mask]).T
    a = standardize(filtered[0][QUERY][:, y, x + 20])
    lateral = []
    for b in filtered[1:]:
        sample = b[QUERY]
        own = standardize(sample[:, y, x + 20])
        shifted = standardize(sample[:, y, x])
        lateral.append(float(np.sum(a * (own - shifted), axis=1).mean()))
    return mats, [int(common.sum()), int(mask.sum()), len(x)], lateral


def depth_hits(matrices, q=QUERY):
    """Rows query columns. An equal-best tie is never counted as a hit."""
    results = matrices[:, q, :]
    indices = results.argmax(axis=2)
    unique = (results == results.max(axis=2, keepdims=True)).sum(axis=2) == 1
    distances = np.abs(indices - q)
    return (distances == 0) & unique, (distances <= 1) & unique, ~unique


def evaluate(mats, query=QUERY):
    row = np.arange(len(mats))[:, None]
    diag = mats[row, query, query]
    out = {"texture": float(diag.mean())}
    for name, m in [("forward", mats), ("reverse", mats.transpose(0, 2, 1))]:
        exact, near, ties = depth_hits(m, query)
        neighbors = np.maximum(
            m[row, query, np.maximum(query - 1, 0)], m[row, query, np.minimum(query + 1, 30)]
        )
        # At the two endpoints only one adjacent layer exists.
        for edge in [0, 30]:
            neighbors[:, query == edge] = m[:, edge, 1 if edge == 0 else 29, None]
        use = query[query != 15]
        out[name] = {
            "exact": int(exact.sum()),
            "within_one": int(near.sum()),
            "ties": int(ties.sum()),
            "mean_neighbor_margin": float(np.mean(diag - neighbors)),
            "mean_reverse_depth_margin": float(np.mean(m[row, use, use] - m[row, use, 30 - use])),
        }
    return out


def signs(delta):
    return {
        "win": int((delta > 0).sum()),
        "loss": int((delta < 0).sum()),
        "tie": int((delta == 0).sum()),
    }


def summarize_windows(sites, mats, coverage, shift):
    counts = Counter(s["segment"] for s in sites)
    if len(set(counts.values())) != 1:
        raise ValueError("Unbalanced groups")
    seg = np.array([s["segment"] for s in sites])
    mean = mats[:, :, 0, QUERY, QUERY].mean(axis=-1)
    comparisons = {}
    for j, method in enumerate(METHODS[1:], 1):
        gain = mean[:, 0] - mean[:, j]
        groups = np.array([gain[seg == k].mean() for k in counts])
        hit = depth_hits(mats[:, 0, 0])[0].astype(int) - depth_hits(mats[:, j, 0])[0].astype(int)
        comparisons[method] = {
            "texture_gain": float(groups.mean()),
            "windows": signs(gain),
            "segments": signs(groups),
            "exact_query_changes": signs(hit),
            "exact_window_changes": signs(hit.sum(axis=1)),
            "best": sites[gain.argmax()]["id"],
            "worst": sites[gain.argmin()]["id"],
        }
    direct = mats[:, 0, 0]
    near_ab = depth_hits(direct)[1]
    near_ba = depth_hits(direct.transpose(0, 2, 1))[1]
    stable = sum(
        min(near_ab[seg == key].mean(), near_ba[seg == key].mean()) >= 0.9 for key in counts
    )
    eligible = coverage[:, 2] >= 1024
    return {
        "within_one_stable_segments": int(stable),
        "eligible_lateral_windows": int(eligible.sum()),
        "direct_lateral_above_threshold": int((eligible & (shift[:, 0] >= 0.20)).sum()),
        "windows": len(sites),
        "segments": len(counts),
        "queries": len(sites) * len(QUERY),
        "all_layers": int(coverage[:, 0].sum()),
        "guarded": int(coverage[:, 1].sum()),
        "methods": {
            key: dict(
                **evaluate(mats[:, j, 0]),
                lateral_gain=float(shift[:, j].mean()),
                unfiltered=evaluate(mats[:, j, 1]),
                separate_three=evaluate(mats[:, j, 0], EXTRA),
            )
            for j, key in enumerate(METHODS)
        },
        "direct_vs": comparisons,
    }


def positions(rows, pose):
    """Build local targets from the two-way offset, without saved method errors."""
    xyz = np.array([r["xyz"] for r in rows])
    valid = np.array([r["status"] == "ok" for r in rows])
    target = np.array([r["seed"] for r in rows])[valid]
    offsets = np.array([r["offset"] for r in rows if r["status"] == "ok"])
    target = target + offsets @ pose[:, :3].T
    pred = np.stack([forward(xyz[valid], key) for key in METHODS])
    return np.linalg.norm(pred - target, axis=2), valid


def summarize_positions(rows, distances, valid):
    block = np.array([int(r["id"]) // 128 for r in rows])[valid]

    def summary(d):
        return {
            "n": len(d),
            "median": float(np.median(d)),
            "p95": float(np.percentile(d, 95)),
            "maximum": float(d.max()),
            "above_one": int(np.sum(d > 1)),
        }

    return {
        "status": dict(Counter(r["status"] for r in rows)),
        "methods": {
            method: dict(**summary(d), blocks=[summary(d[block == j]) for j in np.unique(block)])
            for method, d in zip(METHODS, distances, strict=True)
        },
        "direct_vs": {
            key: signs(d - distances[0]) for key, d in zip(METHODS[1:], distances[1:], strict=True)
        },
    }


def overlap(x, y=None):
    """Pair count for axis-aligned half-open boxes. Face contact is allowed."""
    a = np.array(x)
    b = np.array(x if y is None else y)
    hits = ((a[:, None, 0] < b[None, :, 1]) & (b[None, :, 0] < a[:, None, 1])).all(axis=2)
    if y is None:
        hits = np.triu(hits, 1)
    return {"pairs": int(hits.sum()), "sites": int(hits.any(axis=1).sum())}


def spacing(points, sites, controls):
    p = np.array([r["boxes"] for r in points])
    windows = np.array([[r["A_box"], r["B_box"]] for r in sites])
    out = {}
    with np.load(ROOT / "footprints.npz", allow_pickle=False) as info:
        for j, scan in enumerate(("A", "B")):
            t = p[:, j]
            w = windows[:, j]
            result = {
                "position_pairs": overlap(t),
                "window_pairs": overlap(w),
                "windows_vs_positions": overlap(w, t),
            }
            for group in ("native", "coarse"):
                blocks = info[group][:, j]
                fit = blocks[info[group + "_fit"]]
                for name, a in (("positions", t), ("windows", w)):
                    result[name + "_vs_" + group] = overlap(a, blocks)
                    result[name + "_vs_" + group + "_accepted"] = overlap(a, fit)
            out[scan] = result
        prior = info["prior_uv"]
        gaps = []
        for r in sites:
            xywh = prior[prior[:, 0] == int(r["segment"]), 1:]
            u, v = np.split(xywh, 2, axis=1)
            x, d = np.split(np.asarray(r["box"]), 2)
            if len(u):
                gaps.append(np.max(np.maximum(u - x - d, x - u - v), axis=1).min())
    lower, upper = windows[:, 0].transpose(1, 0, 2)
    gap = np.maximum(lower[:, None] - controls, controls - upper[:, None]).max(2)
    out["min_window_to_control_xyz"] = float(gap.min())
    out["min_window_to_previous_uv"] = int(min(gaps))
    return out
