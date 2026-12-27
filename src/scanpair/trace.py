"""Transfer the public tifxyz lattices, preserving the original UV indices."""

from __future__ import annotations

import numpy as np

from .mesh import Mesh
from .surface import locations
from .transforms import METHODS, calibrated, catalog, forward, inside, resource
from .volumes import PITCH, SHAPES, A, B, array_hash


def segment_record(segment):
    records = catalog()["segments"]
    if segment not in records:
        raise ValueError("Unknown PHerc1447 trace. Run scanpair list for the 18 supported IDs.")
    return records[segment]


def transfer(mesh: Mesh, segment: str, method="direct", *, frame_only=False):
    """Return a B mesh and its provenance. Comparators share the direct domain.

    frame_only skips the paired central-intensity check for geometry inspection.
    All invalid nodes are set to (-1, -1, -1), never clipped onto a volume edge.
    """
    if method not in METHODS:
        raise ValueError("Unknown registration method")
    record = segment_record(segment)
    if (
        mesh.scale != (0.05, 0.05)
        or list(mesh.valid.shape) != record["shape"]
        or array_hash(mesh.xyz) != record["source_hash"]
    ):
        raise ValueError("The source must be the exact original A grid")
    good = mesh.valid & inside(mesh.xyz, A)
    target = np.full_like(mesh.xyz, -1.0, dtype=np.float32)
    target[good] = forward(mesh.xyz[good])
    frame = good & inside(target, B)
    target[~frame] = -1
    if array_hash(frame) != record["in_frame"] or array_hash(target) != record["full_grid"]:
        raise ValueError(
            "Registration differs from the verified lattice. Check the source and package versions."
        )
    keep = frame.copy()
    if not frame_only:
        with np.load(resource("support.npz"), allow_pickle=False) as masks:
            mask = masks[segment]
        if mask.dtype != bool or mask.shape != (frame.sum(),):
            raise ValueError("Unrecognized vertex mask")
        keep[frame] = mask
        target[~keep] = -1
        if (
            not calibrated(mesh.xyz[keep]).all()
            or keep.sum() != record["kept"]
            or array_hash(target) != record["grid"]
        ):
            raise ValueError("Vertex support verification failed")
    if method != "direct":
        # Match the sampled domain, without giving a comparator extra vertices.
        alt = forward(mesh.xyz[keep], method)
        safe = inside(alt, B)
        target.fill(-1)
        keep[keep] = safe
        target[keep] = alt[safe]
    if not keep.any():
        raise ValueError("Empty transferred mesh")
    meta = {
        "segment": segment,
        "source_volume": A,
        "target_volume": B,
        "method": method,
        "source_grid_sha256": record["source_hash"],
        "target_grid_sha256": array_hash(target),
        "input_vertices": int(mesh.valid.sum()),
        "both_frames": int(frame.sum()),
        "retained": int(keep.sum()),
        "outside_height": int((~calibrated(mesh.xyz[keep])).sum()),
        "support": "frame only"
        if frame_only
        else "positive nearest A and direct B, inside fitted height",
        "coordinate_order": "XYZ, level-zero voxel centres",
        "license": "CC BY-NC 4.0",
        "source": record["files"]["meta.json"]["url"],
        "credit": credit(segment),
    }
    return Mesh(target, keep, mesh.scale, {}), meta


def credit(segment):
    source = "Vesuvius Challenge, ESRF Grenoble, Biblioteca Nazionale di Napoli, Officina dei Papiri Ercolanesi"
    if segment in {"20260928183143", "20260928183144", "20260928183145"}:
        source += ", surface by Youssef Nader"
    return source + f". PHerc1447 trace {segment}. Adapted by YosanAI. https://scrollprize.org/data"


def bounds(segment, box, layers):
    entry = segment_record(segment)
    if len(box) != 4 or len(layers) != 2 or any(type(n) is not int for n in (*box, *layers)):
        raise ValueError("Use integer XYWH and two integer layer indices")
    x, y, w, h = box
    if not (
        x >= 0
        and y >= 0
        and 1 <= w <= 256
        and 1 <= h <= 256
        and x + w <= entry["cols"]
        and y + h <= entry["rows"]
    ):
        raise ValueError("Use a rectangle inside the full raster, at most 256 pixels per side")
    if not 0 <= layers[0] <= layers[1] <= 30:
        raise ValueError("Use an increasing inclusive layer range inside 0 through 30")
    return np.arange(layers[0], layers[1] + 1)


def geometry(mesh, box, ks, volume=B):
    """Sample UV, calculate signed normal depths, and bound the native CT read."""
    x, y, w, h = box
    s = locations(mesh, (h, w), ((y + h / 2) * 0.05, (x + w / 2) * 0.05))
    depths = (15.0 - np.array(ks)) * (PITCH[A] / PITCH[volume])
    if not s.valid.any():
        raise ValueError("No complete 4×4 vertex neighbourhood in this rectangle")
    lo, hi = s.bounds(float(np.max(np.abs(depths))))
    if np.any(lo < 0) or np.any(hi > SHAPES[volume]):
        raise ValueError("Normal samples leave the scan. Reduce the rectangle or layer range.")
    return s, depths, (lo, hi)


def render(s, depths, block, origin):
    """Require at least 0.999999 interpolation weight on positive CT voxels."""
    if block.dtype != np.uint8:
        raise ValueError("Expected native uint8 samples")
    values, ok = s.render(block, origin, depths)
    weight, _ = s.render((block > 0).astype(np.uint8), origin, depths)
    ok &= weight >= 1.0 - 1.0e-6
    pixels = np.rint(values).clip(0, 255).astype(np.uint8)
    pixels[~ok] = 0
    return pixels, ok


def locate(mesh, segment, x, y, layer):
    """Report the B sampling position of a full-raster pixel, without reading intensities."""
    box = (x, y, 1, 1)
    ks = bounds(segment, box, (layer, layer))
    s, depths, _ = geometry(mesh, box, ks)
    p = s.positions[0, 0]
    n = s.normals[0, 0]
    return {
        "segment": segment,
        "pixel_xy": [x, y],
        "layer": layer,
        "row_col": [float(s.rows[0]), float(s.columns[0])],
        "depth_um": (15 - layer) * PITCH[A],
        "normal_xyz": n.tolist(),
        "surface_xyz": p.tolist(),
        "target_volume": B,
        "xyz": (p + n * depths[0]).tolist(),
        "intensity_checked": False,
    }
