"""Re-read pinned public native patches for specified sites or whole pairs, with resumable checks.

Every patch uses the original A and C crop boxes, independent of the release choice. No billing
account, API key or RunPod setup is needed. --offline reads a populated chunk cache only.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from catalogue import ROOT
from lock import unpack
from measure import measure, pilot_job
from reproduce import compare

from scanpair.native import TOTAL, Reader


def materialize(key, folder):
    """Emit the original design with actual boxes for independent capture and scoring tools."""
    raw = unpack(ROOT / "data/calibration" / (key + ".json.gz"))
    plan = raw["plan"]
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{key}-plan.json").open("x") as f:
        json.dump(plan, f, separators=(",", ":"))
        f.write("\n")


def verify(pair, key, sites, cache, out, offline, workers):
    raw = unpack(ROOT / "data/calibration" / (key + ".json.gz"))
    obs = unpack(ROOT / "data/observations" / (key + ".json.gz"))
    by_id = {s["id"]: s for s in raw["plan"]["sites"]}
    tasks = []
    for stage, rows in (("pilot", raw["pilots"]), ("cal", raw["rows"]), ("test", obs["rows"])):
        for record in rows:
            tag = record["id"]
            if sites is not None and tag not in sites:
                continue
            site = by_id.get(tag, record) if stage == "pilot" else by_id[tag]
            tasks.append((stage, site, record))
    readers = [Reader(pair[k], cache, offline=offline) for k in "AC"]

    def check(task):
        stage, site, expected = task
        result = (pilot_job if stage == "pilot" else measure)(readers, site)
        # Includes site, status, every raw SHA-256, cycle, trend and reference when available.
        compare(expected, result, site["id"])
        return {
            "id": site["id"],
            "stage": stage,
            "verified": True,
            "status": result["status"],
            "hashes": result["hashes"],
        }

    dest = out / (key + "-verified.jsonl")
    old = [json.loads(row) for row in dest.read_text().splitlines()] if dest.exists() else []
    prior = {(r["stage"], r["id"]): r["hashes"] for r in old if r["verified"]}
    remaining = [t for t in tasks if prior.get((t[0], t[1]["id"])) != t[2]["hashes"]]
    with ThreadPoolExecutor(workers) as pool, dest.open("a") as f:
        for i, r in enumerate(pool.map(check, remaining), 1):
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
            f.flush()
            if i % 100 == 0:
                print(key, i, "/", len(remaining), TOTAL, flush=True)
    print(
        key,
        len(tasks),
        "measurements checked including",
        len(tasks) - len(remaining),
        "prior receipts",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, required=True, help="fresh check directory or receipts to resume"
    )
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 17))
    parser.add_argument("--offline", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sites", nargs="+", help="individual site IDs in attempts.csv")
    mode.add_argument("--pairs", nargs="+", help="pair keys for all pilots and measurements")
    mode.add_argument(
        "--all", action="store_true", help="all pairs, thousands of public range reads"
    )
    mode.add_argument("--plans-only", action="store_true", help="extract plans without fetching CT")
    args = parser.parse_args()
    pairs = json.loads((ROOT / "data/pairs.json").read_bytes())
    if args.plans_only:
        for key in pairs:
            materialize(key, args.out)
    else:
        if not args.cache:
            parser.error("Pass --cache for checked local chunks")
        sites = set(args.sites) if args.sites else None
        keys = sorted({tag.split("-")[0] for tag in sites}) if sites else args.pairs or list(pairs)
        if set(keys) - pairs.keys():
            parser.error("Unknown pair")
        if sites:
            available = {
                r["id"]
                for key in keys
                for r in unpack(ROOT / "data/calibration" / (key + ".json.gz"))["plan"]["sites"]
            }
            if sites - available:
                parser.error("Unknown site")
        args.out.mkdir(parents=True, exist_ok=True)
        for key in keys:
            verify(pairs[key], key, sites, args.cache, args.out, args.offline, args.workers)
