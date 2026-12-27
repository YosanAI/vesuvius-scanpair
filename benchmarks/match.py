"""Remeasure a local offset without using the reported observations or errors.

This uses SciPy's linear correlation and a moving mean/variance for peak
detection. The subvoxel step is a symmetric least-squares update on the
central 30-cube. Internal arrays are ZYX, the returned displacement is XYZ.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi
from scipy.signal import correlate


def _search(ref, other):
    kernel = ref[16:48, 16:48, 16:48].astype(float)
    kernel -= kernel.mean()
    if kernel.std() < 0.45:
        return "low texture", None
    field = other[4:60, 4:60, 4:60].astype(float)

    # A length-32 filter centered at 16 covers indices [0,32).
    def average(x):
        return ndi.uniform_filter(x, size=32)[16:41, 16:41, 16:41]

    variance = np.maximum(0, average(field**2) - average(field) ** 2)
    norm = np.sqrt(np.sum(kernel**2) * np.maximum(1e-8, kernel.size * variance))
    corr = correlate(field, kernel, method="fft", mode="valid") / norm
    index = np.array(np.unravel_index(np.argmax(corr), corr.shape))
    peak = corr[tuple(index)]
    initial = index - 12
    if max(abs(initial)) >= 12:
        return "boundary", None
    if peak < 0.44:
        return "low peak", None
    # Ignore competing responses within three samples of the main peak.
    corr[tuple(slice(max(i - 3, 0), i + 4) for i in index)] = -np.inf
    if peak - corr.max() < 0.035:
        return "competing peak", None

    displacement = initial.astype(float)
    grid = np.mgrid[17:47, 17:47, 17:47]

    def resample(a, d):
        v = ndi.map_coordinates(a, grid + d[:, None, None, None], order=1, prefilter=False)
        return (v - v.mean()) / (v.std() + 1e-7)

    for _ in range(7):
        a = resample(ref, -displacement / 2)
        b = resample(other, displacement / 2)
        design = np.stack(np.gradient((a + b) / 2), axis=-1).reshape(-1, 3).astype(float)
        delta = np.linalg.lstsq(design, (a - b).ravel(), rcond=None)[0]
        displacement += np.clip(delta, -0.7, 0.7)
        if np.linalg.norm(delta) < 0.005:
            break
    if max(abs(displacement - initial)) > 1.75 or np.linalg.norm(delta) > 0.25:
        return "unstable", None
    return "ok", displacement[::-1]


def offset(a, b):
    if a.shape != (64, 64, 64) or b.shape != a.shape:
        raise ValueError("Expected two 64³ cubes")
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("Nonfinite intensity")
    if min((a > 0).mean(), (b > 0).mean()) < 0.97:
        return "masked", None

    def filter_cube(x):
        y = x.astype("f4")
        return ndi.gaussian_filter(y, 0.86) - ndi.gaussian_filter(y, 4.0)

    x, y = filter_cube(a), filter_cube(b)
    state, fwd = _search(x, y)
    if state != "ok":
        return state, None
    state, rev = _search(y, x)
    if state != "ok":
        return "reverse " + state, None
    if np.linalg.norm(fwd + rev) > 1.35:
        return "cycle", None
    return "ok", (fwd - rev) / 2


def remeasure(a, b, row, pose):
    # Neither endpoint method under comparison supplies the search centre.
    center = np.array(row["seed"]) - row["boxes"][1][0]
    matrix = pose[:, :3][::-1, ::-1]
    start = center[::-1] - matrix @ np.full(3, 31.5)
    aligned = ndi.affine_transform(
        b,
        matrix,
        start,
        output_shape=(64,) * 3,
        order=1,
        mode="constant",
        output=np.float32,
        prefilter=False,
    )
    state, delta = offset(a, aligned)
    return dict(row, status=state, offset=None if delta is None else delta.tolist())
