"""Strict surface textures for quick transfer inspection.

A failed 4x4 neighbourhood stays blank even when a less conservative interpolation
would produce a value. Normals are column tangent cross row tangent. Their sign
depends on UV order. No verso or recto attribution is made.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .mesh import Mesh, _scale


def _axis(coordinates, n):
    inds = np.floor(coordinates).astype(np.int64)
    t = coordinates - inds
    cells = inds[:, None] + np.array([-1, 0, 1, 2])[None, :]
    supported = (cells[:, 0] >= 0) & (cells[:, 3] < n)
    basis = np.stack(
        (
            -0.5 * t * (1 - t) ** 2,
            1 - 2.5 * t * t + 1.5 * t * t * t,
            0.5 * t + 2 * t * t - 1.5 * t * t * t,
            -0.5 * t * t * (1 - t),
        ),
        axis=1,
    )
    derivative = np.stack(
        (
            -0.5 + 2 * t - 1.5 * t * t,
            -5 * t + 4.5 * t * t,
            0.5 + 4 * t - 4.5 * t * t,
            -t + 1.5 * t * t,
        ),
        axis=1,
    )
    return np.clip(cells, 0, n - 1), basis, derivative, supported


@dataclass(frozen=True)
class Sampling:
    positions: np.ndarray
    normals: np.ndarray
    valid: np.ndarray
    rows: np.ndarray
    columns: np.ndarray

    def bounds(self, extent=0):
        """Return a conservative XYZ half-open box for CT reads. Check volume bounds."""
        if not self.valid.any() or not np.isfinite(extent) or extent < 0:
            raise ValueError("Expected supported positions and non-negative extent")
        p = self.positions[self.valid]
        d = np.abs(self.normals[self.valid]) * extent
        lo = np.floor((p - d).min(0)).astype(int)
        hi = np.ceil((p + d).max(0)).astype(int) + 1
        return lo, hi

    def render(self, zyx, origin_xyz, depths=(0,)):
        """Trilinear CT samples and nonzero mask at the requested normal offsets.

        Use only for intensity images. A sample is usable here if the interpolated
        value is positive. Surface support is checked separately.
        """
        from scipy.ndimage import map_coordinates

        zyx = np.asarray(zyx)
        origin = np.asarray(origin_xyz)
        depths = np.asarray(depths, dtype=float)
        if zyx.ndim != 3 or zyx.dtype.kind not in "fui" or 0 in zyx.shape:
            raise ValueError("Expected a numeric ZYX image")
        if origin.shape != (3,) or not np.isfinite(origin).all():
            raise ValueError("Expected the global XYZ location of the first voxel centre")
        if depths.ndim != 1 or not 0 < len(depths) <= 64 or not np.isfinite(depths).all():
            raise ValueError("Supply between 1 and 64 finite layer depths")
        out = np.zeros((len(depths), *self.valid.shape), dtype=np.float32)
        for i, offset in enumerate(depths):
            positions = self.positions + self.normals * offset - origin
            values = map_coordinates(
                zyx,
                positions[:, :, ::-1].transpose(2, 0, 1),
                order=1,
                output=np.float32,
                mode="constant",
                cval=0.0,
                prefilter=False,
            )
            out[i] = np.where(self.valid & (values > 0), values, 0.0)
        return out, out > 0


def locations(mesh: Mesh, size_rc=None, centre_rc=None):
    """Uniform UV sampling of an entire small tifxyz grid or a centred crop.

    Input scale means grid nodes per nominal output pixel in row, column order.
    The default view is centred halfway between first and last grid nodes.
    """
    h, w = mesh.valid.shape
    if mesh.xyz.shape != (h, w, 3) or min(h, w) < 4:
        raise ValueError("At least four mesh rows and columns are required")
    rate = np.array(_scale(mesh.scale))
    shape = np.array([h, w])
    centre = (shape - 1) / 2 if centre_rc is None else np.asarray(centre_rc, dtype=float)
    if (
        centre.shape != (2,)
        or not np.isfinite(centre).all()
        or (centre < 0).any()
        or (centre > shape - 1).any()
    ):
        raise ValueError("Use a grid centre in original row and column indices")
    rc = np.rint(shape / rate).astype(int) if size_rc is None else np.asarray(size_rc)
    if (
        rc.dtype.kind not in "ui"
        or rc.shape != (2,)
        or rc.min() < 1
        or rc.max() > 2048
        or int(rc[0]) * int(rc[1]) > 1024**2
    ):
        raise ValueError("Request a crop of 1 to 2048 per dimension and at most 1024**2 pixels")
    rows, cols = (
        x + step * (np.arange(n) - (n - 1) * 0.5)
        for x, step, n in zip(centre, rate, rc, strict=True)
    )
    a, r, dr, r_ok = _axis(rows, h)
    b, c, dc, c_ok = _axis(cols, w)
    valid = r_ok[:, None] & c_ok[None, :]
    pos = np.zeros((*valid.shape, 3), dtype=np.float64)
    normal = np.zeros_like(pos)
    available = mesh.valid & np.isfinite(mesh.xyz).all(2) & (mesh.xyz >= 0).all(2)
    for start in range(0, len(a), 32):
        block = slice(start, start + 32)
        idx = a[block, None, :, None], b[None, :, None, :]
        safe = available[idx]
        local = np.where(safe[..., None], mesh.xyz[idx], 0.0).astype(np.float64)

        def dot(u, v, block=block, local=local):
            return np.einsum("ia,jb,ijabc->ijc", u[block], v, local, optimize=True)

        pos[block] = dot(r, c)
        n = np.cross(dot(r, dc), dot(dr, c))
        length = np.linalg.norm(n, axis=2)
        valid[block] &= safe.all((2, 3)) & (length > 1e-8)
        normal[block] = n / np.maximum(length[..., None], 1e-9)
    pos[~valid] = -1.0
    normal[~valid] = 0.0
    return Sampling(pos, normal, valid, rows, cols)
