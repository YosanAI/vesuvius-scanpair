"""Collect reproducible native-patch references independently of the fitted maps."""

import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from matching import match, scout

from scanpair.native import TOTAL, Reader, a_hash

ROOT = Path(__file__).resolve().parent


def centre(site):
    # For off-tile vertices measure displacement around the nearest half-integer.
    return np.floor(site["xyz"]).astype(int) + 0.5


def region(site, offset=0, extra=0):
    mid = centre(site) + np.array([0, 0, offset])
    start = (mid + 0.5).astype(int)
    half = np.array([24, 24, 24 + extra])
    return np.array([start - half, start + half])


def tiles(box):
    lo, hi = box
    return np.array([lo // 64 * 64, (hi + 63) // 64 * 64])


def readpair(readers, boxes):
    a, c = (r.crop(*box) for r, box in zip(readers, boxes, strict=True))
    return a[0], c[0], {"hashes": [a_hash(a[0]), a_hash(c[0])], "absent": [a[1], c[1]]}


def pilot_job(readers, site):
    boxes = [region(site), region(site, 0, 128)]
    a, c, info = readpair(readers, boxes)
    status, d, details = scout(a, c)
    return dict(
        id=site["id"],
        xyz=site["xyz"],
        boxes=[b.tolist() for b in boxes],
        status=status,
        offset=d,
        **details,
        **info,
    )


def fit_seed(pilots):
    valid = np.array([[row["xyz"][2], row["offset"][2]] for row in pilots if row["status"] == "ok"])
    if len(valid) < 5:
        raise ValueError(f"Only {len(valid)} reliable pilots")
    z, d = valid.T
    # Robust pairwise slope, then least squares on inliers. Coarse search only.
    i, j = np.where(z[:, None] - z[None, :] > np.ptp(z) * 0.28)
    slope = np.median((d[i] - d[j]) / (z[i] - z[j]))
    bias = np.median(d - slope * z)
    keep = abs(d - bias - slope * z) <= 4
    if keep.sum() < 5:
        raise ValueError("Insufficient pilot consensus")
    beta = np.polyfit(z[keep], d[keep], 1)
    if abs(beta[0]) > 0.009 or abs(beta[1]) > 120:
        raise ValueError("Pilot solution outside expected window")
    return beta.tolist()


def check_gap(test, controls, buffer=64):
    """Minimum separation on some axis in BOTH grids, including complete native chunks."""
    if not len(test) or not len(controls):
        return
    a, b = np.asarray(test), np.asarray(controls)
    for g in range(2):
        delta = np.maximum(a[:, None, g, 0] - b[None, :, g, 1], b[None, :, g, 0] - a[:, None, g, 1])
        if np.any(np.max(delta, axis=-1) < buffer):
            bad = np.argwhere(np.max(delta, axis=-1) < buffer)
            raise ValueError(f"{len(bad)} insufficiently separated sites in grid {g}: {bad[:3]}")


def plan(design, pilots, pair):
    beta = fit_seed(pilots)
    sites = []
    ctrl = [[tiles(np.array(b)) for b in p["boxes"]] for p in pilots]
    held = []
    for s in design["sites"]:
        shift = round(float(np.polyval(beta, centre(s)[2])))
        b = [region(s), region(s, shift)]
        chunks = [tiles(k) for k in b]
        for which, box in zip(("A", "C"), b, strict=True):
            if np.any(box[0] < 0) or np.any(box[1] > pair[which]["shape"]):
                raise ValueError(f"Invalid patch frame {s}")
        if s["kind"] in ("broad", "local"):
            ctrl.append(chunks)
        else:
            held.append(chunks)
        sites.append(dict(s, boxes=[k.tolist() for k in b]))
    # A projected C coordinate can differ from nominal Z; retain a further safety margin.
    z0 = pair["A"]["shape"][2] * 2 / 3
    if (
        max(row[0][1, 2] for row in ctrl) >= z0
        or max(row[1][1, 2] for row in ctrl) >= z0 + np.polyval(beta, z0) - 80
    ):
        raise ValueError("Calibration reaches excluded third")
    # The target seed can put one Z edge into a new tile. Drop conflicting
    # calibration proposals before any fine measurement, never move a test.
    check_gap(held, ctrl[: len(pilots)])
    omitted = []
    kept = []
    grid = np.asarray(held)
    for s in sites:
        if s["kind"] in ("broad", "local"):
            chunks = np.array([tiles(np.asarray(b)) for b in s["boxes"]])
            gaps = np.maximum(
                grid[:, :, 0] - chunks[None, :, 1], chunks[None, :, 0] - grid[:, :, 1]
            )
            if (gaps.max(axis=2) < 64).any():
                if s.get("pilot"):
                    raise ValueError("Pilot conflict")
                omitted.append(s["id"])
                continue
        kept.append(s)
    if omitted:
        design["frame"]["omitted_calibration"] = omitted
    check_gap(
        held,
        [
            [tiles(np.asarray(b)) for b in s["boxes"]]
            for s in kept
            if s["kind"] in ("broad", "local")
        ],
    )
    return {"key": design["key"], "seed": beta, "frame": design["frame"], "sites": kept}


def measure(readers, s):
    a, c, info = readpair(readers, s["boxes"])
    result = match(a, c)
    if result["status"] == "ok":
        integer = np.subtract(s["boxes"][1][0], s["boxes"][0][0])
        result["reference"] = (np.array(s["xyz"]) + integer + result["shift"]).tolist()
    return dict(id=s["id"], **result, **info)


def collect(args, pairs, key):
    pair = pairs[key]
    start = time.monotonic()
    readers = None
    out = args.out
    out.mkdir(exist_ok=True, parents=True)

    def run(label, sites, worker):
        nonlocal readers
        dst = out / (key + "-" + label + ".jsonl")
        signature = dst.with_suffix(".sha256")
        checksum = hashlib.sha256(json.dumps([pair, sites], sort_keys=True).encode()).hexdigest()
        if dst.exists() or signature.exists():
            if not signature.exists() or checksum != signature.read_text().strip():
                raise RuntimeError("The frame or addresses changed. Use a fresh --out.")
        else:
            signature.write_text(checksum + "\n")
        rows = [json.loads(t) for t in dst.read_text().splitlines()] if dst.exists() else []
        if [r["id"] for r in rows] != [s["id"] for s in sites[: len(rows)]]:
            raise RuntimeError("Resume ID mismatch")
        if len(rows) < len(sites) and readers is None:
            readers = [Reader(pair[k], args.cache, offline=args.offline) for k in "AC"]
        with dst.open("a") as f, ThreadPoolExecutor(args.workers) as pool:
            for r in pool.map(lambda s: worker(readers, s), sites[len(rows) :]):
                f.write(json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n")
                f.flush()
                rows.append(r)
                if len(rows) % 100 == 0:
                    print(
                        key,
                        label,
                        len(rows),
                        round(time.monotonic() - start),
                        "s",
                        TOTAL,
                        flush=True,
                    )
        print(
            key,
            label,
            len(rows),
            sum(r["status"] == "ok" for r in rows),
            "ok",
            round(time.monotonic() - start, 1),
            "s",
            TOTAL,
            flush=True,
        )
        return rows

    if args.stage in ("calibrate", "pilot"):
        design = json.loads((args.design / (key + ".json")).read_text())
        pilots = run("pilot", [s for s in design["sites"] if s.get("pilot")], pilot_job)
        spec = plan(design, pilots, pair)
        print(key, "seed", spec["seed"], flush=True)
        (out / (key + "-plan.json")).write_text(json.dumps(spec, separators=(",", ":")) + "\n")
        if args.stage == "pilot":
            return
    else:
        spec = json.loads((args.design / (key + "-plan.json")).read_text())
    cal = args.stage == "calibrate"
    sites = [s for s in spec["sites"] if (s["kind"] in ("broad", "local")) == cal]
    label = "cal" if cal else "test"
    rows = run(label, sites, measure)
    record = {"pilots": pilots, "plan": spec, "rows": rows} if cal else {"rows": rows}
    # Write the exact interchange file used by select_models, lock and score.
    # Interrupted jobs resume from the ordered per-site journal above.
    dst = out / (key + "-" + label + ".json")
    tmp = dst.with_suffix(".json.part")
    tmp.write_text(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")
    tmp.replace(dst)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["pilot", "calibrate", "test"])
    p.add_argument("keys", nargs="*")
    p.add_argument("--design", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--workers", type=int, default=8, choices=range(1, 25))
    args = p.parse_args()
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    for key in args.keys or pairs:
        collect(args, pairs, key)


if __name__ == "__main__":
    main()
