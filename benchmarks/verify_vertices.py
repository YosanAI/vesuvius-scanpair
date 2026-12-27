"""Check a stratified sample of stored mask observations against native A and B.

The default reads one vertex per nonempty signal/height/presence class on
each trace. These spot checks supplement the full offline mask replay.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from metrics import ROOT
from public import Public, require

from scanpair import A, B, volumes
from scanpair.trace import transfer


def choose(count=1):
    tests = {}
    with np.load(ROOT / "vertex_samples.npz", allow_pickle=False) as z:
        for segment in sorted(z.files):
            obs = z[segment].T
            flags = (obs > 0).astype("u1") @ np.array([1, 2, 4, 8, 16])
            selected = []
            for k in np.unique(flags):
                rows = np.flatnonzero(flags == k)
                for group in np.array_split(rows, min(count, len(rows))):
                    i = group[len(group) // 2]
                    selected.append([int(i), obs[i].tolist()])
            tests[segment] = selected
    return tests


def verify(source, tests):
    n = absent = retained = 0
    for segment, rows in tests.items():
        src = source.original(segment)
        dst, _ = transfer(src, segment, frame_only=True)
        target = source.mesh(segment, "direct")
        xyz = [m.xyz[dst.valid] for m in (src, dst)]
        keep = target.valid[dst.valid]
        for i, expected in rows:
            measured = [0] * 5
            for k, volume in enumerate([A, B]):
                p = np.rint(xyz[k][i]).astype(int)
                events = []
                value = volumes.crop(volume, p, p + 1, workers=1, audit=events.append)
                measured[k] = int(value.item())
                measured[k + 2] = int(events[0]["sha256"] is not None)
                absent += 1 - measured[k + 2]
            measured[4] = int(not 1503.5 <= xyz[0][i, 2] <= 23199.5)
            require(measured == expected, f"Native observation differs at {segment} row {i}")
            good = bool(measured[0] and measured[1] and not measured[4])
            require(good == keep[i], f"Mask differs at {segment} row {i}")
            n += 1
            retained += int(good)
        print(segment, len(rows), "vertices checked", flush=True)
    return {
        "segments": len(tests),
        "vertices": n,
        "kept": retained,
        "absent_native_tiles_at_samples": absent,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--cache", type=Path, default=ROOT.parent / "cache", help="Cache for verified mesh files"
    )
    p.add_argument("--per-class", type=int, choices=range(1, 5), default=1)
    args = p.parse_args()
    print(verify(Public(args.cache), choose(args.per_class)))
