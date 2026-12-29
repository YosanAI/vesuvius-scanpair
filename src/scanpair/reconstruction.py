"""Verified, offline A-to-C transformation of same-acquisition points and surfaces."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import tifffile

from .mesh import Mesh, read, write
from .reconstruction_model import blend, evaluate, support
from .transforms import DATA, _Reconstruction, resource

MAPS = DATA / "reconstructions"
INDEX_HASH = "1f98a5b8d59c088f2524495019c9fd18da7f1ee930942e2dd7faf754603fd0e1"
FILES = ("meta.json", "x.tif", "y.tif", "z.tif")
METHODS = ("auto", "guarded", "ordinary", "affine", "legacy", "campbell", "official")
REGIONS = (
    "invalid_input",
    "outside_source",
    "outside_target",
    "interior",
    "transition",
    "extrapolation",
    "withheld",
)
COLORS = ("10191e", "8c4552", "ec7580", "57d7c3", "94acef", "f5bd69", "746a84")
CAUTION = (
    "Geometry only. Interior and transition refer to the new calibration, including when "
    "a different map is used. Extrapolated points need inspection. No CT signal, tissue, "
    "sheet identity or label eligibility is inferred."
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file at {path}")
    payload = path.read_bytes()
    if sha(payload) != expected:
        raise ValueError(f"Checksum mismatch in {path.name}")
    return json.loads(payload)


def inventory():
    """Read the exact acquisition and file hashes, without trusting a filename."""
    return checked(MAPS / "index.json", INDEX_HASH)


def get_map(source, target=None):
    """Select by exact catalog ID only, in the forward direction."""
    pairs = inventory()["pairs"]
    candidates = [
        k for k, v in pairs.items() if v["source"] == source and target in (None, v["target"])
    ]
    if len(candidates) != 1:
        raise ValueError(
            "Expected a supported original volume and its exact same-acquisition target"
        )
    key = candidates[0]
    record = pairs[key]
    model = checked(MAPS / f"{key}.json", record["sha256"])
    if (
        model["schema"] != "scanpair.reconstruction.v1"
        or model["direction"] != "A-to-C"
        or model["level"] != 0
        or model["axis_order"] != "XYZ"
        or model["scale_factor"] != 1
        or model["version"] != "2.0.0"
        or any(
            record[k] != model[k]
            for k in (
                "source",
                "target",
                "acquisition",
                "decision",
                "selected",
                "pitch_um",
                "source_shape",
                "target_shape",
            )
        )
    ):
        raise ValueError("Inconsistent coordinate system in calibration file")
    if "legacy" in model["methods"] and (
        sha(resource("reconstruction.npz").read_bytes()) != model["methods"]["legacy"]["sha256_npz"]
    ):
        raise ValueError("Different historical C-to-A field")
    return dict(model, key=key, sha256=record["sha256"])


def _inside(xyz, shape):
    return np.isfinite(xyz).all(-1) & (xyz >= 0).all(-1) & (xyz <= np.array(shape) - 1).all(-1)


@dataclass(frozen=True)
class Prediction:
    xyz: np.ndarray
    in_frame: np.ndarray
    depth: np.ndarray
    gap: np.ndarray
    context: np.ndarray
    wave_weight: np.ndarray
    method: str


def predict(xyz, model, method="auto"):
    """Transform in-frame A points. Return C plus frame, support and actual new-term weight."""
    p = np.asarray(xyz, dtype=float)
    if p.ndim != 2 or not len(p) or p.shape[1] != 3 or not _inside(p, model["source_shape"]).all():
        raise ValueError("Expected a nonempty N×3 array of finite in-frame XYZ voxel centres")
    if method == "auto":
        method = model["selected"]
    available = model["methods"]
    if method not in METHODS or (method != "guarded" and method not in available):
        raise ValueError("That method is unavailable for this acquisition")
    depth, gap, context = support(p, model["calibration"])
    weight = np.zeros(len(p))
    if method == "guarded":
        if model["decision"] == "periodic":
            weight = context.copy()
        q = blend(p, available["ordinary"], available.get("periodic"), weight)
    elif method == "legacy":
        q = _Reconstruction().inverse(p)
    else:
        q = evaluate(p, available[method])
    return Prediction(q, _inside(q, model["target_shape"]), depth, gap, context, weight, method)


def applied_method(model, choice="auto"):
    """Name the actual method behind a stored policy or explicit override."""
    if choice == "auto":
        choice = model["selected"]
    if choice == "guarded" and model["decision"] != "periodic":
        return "ordinary"
    return choice


def point(xyz, source, target=None, method="auto"):
    model = get_map(source, target)
    pred = predict([xyz], model, method)
    return {
        "source": source,
        "target": model["target"],
        "xyz": pred.xyz[0].tolist(),
        "method": pred.method,
        "applied_method": applied_method(model, pred.method),
        "decision": model["decision"],
        "pitch_um": model["pitch_um"],
        "inside_target": bool(pred.in_frame[0]),
        "hull_depth": float(pred.depth[0]),
        "nearest_control": float(pred.gap[0]),
        "calibration_weight": float(pred.context[0]),
        "new_wave_weight": float(pred.wave_weight[0]),
        "warning": CAUTION,
    }


def _planes(path):
    """Refuse mixed file sets, rotated pages and unintended image data before reading pixels."""
    if not path.is_dir():
        raise ValueError("Expected a tifxyz directory")
    names = [p.name for p in path.iterdir() if p.name.lower() in (*FILES, "mask.tif")]
    if not set(FILES) <= set(names) or any(n != n.lower() for n in names):
        raise ValueError("Need one meta.json, x.tif, y.tif, z.tif and optionally mask.tif")
    hashes = {}
    for name in sorted(names):
        f = path / name
        if f.is_symlink() or not f.is_file():
            raise ValueError(f"Expected a regular {name}")
        if name.endswith(".tif"):
            with tifffile.TiffFile(f) as tf:
                pg = tf.pages[0]
                if (
                    len(tf.pages) != 1
                    or len(pg.shape) != 2
                    or pg.samplesperpixel != 1
                    or pg.tags.valueof("Orientation", default=1) != 1
                    or pg.photometric != 1
                ):
                    raise ValueError(f"{name} needs one top-left oriented grayscale plane")
                if name == "mask.tif":
                    if pg.dtype.kind not in "ubi":
                        raise ValueError("mask.tif must contain integer mask values")
                elif pg.dtype != np.dtype("float32"):
                    raise ValueError("Coordinates must use float32 TIFFs")
        with f.open("rb") as stream:
            hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def _declarations(meta):
    if not isinstance(meta, dict):
        raise TypeError("Expected a JSON object")
    ids, scales = set(), set()
    for item in (meta, meta.get("meta", {})):
        if not isinstance(item, dict):
            raise TypeError("Invalid metadata")
        for ctx in (item, item.get("coordinates", {})):
            if not isinstance(ctx, dict):
                raise TypeError("Invalid coordinates")
            for name in ("volume_uuid", "volume_id", "source_volume"):
                if name in ctx and ctx[name] is not None:
                    if not isinstance(ctx[name], str) or not ctx[name]:
                        raise ValueError("Expected a catalog ID as a string")
                    ids.add(ctx[name])
            val = ctx.get("scale_factor")
            if val is not None:
                if isinstance(val, bool) or not isinstance(val, (float, int)) or val != 1:
                    raise ValueError("Only level-zero XYZ at scale_factor 1 is supported")
                scales.add(val)
            if any(
                isinstance(ctx.get(k), bool) or ctx.get(k, 0) != 0
                for k in ("level", "pyramid_level")
            ):
                raise ValueError("Only level-zero coordinates are supported")
            if any(
                ctx.get(k, [0, 0, 0]) != [0, 0, 0]
                or any(isinstance(v, bool) for v in ctx.get(k, []))
                for k in ("origin", "offset", "crop_origin")
            ):
                raise ValueError("Convert cropped coordinates to absolute volume XYZ first")
            if any(
                ctx.get(k, "XYZ") not in ("XYZ", "xyz", ["x", "y", "z"], ["X", "Y", "Z"])
                for k in ("axis_order", "axes", "order")
            ):
                raise ValueError("Requires XYZ coordinates")
            if isinstance(ctx.get("orientation"), bool) or ctx.get("orientation", 1) not in (
                1,
                "top-left",
                "topleft",
                "XYZ",
                "xyz",
            ):
                raise ValueError("Unexpected coordinate orientation")
            if any(k in ctx for k in ("transform", "affine", "downsample", "crop_offset")):
                raise ValueError("Resolve extra coordinate transformations before transfer")
    if len(ids) > 1:
        raise ValueError("Conflicting volume declarations")
    return next(iter(ids), None), bool(scales)


def load_source(path, source=None, target=None, confirm_level_zero=False):
    """Identify by public fingerprint or explicit metadata. Never infer from shape or UUID."""
    path = Path(path)
    hashes = _planes(path)
    mesh = read(path)
    declared, unit = _declarations(mesh.meta)
    if mesh.meta.get("type", "seg") != "seg" or mesh.meta.get("format") != "tifxyz":
        raise ValueError("Expected a tifxyz surface")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in mesh.meta["scale"]):
        raise ValueError("Expected numeric grid scales")
    idx = inventory()
    segment = None
    pinned = None
    for sid, entry in idx["meshes"].items():
        pins = entry["files"]
        matching = sum(hashes[name] == pins[name] for name in FILES[1:])
        if matching and (matching != 3 or hashes["meta.json"] != pins["meta.json"]):
            raise ValueError("Partially matching public mesh. Verify files and frame together")
        if matching == 3:
            if segment:
                raise ValueError("Ambiguous public mesh")
            segment = sid
            pinned = idx["pairs"][entry["pair"]]["source"]
    ids = {item for item in (pinned, declared, source) if item is not None}
    if len(ids) != 1:
        raise ValueError("Missing or conflicting source volume. Supply a verified --source ID")
    if not pinned and not unit and not confirm_level_zero:
        raise ValueError("Unknown coordinate scale. Confirm absolute XYZ with --confirm-level-zero")
    model = get_map(ids.pop(), target)
    if not mesh.valid.any():
        raise ValueError("No valid source vertices")
    if "bbox" in mesh.meta:
        raw = np.asarray(mesh.meta["bbox"], dtype=object)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in raw.ravel()):
            raise ValueError("Expected numeric XYZ bounds")
        bbox = np.asarray(raw, dtype=float)
        v = mesh.xyz[mesh.valid]
        if (
            bbox.shape != (2, 3)
            or not np.isfinite(bbox).all()
            or (v.min(axis=0) < bbox[0] - 0.01).any()
            or (v.max(axis=0) > bbox[1] + 0.01).any()
        ):
            raise ValueError("Coordinates disagree with the declared XYZ bounding box")
    for item in (mesh.meta, mesh.meta.get("meta", {})):
        for ctx in (item, item.get("coordinates", {})):
            if "pitch_um" in ctx and ctx["pitch_um"] != model["pitch_um"]:
                raise ValueError("Inconsistent voxel pitch")
    if not (mesh.valid & _inside(mesh.xyz, model["source_shape"])).any():
        raise ValueError("No valid vertices inside the source volume")
    provenance = {
        "input_sha256": hashes,
        "segment": segment,
        "frame_evidence": (
            "public file hashes"
            if pinned
            else "metadata"
            if declared and unit
            else "user-confirmed"
        ),
    }
    return mesh, model, provenance


def _preview(regions):
    """Write a lossless 1:1 UV diagnostic PNG without image runtime dependencies."""

    def block(name, data):
        return (
            struct.pack(">I", len(data))
            + name
            + data
            + struct.pack(">I", zlib.crc32(name + data) & 0xFFFFFFFF)
        )

    h, w = regions.shape
    head = struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0)
    raw = b"".join(b"\x00" + row.tobytes() for row in regions)
    return (
        b"\x89PNG\r\n\x1a\n"
        + block(b"IHDR", head)
        + block(b"PLTE", bytes.fromhex("".join(COLORS)))
        + block(b"IDAT", zlib.compress(raw, 9))
        + block(b"IEND", b"")
    )


def transfer_grid(mesh, model, method="auto", support_only=False):
    """Maintain UV indexing, preserve invalids and flag every omission and extrapolation."""
    valid = mesh.valid
    source = valid & _inside(mesh.xyz, model["source_shape"])
    if not source.any():
        raise ValueError("No valid vertices inside the source volume")
    p = predict(mesh.xyz[source], model, method)
    # Check bounds both before conversion and in the exact exported dtype.
    out = p.xyz.astype(np.float32)
    target = p.in_frame & _inside(out, model["target_shape"])
    supported = (p.depth >= 0) & (p.gap <= model["calibration"]["gap"][1])
    keep = target & supported if support_only else target
    if not keep.any():
        raise ValueError("No vertices remain under this policy")
    xyz = np.full_like(mesh.xyz, -1, dtype=np.float32)
    xyz[source] = np.where(keep[:, None], out, -1)
    mask = np.zeros_like(valid)
    mask[source] = keep
    regions = np.where(valid, 1, 0).astype(np.uint8)
    regions[source] = np.select(
        [~target, ~keep, ~supported, p.context < 1], [2, 6, 5, 4], default=3
    )
    weights = np.zeros_like(valid, dtype=np.float32)
    weights[source] = np.where(keep, p.wave_weight, 0)
    stats = {label: int((regions == i).sum()) for i, label in enumerate(REGIONS)}
    stats.update(
        valid_source=int(valid.sum()),
        in_source=int(source.sum()),
        in_target=int(target.sum()),
        retained=int(mask.sum()),
        new_wave_active=int((weights > 0).sum()),
    )
    return Mesh(xyz, mask, mesh.scale, {}), regions, weights, stats, p.method


def export_mesh(
    path,
    output,
    source=None,
    target=None,
    method="auto",
    support_only=False,
    confirm_level_zero=False,
):
    path, output = Path(path), Path(output)
    if output.exists() or output.is_symlink() or path.resolve() in output.resolve().parents:
        raise ValueError("Use a new destination outside the source mesh")
    mesh, model, provenance = load_source(path, source, target, confirm_level_zero)
    result, regions, weights, stats, choice = transfer_grid(mesh, model, method, support_only)
    legend = {str(i): {"label": n, "color": "#" + COLORS[i]} for i, n in enumerate(REGIONS)}
    receipt = dict(
        schema="scanpair.transfer.v1",
        version=model["version"],
        scroll=model["scroll"],
        acquisition=model["acquisition"],
        source_volume=model["source"],
        target_volume=model["target"],
        method=choice,
        decision=model["decision"],
        applied_method=applied_method(model, choice),
        map_sha256=model["sha256"],
        axis_order="XYZ",
        level=0,
        pitch_um=model["pitch_um"],
        support_only=bool(support_only),
        counts=stats,
        region_codes=legend,
        new_wave="wave_weight.tif is the applied new correction weight. Zero for other methods.",
        warning=CAUTION,
        **provenance,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".scanpair-") as d:
        ready = Path(d) / "result"
        receipt = write(ready, result, receipt)
        meta = json.loads((ready / "meta.json").read_text())
        coords = {"volume_uuid": model["target"], "scale_factor": 1}
        meta.update(coordinates=coords, pitch_um=model["pitch_um"], **coords)
        (ready / "meta.json").write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
        for name, data in (("region", regions), ("wave_weight", weights)):
            f = ready / (name + ".tif")
            tifffile.imwrite(f, data, metadata=None, photometric="minisblack")
            if not np.array_equal(data, tifffile.imread(f)):
                raise OSError(f"Readback failure in {name}")
        (ready / "preview.png").write_bytes(_preview(regions))
        check = read(ready)
        if (
            _declarations(check.meta) != (model["target"], True)
            or not np.array_equal(check.xyz, result.xyz)
            or not np.array_equal(check.valid, result.valid)
        ):
            raise OSError("Output frame or data changed on readback")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        os.rename(ready, output)
    return receipt
