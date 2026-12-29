"""Serialize controls, deterministic models and fixed test predictions prior to scoring."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from catalogue import ROOT, digest, write
from fit import domain, fit, load_controls, ordinary, wave_search, wrong

from scanpair.reconstruction_model import evaluate, support
from scanpair.transforms import _Reconstruction


def pack(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
    path.write_bytes(gzip.compress(text.encode(), compresslevel=7, mtime=0))
    return digest(text.encode())


def unpack(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def coefficients(x, y, choice):
    return fit(x, y, choice["ordinary"]), fit(x, y, choice["ordinary"], choice["wave"]), domain(x)


def policy(x, y, choice, p):
    base, wave, hull = coefficients(x, y, choice)
    ordinary_q = evaluate(p, base)
    weight = support(p, hull)[2] if choice["selected"] == "periodic" else np.zeros(len(p))
    return ordinary_q + weight[:, None] * (evaluate(p, wave) - ordinary_q)


def release(pair, key, info, raw):
    x, y, _, _, _ = load_controls(raw)
    simple, periodic, cal = coefficients(x, y, info)
    methods = {"ordinary": simple}
    if info["selected"] == "periodic":
        methods["periodic"] = periodic
    for k in ("campbell", "official"):
        if k in pair:
            methods[k] = {"matrix": pair[k]["matrix"]}
    if key == "1447":
        methods["legacy"] = {"inverse": "reconstruction.npz"}
    return {
        "schema": "scanpair.reconstruction.v1",
        "version": "2.0.0",
        "scroll": pair["scroll"],
        "acquisition": pair["acquisition"],
        "source": pair["A"]["id"],
        "target": pair["C"]["id"],
        "source_shape": pair["A"]["shape"],
        "target_shape": pair["C"]["shape"],
        "coordinates": "XYZ voxel centres",
        "level": 0,
        "scale_factor": 1,
        "pitch_um": pair["pitch"],
        "decision": info["selected"],
        "calibration": cal,
        "methods": methods,
        "validation": {k: v["scores"] for k, v in info["cv"].items()},
        "notice": "CC BY-NC 4.0. See NOTICE.md. No tissue or sheet guarantee.",
        "sources": {k: pair[k] for k in ("campbell", "official") if k in pair},
    }


def predictions(key, pair, raw, info):
    sites = [s for s in raw["plan"]["sites"] if s["kind"] not in ("local", "broad")]
    p = np.asarray([s["xyz"] for s in sites])
    x, y, _, boxes, local = load_controls(raw)
    ordinary_model, wave, cal = coefficients(x, y, info)
    baseline = evaluate(p, ordinary_model)
    full = evaluate(p, wave)
    dep, gap, weight = support(p, cal)
    interior = (dep >= 0) & (gap <= 1900)

    def trial(config, w=None):
        return evaluate(p, fit(x, y, config, w))

    rule = info["wave"]
    est = {
        "ordinary": baseline,
        "wave": full,
        "affine": trial({"lam": None, "aspect": 1.0}),
        "spline": trial(info["spline"]),
        "spline_wave": trial(info["spline"], rule),
        "opposite": trial(info["ordinary"], dict(rule, hand=-rule["hand"])),
        "wrong": trial(info["ordinary"], wrong(rule)),
        "taper": baseline + weight[:, None] * (full - baseline),
        "hard": np.where(interior[:, None], full, baseline),
    }
    active = info["selected"] == "periodic"
    est["policy"] = est["taper"] if active else est["ordinary"]
    est["broad_only"] = (
        policy(x[~local], y[~local], info["broad_only"], p) if local.any() else est["policy"]
    )
    axis = np.array(pair["A"]["shape"][:2]) * 0.5
    half = np.arange(0, len(x), 2)
    conf, _ = ordinary(x[half], y[half], boxes[half], axis)
    lighter = wave_search(x[half], y[half], axis, axis.mean() / 2)
    est["half_ordinary"] = evaluate(p, fit(x[half], y[half], conf))
    est["half_wave"] = evaluate(p, fit(x[half], y[half], conf, lighter))
    for name in ("campbell", "official"):
        if name in pair:
            est[name] = evaluate(p, pair[name])
    if key == "1447":
        est["legacy"] = _Reconstruction().inverse(p)
    rows = []
    for i, s in enumerate(sites):
        dest = {}
        for name, pos in est.items():
            pt = pos[i]
            good = np.all(pt >= 0) and np.all(pt <= np.array(pair["C"]["shape"]) - 1)
            dest[name] = pt.tolist() if good else None
        for tag in ("ordinary", "wave"):
            dest[tag + "_masked"] = dest[tag] if interior[i] else None
        rows.append(
            {
                "id": s["id"],
                "hull": float(dep[i]),
                "gap": float(gap[i]),
                "weight": float(weight[i]),
                "inside": bool(interior[i]),
                "predictions": dest,
            }
        )
    return {"half_config": conf, "half_wave": lighter, "rows": rows}


def lock(keys, src, selection, out):
    manifest = {}
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    for k in keys or pairs:
        raw = json.loads((src / (k + "-cal.json")).read_text())
        info = json.loads((selection / (k + ".json")).read_text())
        pred = predictions(k, pairs[k], raw, info)
        count = len(pred["rows"])
        rawhash = pack(out / "calibration" / (k + ".json.gz"), raw)
        predhash = pack(out / "predictions" / (k + ".json.gz"), pred)
        write(out / "selection" / (k + ".json"), info)
        manifest[k] = {
            "calibration": rawhash,
            "predictions": predhash,
            "selection": digest((out / "selection" / (k + ".json")).read_bytes()),
            "test_n": count,
            "choice": info["selected"],
        }
        print(k, info["selected"], count, predhash[:12], flush=True)
    write(out / "lock.json", manifest)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--input", type=Path, required=True)
    a.add_argument("--selection", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("keys", nargs="*")
    args = a.parse_args()
    lock(args.keys, args.input, args.selection, args.out)
