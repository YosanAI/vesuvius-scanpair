"""Offline replay of the frozen study and the published native examples.

Use --refit for the full calibration search. No credentials, CT cache or GPU needed.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RESULT = ROOT / "results"
LOCK = "d282c8d2c664a8d592b9d7dc9bf6f2e7725e3da4c8d81bc805452956ca0eecc4"
PUBLIC = ROOT.parent / "demo/public/transfer"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()


def compare(a, b, name, abs_tol=1e-7):
    """Check exact keys, classifications and order. Allow for floating point libraries."""
    if isinstance(a, dict):
        if not isinstance(b, dict) or a.keys() != b.keys():
            raise ValueError("Different keys at " + name)
        for k in a:
            compare(a[k], b[k], name + "." + k, abs_tol)
    elif isinstance(a, list):
        if not isinstance(b, list) or len(a) != len(b):
            raise ValueError("Different length at " + name)
        for i, (u, v) in enumerate(zip(a, b, strict=True)):
            compare(u, v, name + f"[{i}]", abs_tol)
    elif isinstance(a, float):
        if not math.isclose(a, b, rel_tol=2e-10, abs_tol=abs_tol):
            raise ValueError(f"Mismatch in {name} ({a!r}, {b!r})")
    elif a != b:
        raise ValueError(f"Mismatch in {name} ({a!r}, {b!r})")


def verify_csv(a, b):
    with a.open(newline="") as x, b.open(newline="") as y:
        for i, (r, s) in enumerate(zip(csv.reader(x), csv.reader(y), strict=True)):
            for u, v in zip(r, s, strict=True):
                if u == v:
                    continue
                compare(float(u), float(v), f"{a.name} line {i + 1}")


def run(script, *args):
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    subprocess.run(
        [sys.executable, str(ROOT / script), *map(str, args)], check=True, cwd=ROOT.parent, env=env
    )


def replay_calibration(out, workers):
    keys = json.loads((DATA / "lock.json").read_bytes())
    src = out / "input"
    src.mkdir()
    for k in keys:
        (src / f"{k}-cal.json").write_bytes(read(DATA / "calibration" / f"{k}.json.gz"))
    fitted = out / "fitted"
    run("select_models.py", "--input", src, "--out", fitted, "--workers", workers)
    relock = out / "relocked"
    run("lock.py", "--input", src, "--selection", fitted, "--out", relock)
    exact = 0
    for k in keys:
        for relative in ("selection/" + k + ".json", "predictions/" + k + ".json.gz"):
            saved = read(DATA / relative)
            fresh = read(relock / relative)
            if saved == fresh:
                exact += 1
            else:
                compare(json.loads(saved), json.loads(fresh), relative)
    print(
        f"Refit matches every locked choice and prediction. {exact} of {2 * len(keys)} files byte-identical after decompression."
    )


def verify_second_pass():
    """Check the exported second pass against the public measurement records."""
    pins = json.loads((RESULT / "raw-verification.json").read_bytes())
    keys = json.loads((DATA / "lock.json").read_bytes())
    assert len(pins) == len(keys) * 2
    assert {(v["pair"], v["stage"]) for v in pins} == {
        (k, t) for k in keys for t in ("cal", "test")
    }

    def canonical(obj):
        return digest(
            json.dumps(
                obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode()
        )

    for item in pins:
        folder = "calibration" if item["stage"] == "cal" else "observations"
        data = json.loads(read(DATA / folder / (item["pair"] + ".json.gz")))
        assert item["rows"] == len(data["rows"])
        assert item["pilots"] == len(data.get("pilots", []))
        records = data.get("pilots", []) + data["rows"]
        assert canonical([[r["id"], r["hashes"], r["status"]] for r in records]) == item["raw"]
        assert item["exact"] and canonical(data) == item["sorted_json"]
    print("All second-pass measurement digests match the distributed records.")


def replay_pixels():
    import numpy as np
    from matching import match

    sites = json.loads((PUBLIC / "samples.json").read_bytes())["sites"]
    for s in sites:
        tag = s["id"]
        obs = json.loads(read(DATA / "observations" / (s["key"] + ".json.gz")))["rows"]
        obs = next(row for row in obs if row["id"] == tag)
        item = s["pixels"]
        payload = (PUBLIC / item["file"]).read_bytes()
        raw = gzip.decompress(payload)
        if digest(payload) != item["sha256"] or digest(raw) != item["raw_sha256"]:
            raise ValueError("Corrupt paired CT at " + tag)
        side = s["side"]
        a = side // 2 - 24
        data = (
            np.frombuffer(raw, np.uint8)
            .reshape((2,) + (side,) * 3)[:, a : a + 48, a : a + 48, a : a + 48]
            .copy()
        )
        compare(obs["hashes"], [digest(v.tobytes()) for v in data], tag + " hashes")
        outcome = match(*data)
        for k, v in outcome.items():
            compare(obs[k], v, tag + " " + k)
        # The evaluated displacement is relative to the two integer crop origins.
        corrected = np.array(s["source"]) + np.subtract(*s["origins"][::-1]) + outcome["shift"]
        compare(s["reference"], corrected.tolist(), tag + " reference")
    print(
        f"Re-matched {len(sites)} public CT pairs from native bytes, including both filters and directions."
    )


def replay(out, refit, workers):
    if not __debug__:
        raise RuntimeError("Use regular Python without -O so that checks execute")
    if digest((DATA / "lock.json").read_bytes()) != LOCK:
        raise ValueError("The prediction lock changed")
    if refit:
        replay_calibration(out, workers)
        run("villa_fit.py", "--out", out, "--workers", workers)
        for filename in ("villa.csv", "villa-attempts.csv"):
            verify_csv(RESULT / filename, out / filename)
    verify_second_pass()
    run("check.py")
    run("score.py", "--out", out)
    run("sparse.py", "--out", out / "campbell.csv")
    run("comparisons.py", "--source", out if refit else RESULT, "--out", out)
    if not refit:
        (out / "villa-attempts.csv").write_bytes((RESULT / "villa-attempts.csv").read_bytes())
    run("diagnostics.py", "--source", out, "--out", out)
    for filename in ("per-scroll.csv", "strata.csv", "tolerances.csv", "gates.csv"):
        verify_csv(RESULT / filename, out / filename)
    compare(
        json.loads(read(RESULT / "comparisons.json")),
        json.loads(read(out / "comparisons.json")),
        "comparisons",
    )
    run("matching.py", out / "synthetic.json")
    run("continuity.py", "--out", out / "continuity.csv")
    for name in ("attempts", "metrics", "per-pair", "campbell", "continuity"):
        verify_csv(RESULT / (name + ".csv"), out / (name + ".csv"))
    compare(
        json.loads(read(RESULT / "report.json")), json.loads(read(out / "report.json")), "report"
    )
    compare(
        json.loads(read(DATA / "synthetic.json")),
        json.loads(read(out / "synthetic.json")),
        "synthetic",
    )
    replay_pixels()
    run("vc3d_check.py")
    print(
        "Verified frozen selection, all site scores, sparse check, synthetic controls and continuity."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refit",
        action="store_true",
        help="repeat all nested calibration selection and prediction",
    )
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=2)
    parser.add_argument(
        "--out", type=Path, help="new directory for replay products, otherwise temporary"
    )
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(exist_ok=False, parents=True)
        replay(args.out.resolve(), args.refit, args.workers)
    else:
        with TemporaryDirectory() as folder:
            replay(Path(folder), args.refit, args.workers)
