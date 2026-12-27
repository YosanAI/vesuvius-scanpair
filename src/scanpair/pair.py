"""Build aligned A/B intensity crops with independent support and reusable inputs."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .inputs import Inputs
from .mesh import Mesh
from .trace import bounds, credit, geometry, render, segment_record, transfer
from .transforms import catalog
from .volumes import PITCH, URLS, A, B, array_hash


@dataclass
class Pair:
    images: np.ndarray
    support: np.ndarray
    present: np.ndarray
    metadata: dict
    original: Mesh
    transferred: Mesh
    provenance: dict
    inputs: dict

    @property
    def common(self):
        return self.support == 3

    def probe(self, x, y, k):
        x0, y0, w, h = self.metadata["box_xywh"]
        first, last = self.metadata["layers"]
        if any(
            isinstance(i, (bool, np.bool_)) or not isinstance(i, (int, np.integer))
            for i in (x, y, k)
        ):
            raise ValueError("Probe coordinates and layer must be integers")
        x, y, k = map(int, (x, y, k))
        if not (x0 <= x < x0 + w and y0 <= y < y0 + h and first <= k <= last):
            raise ValueError("Outside this pair")
        idx = (k - first, y - y0, x - x0)
        return {
            "x": x,
            "y": y,
            "layer": k,
            "A": int(self.images[0][idx]),
            "B": int(self.images[1][idx]),
            "support": int(self.support[idx]),
            "source_present": bool(self.present[idx[1:]]),
        }


def make_pair(segment, box, layers=(0, 30), method="direct", *, inputs=None, source=None):
    """Compare official A layers with a new native B read on the same trace.

    Public downloads are limited to the mesh, source chunks and native block
    needed for the selected window. Pass Inputs.example() for the offline case.
    """
    ks = bounds(segment, box, layers)
    io = inputs if inputs is not None else Inputs()
    # Each output keeps its own record even when a caller reuses the reader.
    io.used, io.objects = {}, {}
    original = io.original(segment, source)
    target, meta = transfer(original, segment, method)
    sampling, depths, (lo, hi) = geometry(target, box, ks)
    a, present = io.layers(segment, box, ks)
    block = io.block(lo, hi)
    b, ok = render(sampling, depths, block, lo)
    usable = (a > 0) & present
    support = usable.astype("u1") + 2 * ok.astype("u1")
    if not (support == 3).any():
        raise ValueError("No paired positive samples in this window")
    entry = segment_record(segment)
    record = {
        "format": "scanpair-1",
        "segment": segment,
        "method": method,
        "box_xywh": list(box),
        "layers": list(layers),
        "axes": "channel,layer,y,x",
        "volumes": [A, B],
        "energy_keV": [116, 99],
        "pitch_um": [PITCH[A], PITCH[B]],
        "coordinates": "Level-zero XYZ voxel centres, arrays in ZYX order. XY is the original surface raster.",
        "signed_normal_um": [(15 - int(k)) * PITCH[A] for k in ks],
        "normal": "column tangent cross row tangent",
        "offset_in_B_voxels": depths.tolist(),
        "B_bounds_xyz": [lo.tolist(), hi.tolist()],
        "support_classes": ["neither", "A only", "B only", "both"],
        "counts": np.bincount(support.ravel(), minlength=4).tolist(),
        "paired_all_layers": int((support == 3).all(axis=0).sum()),
        "source_objects": dict(io.objects),
        "missing_B_tiles": int(io.used["absent"]),
        "source": entry["surface"],
        "native": URLS[B],
        "trace": meta,
        "array_sha256": {
            key: array_hash(value)
            for key, value in {
                "A": a,
                "B": b,
                "support": support,
                "present": present,
                "native": block,
            }.items()
        },
        "credit": credit(segment),
        "license": "https://creativecommons.org/licenses/by-nc/4.0/",
        "changes": "Cropped A, transported surface, resampled B and calculated support. Check local alignment.",
        "warning": "Support and texture agreement cannot establish physical sheet identity or ink.",
    }
    return Pair(np.stack((a, b)), support, present, record, original, target, meta, dict(io.used))


def demo(*, public=False):
    ref = catalog()["example"]
    pair = make_pair(
        ref["segment"], ref["box"], ref["layers"], inputs=Inputs() if public else Inputs.example()
    )
    r = pair.metadata
    hashes = r["array_sha256"]
    refdata = ref["reference"]
    if not (
        ref["files"] == r["source_objects"]
        and r["counts"] == [67084, 12400, 0, 47492]
        and hashes["A"] == refdata["source_hash"]
        and hashes["B"] == refdata["native_hash"]
        and hashes["native"] == refdata["native_crop"]
        and pair.images[:, 15, 32, 32].tolist() == refdata["centre"]
    ):
        raise ValueError("Example no longer matches the verified measurements")
    return pair
