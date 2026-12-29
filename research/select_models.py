"""Fit broad and locally augmented controls. Never read final-reference files."""

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from catalogue import ROOT, write
from fit import load_controls, select


def train(task):
    src, out, key, pair = task
    raw = json.loads((src / (key + "-cal.json")).read_text())
    x, y, u, boxes, local = load_controls(raw)
    start = time.time()
    info = select(x, y, u, boxes, pair)
    if local.any():
        t = ~local
        info["broad_only"] = select(x[t], y[t], u[t], boxes[t], pair)
    write(out / (key + ".json"), info)
    print(
        key,
        len(x),
        info["selected"],
        info["wave"]["period"],
        info["wave"]["hand"],
        info["ordinary"],
        info["missing"],
        info["failures"],
        round(time.time() - start, 1),
        flush=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys", nargs="*")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args()
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(train, [(args.input, args.out, k, pairs[k]) for k in args.keys or pairs]))


if __name__ == "__main__":
    main()
