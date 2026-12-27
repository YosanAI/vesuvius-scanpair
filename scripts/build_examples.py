"""Reproduce the small static viewer files from pinned PHerc1447 inputs."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from scanpair import A, B
from scanpair.pair import demo
from scanpair.trace import credit, segment_record
from scanpair.transforms import METHODS
from scanpair.volumes import PITCH, URLS, array_hash, sha

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from metrics import evaluate, guard, records, score
from public import Public, require

CASES = {
    "R09.0": (
        "Typical",
        "Near the median texture gain over the spline. The bright nodule makes a useful landmark.",
    ),
    "R08.1": (
        "Depth gain",
        "The direct map finds all 28 intended layers. The spline finds one. The route through C also finds all 28.",
    ),
    "R04.2": (
        "Depth miss",
        "The direct map finds only two intended layers. Its 26 other matches are one layer away. Look closely at the alternating ridges.",
    ),
    "R11.0": (
        "Texture loss",
        "The spline and the route through C both have higher texture correlation here. All three find the same 28 depths.",
    ),
    "R02.0": (
        "Mixed result",
        "The largest texture gain over the spline still gives just one exact depth match with the direct map.",
    ),
    "edge": (
        "Mask edge",
        "The reference crop has partial support. At X 1663, Y 2139 on layer 15, A is 132 and B is 138. This crop is outside the benchmark.",
    ),
}


def encode(root, name, pixels, mesh, extras=()):
    grid = np.ascontiguousarray(mesh.xyz, dtype="<f4")
    data = pixels.tobytes() + grid.tobytes() + b"".join(a.astype("u1").tobytes() for a in extras)
    packed = gzip.compress(data, compresslevel=7, mtime=0)
    fn = f"{name}.bin"
    (root / fn).write_bytes(packed)
    return {
        "file": fn,
        "bytes": len(packed),
        "sha256": sha(packed),
        "pixels": array_hash(pixels),
        "grid": array_hash(grid),
    }


def assemble(source, destination):
    scores = np.load(ROOT / "benchmarks/scores.npz", allow_pickle=False)
    sites = records("windows")
    out = Path(destination)
    out.mkdir(exist_ok=True, parents=True)
    all_cases = []
    for key, (name, note) in CASES.items():
        is_edge = key == "edge"
        if is_edge:
            pair = demo()
            segment = pair.metadata["segment"]
            box = pair.metadata["box_xywh"]
            original = pair.original
            targets = {"direct": pair.transferred}
            images = pair.images
            seen = pair.present
            interior = np.zeros(seen.shape, bool)
            stats = {}
        else:
            idx = next(i for i, t in enumerate(sites) if t["id"] == key)
            row = sites[idx]
            segment, box = row["segment"], row["box"]
            original = source.original(segment)
            targets = {m: source.mesh(segment, m) for m in METHODS}
            images, seen = source.window(row)
            require(
                array_hash(images[0]) == row["A"] and array_hash(seen) == row["A_present"],
                "A inputs",
            )
            mats, cov, lat = score(images, seen)
            require(
                np.max(abs(mats - scores["matrices"][idx])) < 3e-10
                and np.array_equal(cov, scores["coverage"][idx])
                and np.allclose(lat, scores["lateral"][idx], rtol=0, atol=3e-10),
                "Different score",
            )
            _, interior = guard(images, seen)
            stats = {}
            for j, method in enumerate(METHODS):
                ref = row["methods"][method]
                require(
                    array_hash(images[j + 1]) == ref["pixels"]
                    and array_hash(targets[method].xyz) == ref["grid"]
                    and array_hash((images[j + 1] > 0).astype("u1") * 255) == ref["mask"],
                    "Different B samples",
                )
                scorecard = evaluate(mats[j : j + 1, 0])
                stats[method] = {
                    "texture": scorecard["texture"],
                    "forward": scorecard["forward"]["exact"],
                    "reverse": scorecard["reverse"]["exact"],
                    "best": mats[j, 0].argmax(1).tolist(),
                }
        record = segment_record(segment)
        path = out / key
        path.mkdir(exist_ok=True)
        files = {"original": encode(path, "original", images[0], original, [seen, interior])}
        for j, (method, mesh) in enumerate(targets.items()):
            files[method] = encode(path, method, images[j + 1], mesh)
        sample = images[0, 15].astype(float)
        thumb = Image.fromarray(np.clip((sample - 25) * 1.75, 0, 255).astype("u1"))
        thumb.resize((96, 96), Image.Resampling.LANCZOS).save(path / "preview.png", optimize=True)
        print(f"{key} {segment} {box} {int(interior.sum())} analysis pixels", flush=True)
        all_cases.append(
            {
                "id": key,
                "title": name,
                "note": note,
                "segment": segment,
                "box": box,
                "shape": record["shape"],
                "scale": 0.05,
                "files": files,
                "methods": stats,
                "analysisPixels": int(interior.sum()),
                "source": record["surface"],
                "trace": record["files"]["meta.json"]["url"],
                "credit": credit(segment),
            }
        )
    index = {
        "schema": 1,
        "volumes": [A, B],
        "pitch": [PITCH[A], PITCH[B]],
        "native": URLS[B],
        "license": "https://creativecommons.org/licenses/by-nc/4.0/",
        "examples": all_cases,
    }
    (out / "cases.json").write_text(json.dumps(index, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=ROOT / "cache")
    p.add_argument(
        "--offline", action="store_true", help="use previously downloaded raw inputs only"
    )
    p.add_argument("--out", type=Path, required=True, help="new destination directory")
    a = p.parse_args()
    if a.out.exists() or a.out.is_symlink():
        p.error("Choose a new output directory")
    assemble(Public(a.cache, offline=a.offline), a.out)
