"""Same-acquisition fields in level-zero XYZ. No fitting or network at inference time."""

from __future__ import annotations

import numpy as np
from scipy.spatial.distance import cdist


def harmonics(xyz, wave):
    """Softened angular harmonics. Phase and amplitude live in fitted XYZ weights."""
    if not wave:
        return np.empty((len(xyz), 0))
    u, v = ((xyz[:, :2] - wave["axis"]) / wave["radius"]).T
    r = np.sqrt(u * u + v * v + 0.10**2)
    z = (xyz[:, 2] - wave["z0"]) * (2 * np.pi / wave["period"])
    s, c = np.sin(z), np.cos(z)
    h = wave["hand"]
    # The two columns are r*sin(z+hand*theta), r*cos(z+hand*theta)
    # with unsoftened r in the numerator, continuous even on the axis.
    a, b = u * s + h * v * c, u * c - h * v * s
    cols = []
    if wave["mode"] != "unit":
        cols.extend((a, b))
    if wave["mode"] != "linear":
        cols.extend((a / r, b / r))
    if wave["mode"] in ("offset", "second"):
        cols.extend((s, c))
    if wave["mode"] == "second":
        cols.extend((2 * a * b / (r * r), (b * b - a * a) / (r * r)))
    return np.column_stack(cols)


def evaluate(xyz, model):
    """Affine trend of displacement + negative-distance spline + optional rotating term."""
    if "matrix" in model:
        m = np.asarray(model["matrix"])
        return xyz @ m[:, :3].T + m[:, 3]
    origin, scale = np.asarray(model["origin"]), np.asarray(model["scale"])
    u = (xyz - origin) / scale
    tail = np.asarray(model["linear"])
    out = xyz + tail[0] + u @ tail[1:]
    if model["radial"]:
        knots = np.asarray(model["knots"])
        w = np.asarray(model["radial"])
        for i in range(0, len(xyz), 1024):
            out[i : i + 1024] -= cdist(u[i : i + 1024], knots) @ w
    if model["wave"]:
        out += harmonics(xyz, model["wave"]) @ np.asarray(model["effects"])
    return out


def smoothstep(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def support(xyz, calibration):
    """Return signed hull depth, nearest-control distance and continuous interior weight."""
    h = np.asarray(calibration["planes"])
    if h.size == 0:
        return np.full(len(xyz), -np.inf), np.full(len(xyz), np.inf), np.zeros(len(xyz))
    depth = np.empty(len(xyz))
    gap = np.empty(len(xyz))
    ctrl = np.asarray(calibration["controls"])
    for i in range(0, len(xyz), 1024):
        p = xyz[i : i + 1024]
        depth[i : i + len(p)] = -np.max(p @ h[:, :3].T + h[:, 3], axis=1)
        gap[i : i + len(p)] = cdist(p, ctrl).min(axis=1)
    start, end = calibration["gap"]
    weight = smoothstep(depth / calibration["width"]) * smoothstep((end - gap) / (end - start))
    return depth, gap, weight


def blend(xyz, baseline, correction, weight):
    q = evaluate(xyz, baseline)
    if correction is None:
        return q
    active = weight > 0
    q[active] += weight[active, None] * (evaluate(xyz[active], correction) - q[active])
    return q
