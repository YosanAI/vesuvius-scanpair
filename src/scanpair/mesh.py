"""Geometry-only tifxyz I/O. No volume, image, labels, credentials or network required."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import tifffile


@dataclass(frozen=True)
class Mesh:
    xyz: np.ndarray
    valid: np.ndarray
    scale: tuple[float, float]
    meta: dict


def _scale(scale) -> tuple[float, float]:
    a = np.asarray(scale, dtype=np.float64)
    if a.shape != (2,) or np.any(~np.isfinite(a)) or np.min(a) <= 0:
        raise ValueError("Expected two finite positive tifxyz scales [row, column]")
    return float(a[0]), float(a[1])


def _grid(p: Path, mask: bool = False) -> np.ndarray:
    with tifffile.TiffFile(p) as tf:
        if len(tf.pages) != 1:
            raise ValueError(f"Expected a single 2D coordinate plane in {p.name}")
        arr = tf.pages[0].asarray()
    if arr.ndim != 2 or arr.dtype.kind not in ("ubi" if mask else "fui"):
        raise ValueError(f"Expected a numeric 2D {'integer mask' if mask else 'grid'} in {p.name}")
    return arr


def read(path) -> Mesh:
    """Follow vc_reader vertex validity, including its all-pixels mask reduction."""
    path = Path(path)
    meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or meta.get("format", "tifxyz") != "tifxyz":
        raise ValueError("Expected a tifxyz directory")
    scale = _scale(meta.get("scale"))
    xyz = np.stack([_grid(path / f"{axis}.tif") for axis in "xyz"], axis=-1)
    xyz = np.ascontiguousarray(xyz, dtype=np.float32)
    valid = np.isfinite(xyz).all(-1) & (xyz >= 0).all(-1)
    if (path / "mask.tif").exists():
        mask = _grid(path / "mask.tif", mask=True)
        h, w = valid.shape
        a, b = mask.shape
        if a % h or b % w:
            raise ValueError("mask.tif must use integer multiples of the grid dimensions")
        valid &= (mask != 0).reshape(h, a // h, w, b // w).all((1, 3))
    xyz[~valid] = -1
    return Mesh(xyz, valid, scale, meta)


def _hash8(arr) -> str:
    return hashlib.sha256(np.ascontiguousarray(arr).data).hexdigest()


def write(path, mesh: Mesh, receipt: dict):
    """Write a fresh, verified tifxyz directory. Refuse to replace previous work."""
    path = Path(path)
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    scale = _scale(mesh.scale)
    xyz = np.array(mesh.xyz, dtype=np.float32, order="C", copy=True)
    good = np.asarray(mesh.valid, dtype=bool)
    if good.ndim != 2 or xyz.shape != (*good.shape, 3):
        raise ValueError("Expected (rows, columns, 3) XYZ and matching mask")
    if not good.any():
        raise ValueError("No valid in-frame vertices remain")
    if not np.isfinite(xyz[good]).all() or (xyz[good] < 0).any():
        raise ValueError("Non-finite or negative coordinates on a valid vertex")
    xyz[~good] = -1
    lo, hi = xyz[good].min(0), xyz[good].max(0)
    fingerprint = _hash8(xyz)
    output_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            json.dumps([fingerprint, scale, receipt.get("target_volume")], separators=(",", ":")),
        )
    )
    metadata = {
        "format": "tifxyz",
        "type": "seg",
        "scale": list(scale),
        "uuid": output_id,
        "bbox": [lo.tolist(), hi.tolist()],
    }
    # Do not carry a stale area, normal field, label eligibility or input bounds forward.
    result = dict(receipt, output_grid_sha256=fingerprint, output_uuid=output_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".transfer-", dir=path.parent) as tmp:
        ready = Path(tmp) / "mesh"
        ready.mkdir()
        for i, axis in enumerate("xyz"):
            tifffile.imwrite(
                ready / f"{axis}.tif",
                np.ascontiguousarray(xyz[..., i]),
                photometric="minisblack",
                metadata=None,
            )
        tifffile.imwrite(
            ready / "mask.tif", good.astype(np.uint8) * 255, photometric="minisblack", metadata=None
        )
        for name, obj in [("meta.json", metadata), ("transfer.json", result)]:
            (ready / name).write_text(
                json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8"
            )
        out = read(ready)
        if (
            out.scale != scale
            or not np.array_equal(out.valid, good)
            or not np.array_equal(out.xyz, xyz)
        ):
            raise OSError("tifxyz read-back mismatch")
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
        os.rename(ready, path)
    return result
