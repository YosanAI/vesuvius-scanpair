"""Model-blind local translation estimates in native CT. All reported vectors are XYZ."""

import numpy as np
from scipy import ndimage as ndi
from scipy.signal import correlate


def band(x, narrow=0.82, wide=3.8):
    x = x.astype("f4")
    return ndi.gaussian_filter(x, narrow) - ndi.gaussian_filter(x, wide)


def peak(kernel, field, minimum=0.5, margin=0.025):
    """Zero-mean normalized linear correlation at each integer offset."""
    n = kernel.shape[0]
    assert kernel.shape == (n, n, n) and n % 2 == 0
    kernel = kernel.astype(float)
    kernel -= kernel.mean()
    if kernel.std() < 0.40:
        return "flat", None, {}
    field = field.astype(float)

    def means(x):
        return ndi.uniform_filter(x, n)[(slice(n // 2, -n // 2 + 1),) * 3]

    var = np.maximum(means(field**2) - means(field) ** 2, 1e-6)
    scores = correlate(field, kernel, mode="valid", method="fft") / np.sqrt(
        var * kernel.size * np.sum(kernel**2)
    )
    idx = np.array(np.unravel_index(scores.argmax(), scores.shape))
    top = float(scores[tuple(idx)])
    scores[tuple(slice(max(i - 3, 0), i + 4) for i in idx)] = -np.inf
    info = {"ncc": round(top, 6), "gap": round(top - float(scores.max()), 6)}
    if np.any(idx == 0) or np.any(idx == np.array(scores.shape) - 1):
        return "boundary", None, info
    if top < minimum:
        return "weak", None, info
    if info["gap"] < margin:
        return "ambiguous", None, info
    return "ok", idx - (np.asarray(scores.shape) - 1) // 2, info


def scout(a, c):
    """Extra axial search on 12 calibration sites. No alignment supplied."""
    if (a > 0).mean() < 0.95:
        return "source mask", None, {}
    reason, d, info = peak(band(a)[10:-10, 10:-10, 10:-10], band(c)[:, 2:-2, 2:-2], 0.48, 0.018)
    return reason, None if d is None else d[::-1].tolist(), info


GRID = np.mgrid[11:37, 11:37, 11:37].astype("f4")


def refine(a, b, initial):
    """Iterated normalized least squares in a fixed reference window."""
    x = a[11:37, 11:37, 11:37].astype(float)
    x = (x - x.mean()) / (x.std() + 1e-8)
    shift = np.asarray(initial, dtype=float)
    for _ in range(8):
        y = ndi.map_coordinates(b, GRID + shift[:, None, None, None], order=1, prefilter=False)
        y = (y - y.mean()) / (y.std() + 1e-8)
        g = np.stack(np.gradient((x + y) * 0.5), axis=-1).reshape(-1, 3)
        gram = g.T @ g
        if np.linalg.cond(gram) > 500:
            return None
        step = np.linalg.solve(gram, g.T @ (x - y).ravel())
        shift += np.clip(step, -0.65, 0.65)
        if np.linalg.norm(step) < 0.002:
            break
    if np.max(abs(shift - initial)) > 1.75 or np.linalg.norm(step) > 0.2:
        return None
    return shift[::-1]


def correlate_pair(a, c, scale):
    x, y = band(a, *scale), band(c, *scale)
    info = {}
    shifts = []
    for tag, ref, tgt in (("forward", x, y), ("reverse", y, x)):
        reason, d, detail = peak(ref[10:-10, 10:-10, 10:-10], tgt[2:-2, 2:-2])
        info[tag] = detail
        if reason != "ok":
            return tag + " " + reason, None, info
        shift = refine(ref, tgt, d)
        if shift is None:
            return tag + " unstable", None, info
        shifts.append(shift)
    f, r = shifts
    info["cycle"] = float(np.linalg.norm(f + r))
    if info["cycle"] > 0.60:
        return "cycle", None, info
    return "ok", (f - r) / 2, info


def match(a, c):
    """Return a displacement relative to the two crop centres, never a fitted residual."""
    if a.shape != (48, 48, 48) or a.shape != c.shape:
        raise ValueError("Expected two 48-cubes")
    output = {"positive": [int(np.count_nonzero(v > 0)) for v in (a, c)]}
    if min(output["positive"]) < 0.97 * a.size:
        return dict(output, status="masked")
    d = []
    for key, scale in [("fine", (0.82, 3.8)), ("coarse", (1.24, 5.2))]:
        status, delta, info = correlate_pair(a, c, scale)
        output[key] = info
        if delta is None:
            return dict(output, status=key + " " + status)
        info["shift"] = delta.tolist()
        d.append(delta)
    output["disagreement"] = float(np.linalg.norm(d[0] - d[1]))
    if output["disagreement"] > 0.50:
        return dict(output, status="filter disagreement")
    return dict(output, status="ok", shift=((d[0] + d[1]) / 2).tolist())


def synthetic():
    """Known fractional shifts on correlated 3D texture with independent intensity noise."""
    rng = np.random.default_rng(20261229)
    rows = []
    for i in range(36):
        y = ndi.gaussian_filter(rng.normal(size=(68,) * 3), [0.95, 1.25, 1.75])
        y = 109 + 18 * y / y.std()
        truth = rng.uniform(-5.8, 5.8, 3)
        z = ndi.shift(y, truth[::-1], order=3, mode="reflect") * 0.82 + 8

        def crop(v):
            return np.clip((v + rng.normal(0, 2, v.shape))[10:-10, 10:-10, 10:-10], 1, 255).astype(
                "u1"
            )

        row = match(crop(y), crop(z))
        row["truth"] = truth.tolist()
        if row["status"] == "ok":
            row["error"] = float(np.linalg.norm(truth - row["shift"]))
        rows.append(row)
    return rows


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    rows = synthetic()
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(rows, allow_nan=False, indent=2) + "\n")
    e = [r["error"] for r in rows if r["status"] == "ok"]
    print(
        len(e), "of", len(rows), "accepted; median, p95, maximum", np.percentile(e, [50, 95, 100])
    )
    assert len(e) == len(rows) and max(e) < 0.15
