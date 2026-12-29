"""Select held-out regions without inspecting target intensities or registration errors."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from scanpair.mesh import read
from scanpair.native import a_hash

ROOT = Path(__file__).resolve().parent
HEIGHTS = np.array([0.15, 0.29, 0.43, 0.57])
SKIP = {"20250502185519", "20250703025628", "20260928183145", "20260928183143"}


def prior(key, pair):
    """Recover both sets of Campbell proposals and the older benchmark's A-side boxes."""
    boxes = []
    if "campbell" in pair:
        depth, height, width = pair["A"]["shape"][::-1]
        cy, cx = height // 128, width // 128
        for i, z in enumerate(np.linspace(0.06, 0.94, 16) * depth / 64):
            for j in range(4):
                theta = i * 0.7 + j * np.pi / 2
                radius = [0.10, 0.20, 0.30, 0.38][(i + j) % 4] * height / 64
                p = (
                    np.array(
                        [int(cx + radius * np.cos(theta)), int(cy + radius * np.sin(theta)), int(z)]
                    )
                    * 64
                )
                boxes.append([p, p + 128])
        r = height // 64 // 6
        for i, z in enumerate(np.linspace(0.08, 0.92, 20) * depth / 64):
            for angle in (i * 2.4, i * 2.4 + 3.14):
                p = (
                    np.array([cx + int(r * np.cos(angle)), cy + int(r * np.sin(angle)), int(z)])
                    * 64
                )
                boxes.append([p, p + 128])
    if key == "1447":
        archive = ROOT.parent / "benchmarks"
        with np.load(archive / "footprints.npz", allow_pickle=False) as f:
            for n in ("native", "coarse"):
                boxes.extend(f[n][:, 0])
        boxes.extend(
            json.loads(line)["boxes"][0]
            for line in (archive / "positions.jsonl").read_text().splitlines()
        )
    return np.array(boxes, dtype=int).reshape(-1, 2, 3)


def partition(points, shape):
    x, y, z = points.T
    angle = np.degrees(np.arctan2(y - shape[1] / 2, x - shape[0] / 2)) % 360
    h = z / shape[2]
    dh = np.min(abs(h[:, None] - HEIGHTS), axis=1)
    da = abs((angle - 63 + 90) % 180 - 90)
    polar = (angle // 45).astype(int)
    usable = (h >= 0.045) & (h < 0.63)
    return {
        "broad": usable & (dh > 0.011 + 192 / shape[2]) & (da > 14),
        "height": (dh <= 0.011),
        "angle": usable & (dh > 0.011 + 192 / shape[2]) & (da <= 8),
        "high": (h >= 0.69) & (h <= 0.93),
    }, polar


def avoid_boxes(points, boxes, margin=32):
    """Screen proposal centres against axis-aligned prior footprints."""
    ok = np.ones(len(points), bool)
    if len(boxes):
        tree = cKDTree(points)
        for lo, hi in boxes:
            mid = (lo + hi) / 2 - 0.5
            indices = tree.query_ball_point(mid, max(hi - lo) / 2 + margin, p=np.inf)
            ok[indices] = False
    return ok


def mesh_candidates(key, pair, folder, rng):
    result = []
    for seg in pair["meshes"]:
        if seg in SKIP:
            continue
        m = read(folder / (seg + ".tifxyz"))
        valid = (
            m.valid & (m.xyz >= 128).all(-1) & (m.xyz < np.array(pair["A"]["shape"]) - 128).all(-1)
        )
        border = valid & ~ndi.binary_erosion(valid, iterations=2)
        for edge, keep in ((True, border), (False, valid & ~border)):
            ij = np.argwhere(keep)
            if not len(ij):
                continue
            for i, j in ij[rng.choice(len(ij), min(900, len(ij)), replace=False)]:
                xyz = m.xyz[i, j].tolist()
                result.append({"xyz": xyz, "segment": seg, "uv": [int(j), int(i)], "edge": edge})
    rng.shuffle(result)
    return result


def select(key, pair, folder, mesh_folder):
    rng = np.random.default_rng(20261229 + int(key, 16))
    shape = np.asarray(pair["A"]["shape"])
    a = np.load(folder / (key + ".npy"), allow_pickle=False)
    m = a > 0
    # Identify potential tissue with the original image only. Include the outer margin.
    occupied = a >= np.median(a[m]) * 0.62
    interior = ndi.binary_erosion(occupied, iterations=1)
    coords = np.argwhere(occupied)
    coords = coords[rng.permutation(len(coords))[:135000]]
    inner = interior[tuple(coords.T)]
    points = coords[:, ::-1] * 64 + 31.5
    boxes = prior(key, pair)
    keep = avoid_boxes(points, boxes, 96)
    keep &= (points + 32 < shape).all(1)
    masks, sectors = partition(points, shape)
    radius = np.linalg.norm(points[:, :2] - shape[:2] / 2, axis=1)
    groups = np.digitize(radius, np.quantile(radius, [0.33, 0.67]))
    states = {
        "occupied": int(occupied.sum()),
        "prior_boxes": len(boxes),
        "drawn": len(keep),
        "screened": int((~keep).sum()),
        "source_mask_sha256": a_hash(a),
    }
    samples = []
    for category, n in [("broad", 576), ("height", 72), ("angle", 72), ("high", 72)]:
        eligible = masks[category] & keep
        clean = np.flatnonzero(eligible & inner)
        edge = np.flatnonzero(eligible & ~inner)
        states[category] = {"interior": len(clean), "boundary": len(edge)}
        if len(clean) + len(edge) < n:
            raise RuntimeError(f"{key} {category} has too few candidates. Record empty slots.")
        # Eight sectors × three radii; spread training over the long axis.
        tag = sectors * 3 + groups
        if category == "broad":
            tag = tag * 6 + np.minimum(5, (points[:, 2] / shape[2] * 9.5).astype(int))

        def ordered(indices, tag=tag, n=n):
            bins = {}
            for ix in indices:
                bins.setdefault(tag[ix], []).append(ix)
            return [
                ix
                for row in range(max(map(len, bins.values()), default=0))
                for seq in bins.values()
                if len(seq) > row
                for ix in [seq[row]]
            ][:n]

        ne = min(len(edge), n // (12 if category == "broad" else 6))
        ne = max(ne, n - len(clean))
        pick = ordered(clean)[: n - ne] + ordered(edge)[:ne]
        rng.shuffle(pick)
        for ix in pick:
            samples.append(
                {"kind": category, "xyz": points[ix].tolist(), "edge": not bool(inner[ix])}
            )
    broad = [v for v in samples if v["kind"] == "broad"]
    p = np.array([v["xyz"] for v in broad])
    if pair["meshes"]:
        ms = mesh_candidates(key, pair, mesh_folder, rng)
        xyz = np.array([r["xyz"] for r in ms])
        flags, _ = partition(xyz, shape)
        ok = avoid_boxes(xyz, boxes, 48)
        broad_tree = cKDTree(p)
        # Use the nearest native-tile centre to a training edge. These are separate reads.
        cal = ok & flags["broad"] & np.array([r["edge"] for r in ms])
        candidates = xyz[cal] // 64 * 64 + 31.5
        if len(candidates):
            unique, first = np.unique(candidates, axis=0, return_index=True)
            candidates = unique[np.argsort(first)]
            candidates = candidates[
                partition(candidates, shape)[0]["broad"] & avoid_boxes(candidates, boxes, 48)
            ]
            candidates = candidates[broad_tree.query(candidates, p=np.inf)[0] >= 128]
        aug = []
        for q in candidates:
            if len(aug) and np.min(np.max(abs(np.asarray(aug) - q), axis=1)) < 128:
                continue
            aug.append(q.tolist())
            samples.append({"kind": "local", "xyz": q.tolist(), "edge": True})
            if len(aug) == 192:
                break
        ctrl = np.array([v["xyz"] for v in samples if v["kind"] in ("broad", "local")])
        # Cover unrepresented mesh margins, including high Z. Avoid all control tiles.
        dist = cKDTree(ctrl).query(xyz, p=np.inf)[0]
        hold = ok & (flags["height"] | flags["angle"] | flags["high"]) & (dist >= 240)
        held = []
        for is_edge in (True, False):
            for ix in np.flatnonzero(hold):
                if sum(r["edge"] == is_edge for r in held) >= 48:
                    break
                if ms[ix]["edge"] != is_edge:
                    continue
                if any(max(abs(xyz[ix] - r["xyz"])) < 58 for r in held):
                    continue
                held.append(dict(ms[ix], kind="mesh"))
        samples += held
        states["mesh"] = {"candidates": len(ms), "held": len(held), "local": len(aug)}
    tests = np.array([v["xyz"] for v in samples if v["kind"] not in ("broad", "local")])
    apart = cKDTree(tests).query(p, p=np.inf)[0] >= 450
    choices = []
    for h in np.linspace(0.073, 0.599, 12):
        d = abs(p[:, 2] / shape[2] - h)
        ok = apart & (p[:, 2] / shape[2] < 0.605) & np.array([not r["edge"] for r in broad])
        if choices:
            ok[choices] = False
        if not ok.any():
            raise ValueError("No isolated pilot site")
        choices.append(int(np.argmin(np.where(ok, d, np.inf))))
    for i in choices:
        broad[i]["pilot"] = True
    for i, row in enumerate(samples):
        row["id"] = f"{key}-{i:04d}"
    return {"key": key, "frame": states, "sites": samples}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frames", type=Path, required=True)
    p.add_argument("--meshes", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("keys", nargs="*")
    args = p.parse_args()
    pairs = json.loads((ROOT / "data/pairs.json").read_text())
    args.out.mkdir(exist_ok=True, parents=True)
    for key in args.keys or pairs:
        d = select(key, pairs[key], args.frames, args.meshes)
        print(key, len(d["sites"]), d["frame"].get("mesh"), flush=True)
        (args.out / (key + ".json")).write_text(json.dumps(d, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
