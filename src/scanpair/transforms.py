"""PHerc1447 registration in level-zero XYZ voxel centres.

All four routes use the same endpoint correspondences. The route via C
additionally uses a field fitted between two reconstructions of one scan.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.spatial.distance import cdist

from .field import Map
from .volumes import SHAPES, A, B, C, sha

DATA = Path(__file__).with_name("data")
METHODS = ("direct", "affine", "spline", "composed")
HEIGHT = (1503.5, 23199.5)


def resource(name):
    file = DATA / name
    pins = json.loads((DATA / "checksums.json").read_text())
    if file.is_symlink() or name not in pins or sha(file.read_bytes()) != pins[name]:
        raise ValueError(f"Incorrect ScanPair data file {name}")
    return file


def catalog():
    return json.loads(resource("catalog.json").read_text())


def _params(name):
    with np.load(resource(name + ".npz"), allow_pickle=False) as arrays:
        return dict(arrays)


@lru_cache(maxsize=1)
def direct():
    """The fitted A to B field, including the axial terms."""
    return Map.load(resource("direct.npz"))


def inside(p, volume):
    return (
        np.isfinite(p).all(axis=-1)
        & (p >= 0).all(axis=-1)
        & (p <= np.asarray(SHAPES[volume]) - 1).all(axis=-1)
    )


def _apply(p, m):
    return p @ m[:, :3].T + m[:, 3]


class _Spline:
    def __init__(self, name):
        d = _params(name)
        self.m = d["matrix"]
        self.centre = d["centre"]
        self.scale = d["scale"]
        self.knots = (d["control_points"] - self.centre) / self.scale
        self.bias = d["affine"]
        self.weights = d["weights"]

    def __call__(self, p):
        y = _apply(p, self.m)
        for i in range(0, len(p), 512):
            u = (p[i : i + 512] - self.centre) / self.scale
            y[i : i + len(u)] += (
                self.bias[0] + u @ self.bias[1:] - cdist(u, self.knots) @ self.weights
            )
        return y


class _Reconstruction:
    """The C→A map. Invert the entire field, including its residual lattice."""

    def __init__(self):
        self.params = d = _params("reconstruction")
        self.inv = np.linalg.inv(np.vstack([d["matrix"], [0, 0, 0, 1]]))[:3]

    def residual(self, p):
        d = self.params
        # Smooth spatial correction. Lattice indices are XYZ, not image ZYX.
        grid = d["grid"]
        size = np.array(grid.shape[:3])
        q = np.clip(p / d["step"], 0, size - 1)
        corner = np.minimum(q.astype(int), size - 2)
        f = q - corner
        smooth = np.zeros_like(p)
        for index in np.ndindex(2, 2, 2):
            weight = np.where(index, f, 1 - f).prod(axis=1)
            smooth += weight[:, None] * grid[tuple((corner + index).T)]

        axis = d["axis"]
        x, y = ((p[:, :2] - axis) / (0.5 * axis)).T
        radius = np.hypot(x, y)
        u, v, z = ((p - d["mean"]) / d["std"]).T
        phase = p[:, 2] * (2 * np.pi / d["period"])
        s, c = np.sin(phase), np.cos(phase)
        r = np.sqrt(radius**2 + (d["soft"] / (0.5 * axis)) ** 2)
        a, b = x / r, y / r
        blend = 0.5 * (1 + np.tanh((radius - 4 * d["radius"]) * axis / (4 * d["width"])))
        quad = (x * x, x * y, y * y, x * z, y * z, z * z)
        basis = [s, u * s, v * s, c, u * c, v * c, *quad, radius, blend]
        basis.extend(blend * t for t in (x, y, z, *quad))
        basis.extend((a * c, b * c, a * s, b * s))
        for h in (np.cos(2 * phase), np.sin(2 * phase)):
            basis.extend((2 * a * b * h, (a * a - b * b) * h, h))
        return np.column_stack(basis) @ d["weights"] + d["gain"] * smooth

    def inverse(self, q):
        affine = _apply(q, self.inv)
        p = affine
        for _ in range(10):
            update = affine - self.residual(p) @ self.inv[:, :3].T
            if np.max(np.abs(update - p), initial=0) < 2e-7:
                return update
            p = update
        raise ArithmeticError("C to A inversion did not converge")


@lru_cache(maxsize=4)
def _route(method):
    if method == "direct":
        return direct()
    if method == "affine":
        matrix = np.array(catalog()["affine"])
        return lambda p: _apply(p, matrix)
    if method == "spline":
        return _Spline("spline")
    if method == "composed":
        first, second = _Reconstruction(), _Spline("second")
        return lambda p: second(first.inverse(p))
    raise ValueError(f"Choose one of {METHODS}")


def forward(p, method="direct"):
    """Raw A→B map for array code. Does not clip or mask its output."""
    p = np.asarray(p, dtype=float)
    if p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all():
        raise ValueError("Expected finite N×3 XYZ coordinates")
    return _route(method)(p)


def calibrated(points):
    z = points[..., 2]
    return (z >= HEIGHT[0]) & (z <= HEIGHT[1])


def points(xyz, source=A, target=B, method="direct"):
    """Return transformed N×3 points and a per-point fitted-height flag.

    No tissue or intensity support is inferred for a point. The optional
    inverse is a numerical inverse of the same direct field.
    """
    if (source, target) not in ((A, B), (B, A)):
        raise ValueError(f"Use {A} and {B} in opposite roles. C ({C}) is a reconstruction of A.")
    p = np.asarray(xyz, dtype=float)
    if p.ndim != 2 or not len(p) or p.shape[1] != 3 or not inside(p, source).all():
        raise ValueError("Expected finite in-frame N×3 XYZ positions")
    if source == B and method != "direct":
        raise ValueError("Inverse points are available for the direct map only")
    q = forward(p, method) if source == A else direct().reverse(p)
    if not inside(q, target).all():
        raise ValueError("Outside target frame")
    return q, calibrated(p if source == A else q)
