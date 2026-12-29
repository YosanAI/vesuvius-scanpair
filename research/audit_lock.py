"""Independent holdout checks. No final outcomes or proposed method errors needed."""

import argparse
import gzip
import json
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np
from design import prior


def load(path, expected):
    data = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"Digest mismatch: {path}")
    return json.loads(data)


def grid(box):
    return set(product(*(range(a // 64, (b + 63) // 64) for a, b in zip(*box, strict=True))))


def audit(d):
    dataset = json.loads((d / "pairs.json").read_text())
    manifest = json.loads((d / "lock.json").read_text())
    assert set(dataset) == set(manifest)
    total = 0
    n = 0
    for key, pair in dataset.items():
        hashes = manifest[key]
        raw = load(d / "calibration" / (key + ".json.gz"), hashes["calibration"])
        pred = load(d / "predictions" / (key + ".json.gz"), hashes["predictions"])
        info = load(d / "selection" / (key + ".json"), hashes["selection"])
        plan = raw["plan"]
        train = [v for v in plan["sites"] if v["kind"] in ("broad", "local")]
        test = [v for v in plan["sites"] if v["kind"] not in ("broad", "local")]
        assert len({s["id"] for s in plan["sites"]}) == len(plan["sites"])
        assert len({tuple(s["xyz"]) for s in plan["sites"]}) == len(plan["sites"])
        assert [s["id"] for s in test] == [s["id"] for s in pred["rows"]]
        assert [s["id"] for s in train] == [s["id"] for s in raw["rows"]]
        assert len(test) == hashes["test_n"]
        assert info["selected"] == hashes["choice"]
        for tag in ("height", "angle", "high"):
            assert sum(s["kind"] == tag for s in test) == 72
        for i in (0, 1):
            control = set().union(*(grid(r["boxes"][i]) for r in train + raw["pilots"]))
            held = set().union(*(grid(r["boxes"][i]) for r in test))
            padded = {
                (x + dx, y + dy, z + dz)
                for x, y, z in control
                for dx, dy, dz in product((-1, 0, 1), repeat=3)
            }
            assert not (held & padded), key
            lim = pair["A"]["shape"][2] * 2 / 3
            if i:
                lim += np.polyval(plan["seed"], lim) - 80
            assert (max(z for _, _, z in control) + 1) * 64 < lim
        old = prior(key, pair)
        for s in test:
            lo, hi = s["boxes"][0]
            overlap = np.all((old[:, 0] < hi) & (old[:, 1] > lo), axis=1)
            assert not overlap.any(), s["id"]
        total += len(test)
        n += sum(s["kind"] != "mesh" for s in test) if pair["primary"] else 0
        print(key, info["selected"], len(train), len(test), len(old))
    assert n == 2160
    print("Held-out attempts", total, "primary", n)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--data", type=Path, default=Path(__file__).resolve().parent / "data")
    audit(a.parse_args().data)
