"""Build portable exact-pair maps from locked calibration and the release safety decision."""

from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

from catalogue import BUCKET, CAMPBELL, CATALOG, ROOT, digest, write
from fit import fit, load_controls
from lock import release, unpack

from scanpair.transforms import _Reconstruction, resource


def full_field():
    """Include every coefficient of the historical C→A field, including the XYZ lattice."""
    field = _Reconstruction()
    d = field.params
    grid = d["grid"]
    return {
        "operation": "invert-full-field",
        "sha256_npz": digest(resource("reconstruction.npz").read_bytes()),
        "inverse_affine": field.inv.tolist(),
        **{k: v.tolist() for k, v in d.items() if k != "grid"},
        "grid_shape": list(grid.shape),
        "grid_xyz_i16le_base64": base64.b64encode(grid.astype("<i2").tobytes()).decode(),
    }


def build(out):
    index = {"schema": "scanpair.index.v1", "version": "2.0.0", "pairs": {}, "meshes": {}}
    windows = {}
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    report = json.loads((ROOT / "results/report.json").read_text())
    frozen = json.loads((ROOT / "data/lock.json").read_text())
    out.mkdir(parents=True, exist_ok=True)
    for key, pair in pairs.items():
        info = json.loads((ROOT / "data/selection" / f"{key}.json").read_text())
        raw = unpack(ROOT / "data/calibration" / f"{key}.json.gz")
        windows[key] = {"seed": raw["plan"]["seed"], "A": pair["A"], "C": pair["C"]}
        m = release(pair, key, info, raw)
        x, y, *_ = load_controls(raw)
        m["methods"]["affine"] = fit(x, y, {"lam": None, "aspect": 1.0})
        if key == "1447":
            m["methods"]["legacy"] = full_field()
        m["source_url"] = BUCKET + pair["A"]["path"]
        m["target_url"] = BUCKET + pair["C"]["path"]
        m["direction"] = "A-to-C"
        m["axis_order"] = "XYZ"
        m["calibration_pins"] = dict(frozen[key], catalog_decoded=CATALOG)
        if "campbell" in m["sources"]:
            m["sources"]["campbell"]["url"] = (
                CAMPBELL + pair["scroll"] + "/" + pair["campbell"]["file"]
            )
        if "official" in m["sources"]:
            m["sources"]["official"]["url"] = (
                BUCKET + pair["scroll"] + "/transforms/" + pair["official"]["file"]
            )
        m["selection"] = {
            k: info[k]
            for k in (
                "accepted",
                "distinct_z",
                "sectors",
                "turns",
                "uncertainty_um",
                "failures",
                "missing",
            )
        }
        m["selected"] = report[key]["release"]
        m["study"] = "primary" if pair["primary"] else "additional"
        m["interpretation"] = (
            "Calibration support describes the new fit only. Outside support is extrapolation. "
            "No inference of CT signal, correspondence, reading or label eligibility. "
            "The full historical map when present has a different and incompletely documented fit."
        )
        m["evaluation"] = {}
        for cohort in ("volume", "mesh"):
            metrics = report[key]["results"].get(cohort)
            if not metrics:
                continue
            m["evaluation"][cohort] = {
                name: {k: r[k] for k in ("attempts", "refs", "hits", "p95_um", "worst_um")}
                for name, r in metrics.items()
                if name in set(m["methods"]) | {"policy"}
            }
        data = (
            json.dumps(m, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
        ).encode()
        (out / f"{key}.json").write_bytes(data)
        ident = {
            k: m[k]
            for k in (
                "scroll",
                "source",
                "target",
                "source_shape",
                "target_shape",
                "acquisition",
                "pitch_um",
                "decision",
                "selected",
                "study",
            )
        }
        index["pairs"][key] = dict(
            ident, sha256=digest(data), bytes=len(data), methods=list(m["methods"])
        )
        for sid, mesh in pair["meshes"].items():
            if sid in index["meshes"]:
                raise ValueError("Ambiguous surface ID")
            index["meshes"][sid] = dict(pair=key, **mesh)
    write(out / "index.json", index)
    write(out / "windows.json", windows)
    print(
        f"{len(pairs)} maps, {len(index['meshes'])} pinned sources. Index SHA-256 {digest((out / 'index.json').read_bytes())}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    build(parser.parse_args().out)
