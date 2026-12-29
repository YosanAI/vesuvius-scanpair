"""Build a source-only sampling frame from level 6. No paired CT is used."""

import argparse
import itertools
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from scanpair.native import TOTAL, Reader, a_hash

ROOT = Path(__file__).resolve().parent


def mask(key, pair, cache, offline):
    r = Reader(pair["A"], cache, level=6, offline=offline)
    shape = r.shape[::-1]
    a = np.zeros(shape, "u1")
    keys = itertools.product(*(range((n + 63) // 64) for n in shape))
    for k in keys:
        tile = r.tile(k)
        if tile is None:
            continue
        origin = np.array(k) * 64
        size = np.minimum(shape - origin, 64)
        a[tuple(slice(i, i + n) for i, n in zip(origin, size, strict=True))] = tile[
            tuple(slice(n) for n in size)
        ]
    return a


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    pairs = json.loads((ROOT / "data/pairs.json").read_text())

    def job(k):
        x = mask(k, pairs[k], a.cache, a.offline)
        np.save(a.out / (k + ".npy"), x, allow_pickle=False)
        positive = x[x > 0]
        print(
            k,
            x.shape,
            len(positive),
            np.percentile(positive, [5, 15, 50, 85, 98]),
            TOTAL,
            flush=True,
        )
        return k, {"shape_zyx": list(x.shape), "sha256": a_hash(x)}

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        manifest = dict(pool.map(job, pairs))
    (a.out / "frame.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
