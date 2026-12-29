"""Independent, standard-library-only check of references, attempted-site errors and totals."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOCK = "d282c8d2c664a8d592b9d7dc9bf6f2e7725e3da4c8d81bc805452956ca0eecc4"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path, expected=None):
    data = path.read_bytes()
    if path.suffix == ".gz":
        data = gzip.decompress(data)
    if expected:
        require(hashlib.sha256(data).hexdigest() == expected, path.name)
    return json.loads(data)


def reference(site, obs):
    if obs["status"] != "ok":
        require("reference" not in obs, site["id"])
        return None
    a, c = site["boxes"]
    u, v = obs["fine"]["shift"], obs["coarse"]["shift"]
    require(
        math.dist(u, v) <= 0.50 and max(obs[tag]["cycle"] for tag in ("fine", "coarse")) <= 0.60,
        f"Unstable reference at {site['id']}",
    )
    p = [site["xyz"][i] + (c[0][i] - a[0][i]) + (u[i] + v[i]) / 2 for i in range(3)]
    require(math.dist(p, obs["reference"]) < 1e-9, site["id"])
    return p


def measure(c, row, ref, pred, pitch):
    c["attempts"] += 1
    c["offered"] += pred["predictions"]["policy"] is not None
    c["matched"] += ref is not None
    c["inside_attempts"] += pred["inside"]
    c["inside_matches"] += pred["inside"] and ref is not None
    errors = {}
    for method, dest in pred["predictions"].items():
        val = row[method + "_vox"]
        if ref is None or dest is None:
            require(val == "", f"Unexpected score at {row['id']}")
            errors[method] = math.inf
            continue
        distance = math.dist(ref, dest)
        require(abs(float(val) - distance) < 1e-8, f"Different error at {row['id']} {method}")
        errors[method] = distance
        c[method] += distance <= 1
        c[method + "_8um"] += distance * pitch <= 8
    c["lost"] += errors["ordinary"] <= 1 < errors["policy"]
    c["rescued"] += errors["policy"] <= 1 < errors["ordinary"]
    return errors


def external(c, row, ref, pair):
    for stage in ("linear", "villa"):
        xyz = [float(row[f"{stage}_{k}"]) for k in "xyz"]
        available = all(0 <= p <= n - 1 for p, n in zip(xyz, pair["C"]["shape"], strict=True))
        require(available == bool(int(row[stage + "_available"])), row["id"])
        error = row[stage + "_vox"]
        if ref is None or not available:
            require(error == "", row["id"])
            continue
        d = math.dist(xyz, ref)
        require(abs(d - float(error)) < 1e-8, row["id"] + " " + stage)
        c[stage] += d <= 1
        c[stage + "_8um"] += d * pair["pitch"] <= 8


def run():
    frozen = read(DATA / "lock.json", LOCK)
    pairs = read(DATA / "pairs.json")
    with (ROOT / "results/attempts.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    lookup = {r["id"]: r for r in rows}
    require(len(rows) == len(lookup) == 4300, "Attempt rows or IDs changed")
    with (ROOT / "results/per-pair.csv").open(newline="") as f:
        scores = {r["scroll"]: r for r in csv.DictReader(f)}
    with (ROOT / "results/villa-attempts.csv").open(newline="") as f:
        other = list(csv.DictReader(f))
        villa = {r["id"]: r for r in other}
        require(len(other) == len(villa) == len(lookup), "Villa IDs changed")
    with (ROOT / "results/per-scroll.csv").open(newline="") as f:
        counts = {(r["scroll"], r["subset"]): r for r in csv.DictReader(f)}
    total = Counter()
    surfaces = Counter()
    additional = Counter()
    primary_changes = []
    for key, pair in pairs.items():
        lock = frozen[key]
        data = read(DATA / "calibration" / (key + ".json.gz"), lock["calibration"])
        read(DATA / "selection" / (key + ".json"), lock["selection"])
        predictions = read(DATA / "predictions" / (key + ".json.gz"), lock["predictions"])["rows"]
        obs = read(DATA / "observations" / (key + ".json.gz"))["rows"]
        sites = {s["id"]: s for s in data["plan"]["sites"] if s["kind"] not in ("local", "broad")}
        counter = Counter()
        mesh = Counter()
        for p, o in zip(predictions, obs, strict=True):
            sid = p["id"]
            s = sites.pop(sid)
            row = lookup.pop(sid)
            require(
                o["id"] == sid and s["kind"] == row["kind"] and o["status"] == row["status"], sid
            )
            ref = reference(s, o)
            if ref is not None:
                require(math.dist(ref, [float(row["ref_" + ax]) for ax in "xyz"]) < 1e-8, sid)
            real_surface = s["kind"] == "mesh"
            batch = mesh if real_surface else counter
            errors = measure(batch, row, ref, p, pair["pitch"])
            v = villa.pop(sid)
            require(v["kind"] == s["kind"] and v["scroll"] == pair["scroll"], sid)
            external(batch, v, ref, pair)
            if pair["primary"] and not real_surface and ref is not None:
                primary_changes.append(
                    (
                        errors["policy"] - errors["ordinary"],
                        sid,
                        errors["ordinary"],
                        errors["policy"],
                    )
                )
        require(not sites and counter["attempts"] == 216, key)
        conventional = ("affine", "ordinary", "spline", "campbell", "official")
        for label, c in (("volume", counter), ("mesh", mesh)):
            if not c["attempts"]:
                continue
            c["best_conventional"] = max(c[m] for m in conventional)
            choices = (*conventional, "linear", "villa")
            c["extended"] = max(c[m] for m in choices)
            c["best_8um"] = max(c[m + "_8um"] for m in choices)
            c["best_with_prior"] = max(c["extended"], c["legacy"])
            r = counts.pop((pair["scroll"], label))
            require(c[r["extended_fit"]] == c["extended"], key + " chosen fit")
            c["extended_8um"] = c[r["extended_fit"] + "_8um"]
            require(c["best_conventional"] == int(r["standard"]), key + " standard")
            require(c["best_with_prior"] == int(r["prior"]), key + " prior")
            for method in ("attempts", "policy", "ordinary", "extended", "linear", "villa"):
                require(c[method] == int(r[method]), key + " " + label + " " + method)
        check = scores[pair["scroll"]]
        for name in ("ordinary", "policy", "affine", "best_conventional"):
            require(int(check[name + "_hits"]) == counter[name], key + " " + name)
        release = check["release"]
        method = release if release != "guarded" or check["gate"] == "periodic" else "ordinary"
        require(check["applied_method"] == method, key + " applied method")
        if release == "guarded" and method == "ordinary":
            require(counter["policy"] == counter["ordinary"], key + " disabled correction")
        counter["released"] = counter["policy" if release == "guarded" else release]
        require(int(check["released_hits"]) == counter["released"], key + " release")
        (total if pair["primary"] else additional).update(counter)
        surfaces.update(mesh)
    require(not lookup and not villa and not counts, "Unaccounted IDs")
    for group, c in (("Primary", total), ("Additional", additional), ("Mesh", surfaces)):
        print(
            group,
            {
                name: c[name]
                for name in (
                    "attempts",
                    "matched",
                    "inside_matches",
                    "ordinary",
                    "policy",
                    "rescued",
                    "lost",
                    "ordinary_8um",
                    "policy_8um",
                    "extended_8um",
                    "best_8um",
                    "extended",
                    "best_with_prior",
                )
            },
        )
    print(
        "Primary hindsight conventional",
        total["best_conventional"],
        "including Villa",
        total["extended"],
        "including prior",
        total["best_with_prior"],
        "shipped",
        total["released"],
    )
    print("Largest primary increase", max(primary_changes))
    print("Worst primary error", max(primary_changes, key=lambda x: x[3]))
    return total, additional, surfaces


if __name__ == "__main__":
    run()
