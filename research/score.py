"""Score every attempted site against the locked maps. No tuning here."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np
from audit_lock import audit, load
from catalogue import ROOT, write
from lock import pack, unpack

from scanpair.reconstruction import applied_method


def write_csv(path, rows):
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for row in rows for k in row)), lineterminator="\n"
        )
        w.writeheader()
        w.writerows(rows)


def cluster(samples):
    """Paired resampling with whole scrolls as clusters, conditional on this fixed design."""
    d = np.array(samples, dtype=float)
    rng = np.random.default_rng(20261229)
    replicate = d[rng.integers(0, len(d), size=(10000, len(d)))].sum(axis=1)
    return [float(v) for v in np.percentile(100 * replicate[:, 0] / replicate[:, 1], [2.5, 97.5])]


def read_attempts(root, key, pair, manifest):
    raw = load(root / "calibration" / (key + ".json.gz"), manifest["calibration"])
    pred = load(root / "predictions" / (key + ".json.gz"), manifest["predictions"])
    sites = [s for s in raw["plan"]["sites"] if s["kind"] not in ("broad", "local")]
    tests = unpack(root / "observations" / (key + ".json.gz"))["rows"]
    out = []
    for site, prediction, obs in zip(sites, pred["rows"], tests, strict=True):
        assert site["id"] == prediction["id"] == obs["id"]
        assert all(len(h) == 64 for h in obs["hashes"])
        ref = None
        if obs["status"] == "ok":
            shift = np.subtract(site["boxes"][1][0], site["boxes"][0][0])
            ref = (
                np.asarray(site["xyz"])
                + shift
                + np.mean([obs[tag]["shift"] for tag in ("fine", "coarse")], axis=0)
            )
            np.testing.assert_allclose(obs["reference"], ref, rtol=0, atol=1.0e-10)
            assert (
                obs["disagreement"] <= 0.50
                and max(obs[k]["cycle"] for k in ("fine", "coarse")) <= 0.60
            )
        row = {
            "scroll": pair["scroll"],
            "id": site["id"],
            "kind": site["kind"],
            "edge": site["edge"],
            "segment": site.get("segment", ""),
            "u": site.get("uv", ["", ""])[0],
            "v": site.get("uv", ["", ""])[1],
            "x": site["xyz"][0],
            "y": site["xyz"][1],
            "z": site["xyz"][2],
            "ref_x": None if ref is None else float(ref[0]),
            "ref_y": None if ref is None else float(ref[1]),
            "ref_z": None if ref is None else float(ref[2]),
            "pitch_um": pair["pitch"],
            "status": obs["status"],
            "filter_delta": obs.get("disagreement"),
            "hull": prediction["hull"],
            "gap": prediction["gap"],
            "interior": prediction["inside"],
            "taper_weight": prediction["weight"],
            "gate": manifest["choice"],
        }
        row["region"] = (
            "outside"
            if not row["interior"]
            else "transition"
            if prediction["weight"] < 1
            else "inside"
        )
        for method, q in prediction["predictions"].items():
            row[method + "_vox"] = (
                None if q is None or ref is None else float(np.linalg.norm(q - ref))
            )
            row[method + "_available"] = int(q is not None)
        out.append(row)
    return out


def summary(rows, method):
    e = np.array([np.nan if r[method + "_vox"] is None else r[method + "_vox"] for r in rows])
    um = e * np.array([r["pitch_um"] for r in rows])
    ok = np.isfinite(e)
    b = np.array([np.nan if r["ordinary_vox"] is None else r["ordinary_vox"] for r in rows])
    common = ok & np.isfinite(b)
    loss = np.where(common, e - b, -np.inf)
    hit, bhit = e <= 1, b <= 1
    n = len(rows)
    x = {
        "attempts": n,
        "refs": sum(r["status"] == "ok" for r in rows),
        "available": sum(r[method + "_available"] for r in rows),
        "scored": int(ok.sum()),
        "hits": int(hit.sum()),
        "rate": round(float(hit.mean()), 6),
        "hits_8um": int((um <= 8).sum()),
        "rescued": int((hit & ~bhit).sum()),
        "lost": int((~hit & bhit).sum()),
        "net": int(hit.sum() - bhit.sum()),
        "over_two": int((e > 2).sum()),
        "improved": int((e < b - 1.0e-10).sum()),
        "worsened": int((e > b + 1.0e-10).sum()),
        "common_n": int(common.sum()),
        "common_ordinary_hits": int((bhit & common).sum()),
    }
    for tag, dist in [("vox", e), ("um", um)]:
        for name, q in (("median", 50), ("p95", 95), ("worst", 100)):
            x[name + "_" + tag] = float(np.nanpercentile(dist, q)) if ok.any() else None
    if ok.any():
        x["worst_id"] = rows[np.nanargmax(e)]["id"]
    if common.any():
        x["common_ordinary_median_vox"] = float(np.median(b[common]))
        x["largest_increase_vox"] = max(float(loss.max()), 0)
        x["largest_increase_id"] = rows[np.argmax(loss)]["id"] if loss.max() > 1.0e-10 else ""
    return x


def existing_choice(pair, table):
    prior = [k for k in ("legacy", "official", "campbell") if k in table]
    if not prior:
        return "guarded"
    old = min(prior, key=lambda m: (-table[m]["hits"], table[m]["p95_vox"]))
    a, b = table["policy"], table[old]
    if (
        b["hits"] > a["hits"]
        or (b["hits"] == a["hits"] and b["p95_vox"] < a["p95_vox"])
        or (a["p95_vox"] > b["p95_vox"] + 0.10 and a["hits"] - b["hits"] < 4)
    ):
        return old
    return "guarded"


def aggregate(allrows):
    result = {}
    names = sorted(set.intersection(*[{k[:-4] for k in r if k.endswith("_vox")} for r in allrows]))
    for method in names:
        result[method] = summary(allrows, method)
    return result


def group_report(groups):
    rows = [row for group in groups.values() for row in group]
    totals = aggregate(rows)
    sample = []
    counts = {"gain": 0, "flat": 0, "loss": 0}
    for group in groups.values():
        d = summary(group, "policy")["net"]
        sample.append([d, len(group)])
        counts["gain" if d > 0 else "loss" if d < 0 else "flat"] += 1
    delta = totals["policy"]["net"] / len(rows) * 100
    ci = cluster(sample)
    return {
        "methods": totals,
        "delta_pp": delta,
        "paired_cluster_ci_pp": ci,
        "mean_scroll_pp": float(np.mean([100 * a / b for a, b in sample])),
        "counts": counts,
        "success": bool(delta >= 1 and counts["gain"] > counts["loss"] and ci[0] > 0),
        "missing": dict(Counter(r["status"] for r in rows if r["status"] != "ok")),
    }


def run(root, out):
    audit(root)
    out.mkdir(exist_ok=True, parents=True)
    pairs = json.loads((root / "pairs.json").read_text())
    manifest = json.loads((root / "lock.json").read_text())
    pooled = {"primary": {}, "additional": {}, "mesh": {}}
    allrows = []
    per_pair = []
    methods = []
    report = {}
    for key, pair in pairs.items():
        raw = unpack(root / "calibration" / (key + ".json.gz"))
        info = json.loads((root / "selection" / (key + ".json")).read_text())
        held = read_attempts(root, key, pair, manifest[key])
        allrows += held
        vol = [r for r in held if r["kind"] != "mesh"]
        mesh = [r for r in held if r["kind"] == "mesh"]
        category = "primary" if pair["primary"] else "additional"
        group = "0490" if key.startswith("0490") else key
        pooled[category].setdefault(group, []).extend(vol)
        if mesh:
            pooled["mesh"][group] = mesh
        subsets = {
            "volume": vol,
            "mesh": mesh,
            "interior": [r for r in vol if r["interior"]],
            "near_edge": [r for r in mesh if r["edge"]],
            "away_edge": [r for r in mesh if not r["edge"]],
            "exterior": [r for r in vol if not r["interior"]],
        }
        for label in ("height", "angle", "high"):
            subsets[label] = [r for r in vol if r["kind"] == label]
        results = {tag: aggregate(rows) for tag, rows in subsets.items() if rows}
        table = results["volume"]
        prior_check = existing_choice(pair, table)
        ship = prior_check
        # Additional product precaution, decided after evaluation (see LOG.md).
        # No selection, reference or policy metric in the study is recomputed on this basis.
        if key in ("0483A", "0490B"):
            assert not pair["primary"] and table["affine"]["hits"] > table["policy"]["hits"]
            assert table["affine"]["p95_vox"] < table["policy"]["p95_vox"]
            ship = "affine"
        for subset, comparisons in results.items():
            for name, s in comparisons.items():
                methods.append(dict(scroll=pair["scroll"], subset=subset, method=name, **s))
        a = table["ordinary"]
        b = table["policy"]
        top = max(
            table[m]["hits"]
            for m in ("spline", "affine", "ordinary", "campbell", "official")
            if m in table
        )
        row = dict(
            scroll=pair["scroll"],
            cohort=category,
            source=pair["A"]["id"],
            target=pair["C"]["id"],
            attempted_control=len(raw["rows"]),
            controls=info["accepted"],
            z_levels=info["distinct_z"],
            candidate_period=info["wave"]["period"],
            hand=info["wave"]["hand"],
            turns=round(info["turns"], 3),
            gate=info["selected"],
            prior_safety=prior_check,
            release=ship,
            attempts=a["attempts"],
            refs=a["refs"],
            hull_attempts=len(subsets["interior"]),
            best_conventional_hits=top,
            **{
                name + "_hits": table[name]["hits"] if name in table else None
                for name in (
                    "affine",
                    "campbell",
                    "official",
                    "ordinary",
                    "spline",
                    "wave",
                    "policy",
                    "legacy",
                    "hard",
                    "wave_masked",
                    "ordinary_masked",
                    "broad_only",
                    "wrong",
                    "opposite",
                )
            },
            released_hits=table["policy" if ship == "guarded" else ship]["hits"],
            net=b["net"],
            rescued=b["rescued"],
            lost=b["lost"],
            ordinary_median_um=a["median_um"],
            policy_median_um=b["median_um"],
            ordinary_p95_um=a["p95_um"],
            policy_p95_um=b["p95_um"],
            policy_worst_um=b["worst_um"],
            hits_8um=b["hits_8um"],
            worst_loss=b["largest_increase_id"],
            mesh_attempts=len(mesh),
            mesh_refs=results.get("mesh", {}).get("policy", {}).get("refs"),
            mesh_ordinary=results.get("mesh", {}).get("ordinary", {}).get("hits"),
            mesh_policy=results.get("mesh", {}).get("policy", {}).get("hits"),
            applied_method=applied_method({"selected": ship, "decision": info["selected"]}),
        )
        per_pair.append(row)
        report[key] = {
            "prior_safety": prior_check,
            "release": ship,
            "gate": info["selected"],
            "results": results,
        }
    for label, groups in pooled.items():
        report[label] = group_report(groups)
    report["primary"]["sum_best_conventional_hits"] = sum(
        r["best_conventional_hits"] for r in per_pair if r["cohort"] == "primary"
    )
    report["primary_mesh"] = group_report(
        {k: v for k, v in pooled["mesh"].items() if pairs[k]["primary"]}
    )
    write_csv(out / "attempts.csv", allrows)
    write_csv(out / "per-pair.csv", per_pair)
    write_csv(out / "metrics.csv", methods)
    write(out / "report.json", report)
    print(
        "cohort   hits / attempted    policy minus ordinary, paired scroll interval in percentage points"
    )
    for label in (*pooled, "primary_mesh"):
        r = report[label]
        print(
            label,
            *[r["methods"][n]["hits"] for n in ("ordinary", "policy")],
            "/",
            r["methods"]["policy"]["attempts"],
            round(r["delta_pp"], 3),
            r["paired_cluster_ci_pp"],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=ROOT / "data")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--import-from", type=Path)
    args = p.parse_args()
    if args.import_from:
        for k in json.loads((args.data / "lock.json").read_text()):
            pack(
                args.data / "observations" / (k + ".json.gz"),
                json.loads((args.import_from / (k + "-test.json")).read_text()),
            )
    run(args.data, args.out)
