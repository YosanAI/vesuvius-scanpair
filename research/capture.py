"""Capture a small pair of unwarped, native CT cubes at a previously selected site."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np

from scanpair.native import Reader, a_hash, sha

ROOT = Path(__file__).resolve().parent


def capture(site, pair, cache, out, side=128, offline=False):
    out.mkdir(exist_ok=True, parents=True)
    result = {"id": site["id"], "origins": [], "sha256": [], "side": side}
    cubes = []
    for label, box in zip(("A", "C"), site["boxes"], strict=True):
        r = Reader(pair[label], cache, offline=offline)
        mid = np.array(box).mean(axis=0).astype(int)
        lo, hi = mid - side // 2, mid + side // 2
        keys = list(product(*(range(i, j) for i, j in zip(lo[::-1] // 64, (hi[::-1] + 63) // 64))))
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(r.tile, keys))
        data, absent = r.crop(lo, hi)
        if absent:
            raise ValueError(f"{site['id']} missing CT tiles")
        result["origins"].append(lo.tolist())
        result["sha256"].append(a_hash(data))
        cubes.append(data)
    raw = np.stack(cubes).tobytes()
    name = site["id"]
    (out / (name + ".raw")).write_bytes(raw)
    result["raw_sha256"] = sha(raw)
    (out / (name + ".json")).write_text(json.dumps(result, indent=2) + "\n")
    print(name, result["raw_sha256"], flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plans", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--offline", action="store_true")
    p.add_argument("ids", nargs="+")
    a = p.parse_args()
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    for name in a.ids:
        key = name.split("-")[0]
        rec = json.loads((a.plans / (key + "-plan.json")).read_text())
        site = next(v for v in rec["sites"] if v["id"] == name)
        capture(site, pairs[key], a.cache, a.out, offline=a.offline)


if __name__ == "__main__":
    main()
