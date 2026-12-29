"""Secondary summaries, including hindsight comparisons and descriptive regional sensitivity."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from catalogue import ROOT, write
from score import cluster, write_csv


def load(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def hit(r, k):
    return int(float(r.get(k + "_vox") or "inf") <= 1.0)


def best(rows, names):
    available = [n for n in names if any(r.get(n + "_vox") for r in rows)]

    def rank(n):
        return -sum(hit(r, n) for r in rows), float(
            np.percentile([float(r[n + "_vox"]) for r in rows if r[n + "_vox"]], 95)
        )

    return min(available, key=rank)


def blocks(row, shape, kind):
    x, y, z = [float(row[k]) for k in "xyz"]
    if kind == "mesh":
        # Several scrolls have only one mesh. Leave the interval undefined if so.
        return row["segment"]
    if row["kind"] == "angle":
        a = np.rad2deg(np.arctan2(y - shape[1] / 2, x - shape[0] / 2))
        return "wedge" + str(int(np.cos(np.deg2rad(a - 63)) > 0))
    height = z / shape[2]
    if row["kind"] == "high":
        return "upper" + str(np.searchsorted([0.75, 0.81, 0.87], height))
    return "band" + str(np.argmin(np.abs(np.asarray([0.15, 0.29, 0.43, 0.57]) - height)))


def paired(rows, base, model):
    diff = np.asarray([hit(r, model) - hit(r, base) for r in rows])
    return {"gained": int((diff > 0).sum()), "lost": int((diff < 0).sum()), "net": int(diff.sum())}


def run(source, out):
    plan = json.loads((ROOT / "data/pairs.json").read_bytes())
    data = load(source / "attempts.csv")
    villa = load(source / "villa-attempts.csv")
    report = json.loads((source / "report.json").read_text())
    strata = []
    groups = defaultdict(list)
    for r, v in zip(data, villa, strict=True):
        assert r["id"] == v["id"]
        r.update({k: v[k] for k in ("villa_vox", "linear_vox")})
        groups[(r["id"].split("-")[0], "mesh" if r["kind"] == "mesh" else "volume")].append(r)
    results = []
    totals = defaultdict(lambda: defaultdict(list))
    for (k, kind), rows in groups.items():
        pair = plan[k]
        ordinary = ["ordinary", "spline", "affine", "campbell", "official"]
        added = ["linear", "villa"]
        standard = best(rows, ordinary)
        extended = best(rows, ordinary + added)
        prior = best(rows, ordinary + added + ["legacy"])
        default = report[k]["release"]
        use = "policy" if default == "guarded" else default
        cohort = "primary" if pair["primary"] else "additional"
        grouping = "0490" if k.startswith("0490") else k
        by = defaultdict(list)
        for r in rows:
            for n, model in (
                ("standard", standard),
                ("extended", extended),
                ("prior", prior),
                ("default", use),
            ):
                r[n + "_vox"] = r[model + "_vox"]
            totals[cohort + "_" + kind][grouping].append(r)
            if kind == "mesh":
                totals["all_mesh"][grouping].append(r)
            by[blocks(r, pair["A"]["shape"], kind)].append(r)
        methods = (
            "ordinary",
            "policy",
            "standard",
            "extended",
            "prior",
            "default",
            "villa",
            "linear",
        )

        def counts(batch, methods=methods):
            return {n: sum(hit(r, n) for r in batch) for n in methods}

        for block, batch in by.items():
            strata.append(
                dict(
                    scroll=pair["scroll"],
                    subset=kind,
                    block=block,
                    attempts=len(batch),
                    refs=sum(r["status"] == "ok" for r in batch),
                    **counts(batch),
                )
            )
        effects = [
            (paired(batch, "ordinary", "policy")["net"], len(batch)) for batch in by.values()
        ]
        low, high = cluster(effects) if len(effects) > 1 else (None, None)
        h = counts(rows)
        refs = sum(r["status"] == "ok" for r in rows)
        results.append(
            dict(
                scroll=pair["scroll"],
                cohort=cohort,
                subset=kind,
                attempts=len(rows),
                refs=refs,
                **h,
                standard_fit=standard,
                extended_fit=extended,
                prior_fit=prior,
                shipped=use,
                **paired(rows, "ordinary", "policy"),
                clusters=len(by),
                region_lo_pp=low,
                region_hi_pp=high,
                worst_case_policy=h["policy"],
                optimistic_policy=h["policy"] + len(rows) - refs,
            )
        )
    headline = {}
    for label, clusters in totals.items():
        rows = [row for group in clusters.values() for row in group]
        result = counts(rows)
        result.update(
            attempts=len(rows),
            references=sum(r["status"] == "ok" for r in rows),
            clusters=len(clusters),
        )
        result["paired"] = {}
        for method in ("ordinary", "standard", "extended", "prior", "villa", "linear"):
            effect = paired(rows, method, "policy")
            d = [(paired(pts, method, "policy")["net"], len(pts)) for pts in clusters.values()]
            result["paired"][method] = dict(
                **effect,
                delta_pp=100 * effect["net"] / len(rows),
                cluster_interval_pp=cluster(d),
                gaining=sum(v > 0 for v, n in d),
                flat=sum(v == 0 for v, n in d),
                losing=sum(v < 0 for v, n in d),
            )
        result["common"] = {}
        for subset, f in (
            ("supported", lambda r: r["interior"] == "True"),
            ("outside", lambda r: r["interior"] != "True"),
        ):
            group = [r for r in rows if f(r)]
            result["common"][subset] = dict(
                attempts=len(group), refs=sum(r["status"] == "ok" for r in group), **counts(group)
            )
        headline[label] = result
        print(label, {k: v for k, v in result.items() if k not in ("paired", "common")})
    out.mkdir(exist_ok=True, parents=True)
    write_csv(out / "per-scroll.csv", results)
    write_csv(out / "strata.csv", strata)
    write(out / "comparisons.json", headline)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=ROOT / "results")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.source, a.out)
