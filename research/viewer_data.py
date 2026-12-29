"""Publish only bounded, native CT samples and the public source grids needed for interaction."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
from pathlib import Path

import numpy as np
from catalogue import ROOT, digest, write
from lock import unpack
from vc3d_roi import SITES

from scanpair.reconstruction import load_source

# Chosen after scoring to illustrate different outcomes, never to estimate a success rate.
CASES = [
    (
        "1447-1047",
        "Surface transfer",
        "The prior full map is closest here. Check XY first. The original trace appears to cross several visible layers.",
    ),
    (
        "0343-0892",
        "Surface gain",
        "The correction is active on this additional scroll. An ordinary miss becomes a hit.",
    ),
    (
        "0211-0886",
        "Typical surface",
        "A small error near the median for this surface. The calibration gate kept the ordinary fit.",
    ),
    (
        "0306B-0890",
        "Official comparison",
        "An exact official registration is available. The ordinary fit misses, while the official and guarded maps pass.",
    ),
    (
        "1447-1050",
        "High slices",
        "Outside the new calibration hull, the guarded option uses the ordinary field. The default is the prior full map.",
    ),
    (
        "1447-1070",
        "Boundary fallback",
        "Outside support, the guarded option falls back and misses. The prior full map passes. Check the broken layers closely.",
    ),
    (
        "1447-1079",
        "Surface loss",
        "The smooth fit is closer than both the guarded fit and the prior map. All three are within a voxel.",
    ),
    (
        "0268-0602",
        "Volume gain",
        "An interior improvement on a primary scroll. This is a CT block with no bundled surface.",
    ),
    (
        "1218-0594",
        "Largest increase",
        "The largest primary error increase. The guarded fit is 0.469 voxel worse, still within tolerance.",
    ),
    (
        "1447-0674",
        "Lost hit",
        "The only primary hit lost by the locked rule. The ordinary fit just passes and both nonlinear maps miss.",
    ),
    (
        "0191-0611",
        "Largest error",
        "Both predictions miss by 2.298 voxels. Check the image and the match itself before drawing a conclusion.",
    ),
]


def packed(out, path, raw):
    data = bytearray(gzip.compress(raw, compresslevel=7, mtime=0))
    data[9] = 255
    file = out / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data)
    return {
        "file": path,
        "sha256": digest(data),
        "bytes": len(data),
        "raw_sha256": digest(raw),
        "size": len(raw),
    }


def attach_section(site, folder, out):
    sid = site["id"]
    pin = ROOT / "data/sections" / (sid + ".json")
    if not pin.is_file():
        return
    meta = json.loads(pin.read_bytes())
    if meta != json.loads((folder / (sid + ".json")).read_bytes()):
        raise ValueError("The section input metadata changed for " + sid)
    data = np.load(folder / (sid + ".npz"), allow_pickle=False)
    names = ["A_xy", "C_xy"] + [
        method + "_" + kind for kind in ("vertices", "fiber") for method in meta["methods"]
    ]
    for name in names:
        if digest(data[name].tobytes()) != meta["arrays"][name]:
            raise ValueError(f"Mismatch in {sid} {name}")
    raw = b"".join(data[k].tobytes() for k in names)
    site["section"] = {k: meta[k] for k in ("methods", "side", "step", "radius", "area_mm2", "xy")}
    site["section"]["absent"] = [meta[side]["absent"] for side in "AC"]
    site["section"]["pixels"] = packed(out, f"sections/{sid}.bin", raw)


def build(cubes, meshes, out, sections):
    with (ROOT / "results/attempts.csv").open(newline="") as f:
        scores = {r["id"]: r for r in csv.DictReader(f)}
    hashes = {r["id"]: r for r in json.loads((ROOT / "data/captures.json").read_text())}
    data = {"schema": 1, "sites": [], "surfaces": {}}
    for sid, title, description in CASES:
        key = sid.split("-")[0]
        row = scores[sid]
        capture = hashes[sid]
        content = (cubes / f"{sid}.raw").read_bytes()
        if digest(content) != capture["raw_sha256"]:
            raise ValueError(f"Different raw bytes for {sid}")
        arr = np.frombuffer(content, "u1").reshape(2, 128, 128, 128)
        obs = unpack(ROOT / "data/observations" / f"{key}.json.gz")
        orig = next(x for x in obs["rows"] if x["id"] == sid)
        sub = arr[:, 40:88, 40:88, 40:88]
        if orig["hashes"] != [digest(v.tobytes()) for v in sub]:
            raise ValueError("Inner cube mismatch")
        # Keep the exact VC3D windows. Use tighter bounds elsewhere.
        margin = 0 if sid in SITES.get(key, []) else 16
        raw = arr[:, margin : 128 - margin, margin : 128 - margin, margin : 128 - margin].tobytes()
        assets = packed(out, f"ct/{sid}.bin", raw)
        segment = row["segment"] or None
        source = [float(row[axis]) for axis in "xyz"]
        uv = None
        if segment:
            mesh, model, prov = load_source(meshes / (segment + ".tifxyz"))
            if model["key"] != key or prov["segment"] != segment:
                raise ValueError("Wrong grid")
            uv = [int(row["u"]), int(row["v"])]
            np.testing.assert_array_equal(mesh.xyz[uv[1], uv[0]], source)
            if segment not in data["surfaces"]:
                buf = mesh.xyz.astype("<f4").tobytes()
                data["surfaces"][segment] = dict(
                    **packed(out, f"surfaces/{segment}.bin", buf),
                    scale=mesh.scale,
                    rows=len(mesh.valid),
                    cols=mesh.valid.shape[1],
                )
        data["sites"].append(
            {
                "id": sid,
                "key": key,
                "title": title,
                "description": description,
                "volume_site": segment is None,
                "segment": segment,
                "uv": uv,
                "source": source,
                "reference": orig["reference"],
                "origins": (np.asarray(capture["origins"]) + margin).tolist(),
                "side": 128 - 2 * margin,
                "filter_distance_vox": orig["disagreement"],
                "pixels": assets,
                "error_vox": {
                    tag: float(row[tag + "_vox"])
                    for tag in ("ordinary", "policy", "campbell", "official", "legacy", "affine")
                    if row.get(tag + "_vox")
                },
            }
        )
        if segment:
            info = data["sites"][-1]
            attach_section(info, sections, out)
            area = ROOT / "data/wide" / (sid + ".json")
            if area.is_file():
                record = json.loads(area.read_bytes())
                assert record["segment"] == segment and record["uv"] == uv
                info["wide_mm2"] = round(record["area_mm2"], 1)
            if sid == "1447-1047":
                info["inspection"] = (
                    "Check the original. Its contour crosses multiple visible layers in XY. "
                    "A close local match can carry this problem into C."
                )
            if sid in ("1447-1070", "1447-1050"):
                info["inspection"] = (
                    "This grid extends beyond the new calibration region. "
                    "Check the original contour and the gaps in both volumes."
                )
    write(out / "samples.json", data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cubes", type=Path, required=True)
    p.add_argument("--meshes", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--sections", type=Path, required=True)
    a = p.parse_args()
    build(a.cubes, a.meshes, a.out, a.sections)
