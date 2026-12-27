"""A calibrated map between the *two different* scans of PHerc1447.
All arguments and returned coordinates are level-zero XYZ voxel centres.
"""

import numpy as np
from scipy.spatial.distance import cdist


def extras(p, period):
    if not period:
        return np.empty((len(p), 0))
    x, y = ((p[:, :2] - 4171) / 2086).T
    radius = np.sqrt(0.065**2 + x * x + y * y)
    u = x / radius
    v = y / radius
    w = p[:, 2] * (2 * np.pi / period)
    s = np.sin(w)
    c = np.cos(w)
    terms = [s, c, x * s, y * s, x * c, y * c, u * s, v * s, u * c, v * c]
    for f in (np.sin(2 * w), np.cos(2 * w)):
        terms.extend((f, (u * u - v * v) * f, 2 * u * v * f))
    return np.column_stack(terms)


def fit(p, q, lam, period=0.0):
    m = p.mean(axis=0)
    r = float(np.max(np.linalg.norm(p - m, axis=1)))
    c = (p - m) / r
    h = extras(p, period)
    k = -cdist(c, c)
    if h.size:
        k += 0.02 * (h @ h.T)
    k.flat[:: len(k) + 1] += lam
    lin = np.column_stack((np.ones(len(p)), c))
    coef = np.linalg.solve(
        np.block([[k, lin], [lin.T, np.zeros((4, 4))]]), np.vstack((q, np.zeros((4, 3))))
    )
    return {
        "centre": m,
        "radius": np.array(r),
        "controls": c,
        "weights": coef[:-4],
        "affine": coef[-4:],
        "period": np.array(period),
        "lam": np.array(lam),
        "effects": 0.02 * h.T @ coef[:-4],
    }


class Map:
    def __init__(self, state):
        self.d = d = {k: np.asarray(v, dtype=float) for k, v in state.items()}
        for value in d.values():
            if not np.isfinite(value).all():
                raise ValueError("Nonfinite field")
        self.B = d["affine"][1:].T / d["radius"]
        self.t = d["affine"][0] - self.B @ d["centre"]
        self.inv = np.linalg.inv(self.B)
        self.period = float(d["period"])
        if self.B.shape != (3, 3) or np.linalg.det(self.B) < 0.8:
            raise ValueError("Invalid affine orientation")

    def __call__(self, x):
        p = np.asarray(x, float)
        if p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all():
            raise ValueError("Expected n by 3 XYZ")
        out = np.empty_like(p)
        d = self.d
        for i in range(0, len(p), 1024):
            u = p[i : i + 1024]
            c = (u - d["centre"]) / d["radius"]
            out[i : i + 1024] = (
                u @ self.B.T
                + self.t
                - cdist(c, d["controls"]) @ d["weights"]
                + extras(u, self.period) @ d["effects"]
            )
        return out

    def reverse(self, q, tol=2.0e-8):
        q = np.asarray(q, dtype=float)
        p = (q - self.t) @ self.inv.T
        if not len(q):
            return p
        for _ in range(15):
            diff = q - self(p)
            if np.max(abs(diff)) < tol:
                return p
            p += diff @ self.inv.T
        raise ValueError("Inverse did not converge")

    def jacobian(self, p, h=0.25):
        return np.stack([(self(p + h * w) - self(p - h * w)) / (2 * h) for w in np.eye(3)], axis=2)

    def save(self, path):
        np.savez_compressed(path, **self.d)

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as a:
            return cls({k: a[k] for k in a.files})
