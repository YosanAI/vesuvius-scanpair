"""Deterministic OME-Zarr v0.4, NumPy and tifxyz export with an offline verifier."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import numpy as np

from .inputs import Inputs, load_arrays
from .mesh import read, write
from .pair import make_pair
from .volumes import array_hash, sha


def _json(value):
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode()


def _array(prefix, a):
    # A crop has one small chunk per layer and channel. No codec plugins needed.
    shape = list(a.shape)
    chunks = [1] * (a.ndim - 2) + shape[-2:]
    yield (
        prefix + "/.zarray",
        _json(
            {
                "zarr_format": 2,
                "shape": shape,
                "dtype": "|u1",
                "chunks": chunks,
                "order": "C",
                "fill_value": 0,
                "compressor": None,
                "filters": None,
                "dimension_separator": ".",
            }
        ),
    )
    for ij in np.ndindex(*a.shape[:-2]):
        key = ".".join(str(i) for i in (*ij, 0, 0))
        yield prefix + "/" + key, a[ij].tobytes()


def ngff_metadata(m):
    """NGFF headers shared by bounded crops and the tiled whole trace."""
    for path in ("", "labels/", "labels/support/"):
        yield path + ".zgroup", _json({"zarr_format": 2})
    x, y, _, _ = m["box_xywh"]
    axes = [
        {"name": "c", "type": "channel"},
        {"name": "z", "type": "space", "unit": "micrometer"},
        {"name": "y", "type": "space"},
        {"name": "x", "type": "space"},
    ]

    def scales(label):
        i = int(label)
        scale = [1.0, 8.64, 1.0, 1.0]
        trans = [0.0, -m["signed_normal_um"][0], float(y), float(x)]
        steps = [
            {"type": "scale", "scale": scale[i:]},
            {"type": "translation", "translation": trans[i:]},
        ]
        name = "Intensity support" if label else "PHerc1447 A and B"
        return [
            {
                "version": "0.4",
                "name": name,
                "axes": axes[i:],
                "datasets": [{"path": "0", "coordinateTransformations": steps}],
            }
        ]

    channels = [
        {
            "label": label,
            "color": color,
            "active": True,
            "window": {"min": 0, "max": 255, "start": 0, "end": 255},
        }
        for label, color in [("A · 116 keV", "FFBA64"), ("B · 99 keV", "63DCE2")]
    ]
    yield (
        ".zattrs",
        _json({"multiscales": scales(False), "omero": {"channels": channels}, "scanpair": m}),
    )
    yield "labels/.zattrs", _json({"labels": ["support"]})
    colors = [[0, 0, 0, 0], [255, 186, 100, 255], [99, 220, 226, 255], [127, 216, 153, 255]]
    label = {
        "version": "0.4",
        "source": {"image": "../../"},
        "colors": [{"label-value": i, "rgba": c} for i, c in enumerate(colors)],
        "properties": [
            {"label-value": i, "meaning": k} for i, k in enumerate(m["support_classes"])
        ],
    }
    yield "labels/support/.zattrs", _json({"multiscales": scales(True), "image-label": label})


def ngff(pair):
    """Byte stream for one bounded crop. NGFF z increases with layer index."""
    yield from ngff_metadata(pair.metadata)
    yield from _array("0", pair.images)
    yield from _array("labels/support/0", pair.support)


def _summary(pair):
    m = pair.metadata
    x, y, w, h = m["box_xywh"]
    first, last = m["layers"]
    return {
        "segment": m["segment"],
        "method": m["method"],
        "layers": [first, last],
        "center": pair.probe(x + w // 2, y + h // 2, (first + last) // 2),
        "common": m["counts"][3],
        "paired_all_layers": m["paired_all_layers"],
        "classes": dict(zip(m["support_classes"], m["counts"], strict=True)),
    }


def _digests(folder):
    files = {}
    for child in folder.rglob("*"):
        if child.is_symlink():
            raise ValueError("Symbolic links are not allowed in a pair")
        key = child.relative_to(folder).as_posix()
        if child.is_file() and key != "checksums.json":
            files[key] = sha(child.read_bytes())
    return files


def save(pair, destination):
    """Stage the entire result, then install it in a new directory."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".scanpair-") as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        (stage / "pair.json").write_bytes(_json(pair.metadata))
        np.savez_compressed(
            stage / "pair.npz", images=pair.images, support=pair.support, present=pair.present
        )
        np.savez_compressed(stage / "inputs.npz", **pair.inputs)
        write(stage / "transferred.tifxyz", pair.transferred, pair.provenance)
        for key, payload in ngff(pair):
            path = stage / "pair.ome.zarr" / key
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(payload)
        (stage / "checksums.json").write_bytes(_json(_digests(stage)))
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        os.rename(stage, destination)
    return _summary(pair)


def check(folder):
    """Recompute from the captured public inputs. No network is used."""
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Choose a ScanPair output directory")
    got = _digests(folder)
    if got != json.loads((folder / "checksums.json").read_bytes()):
        raise ValueError("Changed or incomplete result")
    m = json.loads((folder / "pair.json").read_bytes())
    io = Inputs(load_arrays(folder / "inputs.npz"))
    pair = make_pair(m["segment"], m["box_xywh"], m["layers"], m["method"], inputs=io)
    if m != pair.metadata:
        raise ValueError("Regenerated metadata does not match")
    actual = load_arrays(folder / "pair.npz")
    for key in ("images", "support", "present"):
        a = getattr(pair, key)
        if actual[key].dtype != a.dtype or not np.array_equal(actual[key], a):
            raise ValueError(f"{key} differs")
    saved = read(folder / "transferred.tifxyz")
    if (
        array_hash(saved.xyz) != m["trace"]["target_grid_sha256"]
        or saved.scale != pair.transferred.scale
    ):
        raise ValueError("Unexpected transferred geometry")
    with tempfile.TemporaryDirectory(prefix="scanpair-check-") as tmp:
        path = Path(tmp) / "mesh"
        write(path, pair.transferred, pair.provenance)
        for filename in ("meta.json", "transfer.json"):
            expected = json.loads((path / filename).read_bytes())
            if expected != json.loads((folder / "transferred.tifxyz" / filename).read_bytes()):
                raise ValueError("Transferred mesh metadata differs")
    for key, payload in ngff(pair):
        if got.get("pair.ome.zarr/" + key) != sha(payload):
            raise ValueError("OME-Zarr differs")
    return dict(**_summary(pair), verified=True, files=len(got))
