"""Extract explanatory surface and XY images, independently of calibration and scoring.

Read only native 64³ chunks touching a requested surface or plane. These post-score
illustrations have no role in selection or reported sample denominators.
"""

from __future__ import annotations

import argparse
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np
from catalogue import ROOT
from scipy.ndimage import map_coordinates

from scanpair.mesh import Mesh
from scanpair.native import Reader
from scanpair.reconstruction import get_map, transfer_grid

DEMO = ROOT.parent / "demo/public/transfer"
SAMPLES = json.loads((DEMO / "samples.json").read_bytes())
PAIRS = json.loads((ROOT / "data/pairs.json").read_bytes())
CASES = {
    "0343-0892": ["source", "affine", "ordinary", "guarded"],
    "0306B-0890": ["source", "official", "affine", "ordinary", "guarded"],
    "0211-0886": ["source", "campbell", "affine", "ordinary"],
    "1447-1047": ["source", "campbell", "affine", "ordinary", "guarded", "legacy"],
    "1447-1070": ["source", "campbell", "affine", "ordinary", "guarded", "legacy"],
    "1447-1050": ["source", "campbell", "affine", "ordinary", "guarded", "legacy"],
    "1447-1079": ["source", "campbell", "affine", "ordinary", "guarded", "legacy"],
}
RADIUS = 12
STEP = 20
XY = 320


def load(site):
    desc = SAMPLES["surfaces"][site["segment"]]
    raw = gzip.decompress((DEMO / desc["file"]).read_bytes())
    if sha256(raw).hexdigest() != desc["raw_sha256"]:
        raise ValueError("Wrong example bytes")
    xyz = np.frombuffer(raw, "<f4").reshape(desc["rows"], desc["cols"], 3)
    u, v = site["uv"]
    p = xyz[v - RADIUS : v + RADIUS + 1, u - RADIUS : u + RADIUS + 1].copy()
    assert p.shape == (2 * RADIUS + 1, 2 * RADIUS + 1, 3)
    return Mesh(p, np.all(p >= 0, axis=-1), tuple(desc["scale"]), {})


def sample_grid(mesh):
    """Barycentric sampling of both faces on the NW to SE diagonal. No gap filling."""
    size = 2 * RADIUS
    v, u = np.mgrid[0 : size * STEP + 1, 0 : size * STEP + 1] / STEP
    i, j = np.minimum(u.astype(int), size - 1), np.minimum(v.astype(int), size - 1)
    du, dv = (u - i)[..., None], (v - j)[..., None]
    a = mesh.xyz[j, i]
    b = mesh.xyz[j, i + 1]
    c = mesh.xyz[j + 1, i + 1]
    d = mesh.xyz[j + 1, i]
    p = a + np.where(du > dv, (b - a) * du + (c - b) * dv, (d - a) * dv + (c - d) * du)
    ok = mesh.valid
    valid = ok[j, i] & ok[j, i + 1] & ok[j + 1, i] & ok[j + 1, i + 1]
    return p, valid


def surface_area(mesh, pitch):
    p = mesh.xyz.astype(float)
    g = mesh.valid
    ok = g[:-1, :-1] & g[:-1, 1:] & g[1:, 1:] & g[1:, :-1]
    a, b, c, d = [v[ok] for v in (p[:-1, :-1], p[:-1, 1:], p[1:, 1:], p[1:, :-1])]
    return float(
        sum(np.linalg.norm(np.cross(v - a, c - a), axis=1).sum() for v in (b, d))
        * 0.5
        * (pitch / 1000) ** 2
    )


def gather(reader, points, workers):
    # Allocate only the local bounding box. Fetch a chunk if it contains a trilinear neighbor.
    p = np.concatenate(points)
    base = np.floor(p).astype(int)
    low = base.min(0)
    high = base.max(0) + 2
    if np.any(low < 0) or np.any(high > reader.shape) or np.prod(high - low) > 330_000_000:
        raise ValueError("Unexpected illustration bounds")
    box = np.zeros((high - low)[::-1], np.uint8)
    tiles = np.zeros((high // 64 - low // 64 + 1)[::-1], bool)
    for i in range(2):
        for j in range(2):
            for k in range(2):
                tiles[tuple(((base + [i, j, k]) // 64 - low // 64).T[::-1])] = True
    keys = [tuple(int(x) for x in v) for v in np.argwhere(tiles) + (low // 64)[::-1]]
    if len(keys) > 650:
        raise ValueError("Unexpected tile count")

    def fill(key):
        data = reader.tile(key)
        if data is None:
            # Indexed Zarr fill chunks have no signal. A missing shard response
            # does not prove that its entire extent is empty.
            index, _ = reader.shard("/".join(str(v // 16) for v in key))
            if index is None:
                raise ValueError(f"Cannot check unindexed shard at {key}")
            return None
        origin = np.array(key) * 64
        lo = np.maximum(origin, low[::-1])
        hi = np.minimum(origin + 64, high[::-1])

        def region(start):
            return tuple(slice(a, b) for a, b in zip(lo - start, hi - start, strict=True))

        box[region(low[::-1])] = data[region(origin)]
        return sha256(data.tobytes()).hexdigest()

    with ThreadPoolExecutor(workers) as pool:
        hashes = list(pool.map(fill, keys))
    proof = {
        "tiles": len(keys),
        "absent": hashes.count(None),
        "zyx_and_sha256": [[*k, h] for k, h in zip(keys, hashes, strict=True)],
    }

    def evaluate(q):
        values = map_coordinates(
            box,
            (q - low).T[::-1],
            order=1,
            mode="constant",
            cval=0,
            prefilter=False,
            output=np.uint8,
        )
        # A zero in any trilinear neighbor with positive weight invalidates
        # the sample. Never darken valid material by mixing it with mask fill.
        r = q - low
        missing = np.zeros(len(q), bool)
        for i in range(8):
            near = np.where((i >> np.arange(3)) & 1, np.ceil(r), np.floor(r)).astype(int)
            missing |= box[tuple(near.T[::-1])] == 0
        values[missing] = 0
        return values

    return evaluate, proof


def render(tag, cache, out, offline, workers):
    site = next(s for s in SAMPLES["sites"] if s["id"] == tag)
    pair = PAIRS[site["key"]]
    model = get_map(pair["A"]["id"], pair["C"]["id"])
    original = load(site)
    bundle = {}
    meta = {
        "site": tag,
        "volume_ids": [model["source"], model["target"]],
        "map": model["sha256"],
        "uv": site["uv"],
        "step": STEP,
        "radius": RADIUS,
        "side": XY,
        "pitch_um": model["pitch_um"],
        "area_mm2": surface_area(original, model["pitch_um"]),
        "methods": CASES[tag],
        "xy": {},
    }
    for side, methods in (("A", ["source"]), ("C", CASES[tag][1:])):
        reader = Reader(pair[side], cache, offline=offline)
        coordinates = {}
        for name in methods:
            mesh = original if name == "source" else transfer_grid(original, model, name)[0]
            bundle[name + "_vertices"] = mesh.xyz
            points, valid = sample_grid(mesh)
            coordinates[name] = (points, valid)
        center = np.array(site["origins"][int(side == "C")]) + site["side"] // 2
        meta["xy"][side] = center.tolist()
        y, x = np.mgrid[-XY // 2 : XY // 2, -XY // 2 : XY // 2]
        plane = (np.stack([x, y, np.zeros_like(x)], axis=-1) + center).reshape(-1, 3)
        sample, meta[side] = gather(
            reader, [plane] + [p[g] for p, g in coordinates.values()], workers
        )
        bundle[side + "_xy"] = sample(plane).reshape(XY, XY)
        # Bit check the center of the fixed plane against the study display volume.
        native = gzip.decompress((DEMO / site["pixels"]["file"]).read_bytes())
        n = site["side"]
        tile = np.frombuffer(native, "u1").reshape(2, n, n, n)[int(side == "C"), n // 2]
        margin = (XY - n) // 2
        np.testing.assert_array_equal(tile, bundle[side + "_xy"][margin:-margin, margin:-margin])
        for name, (points, valid) in coordinates.items():
            image = np.zeros(valid.shape, np.uint8)
            image[valid] = sample(points[valid])
            bundle[name + "_fiber"] = image
        meta[side]["blank_pixels"] = {
            k: int(np.count_nonzero(bundle[k] == 0))
            for k in [side + "_xy"] + [name + "_fiber" for name in methods]
        }
        print(
            tag,
            side,
            meta[side]["tiles"],
            "chunks checked,",
            meta[side]["absent"],
            "indexed blanks",
            flush=True,
        )
        del sample
        reader.tile.cache_clear()
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / (tag + ".npz"), **bundle)
    meta["arrays"] = {k: sha256(v.tobytes()).hexdigest() for k, v in bundle.items()}
    (out / (tag + ".json")).write_text(json.dumps(meta, indent=2) + "\n")
    print(tag, round(meta["area_mm2"], 2), "square mm, illustrated only", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=5, choices=range(1, 13))
    p.add_argument("--offline", action="store_true")
    p.add_argument("sites", nargs="*")
    a = p.parse_args()
    for tag in a.sites or CASES:
        render(tag, a.cache, a.out, a.offline, a.workers)
