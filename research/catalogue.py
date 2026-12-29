"""Check the public catalog and extract per-volume pins, credits and published baselines."""

import argparse
import gzip
import hashlib
import json
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import numpy as np
import requests

from scanpair.transforms import catalog as rescan_catalog

BUCKET = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/"
CAMPBELL = "https://raw.githubusercontent.com/campbelltron1/villa/2c0d964e8919718f4cad0d76d32ce554c2900ac2/transforms-20261223/"
CATALOG = "0a354596fb522753a1099151794b5b86b0090317c6813d78ebc1846549238876"
PRIMARY = ["1447", "1218", "0268", "0211", "0257", "1203", "0125", "0191", "0358", "0813"]
ADDITIONAL = ["0343", "0306B", "0175B", "0483A", "0139", "0814", "0490A", "0490B"]
ROOT = Path(__file__).resolve().parent


def digest(b):
    return hashlib.sha256(b).hexdigest()


def cached(path, url, pin=None):
    if path.exists():
        data = path.read_bytes()
    else:
        r = requests.get(url, timeout=(10, 90))
        r.raise_for_status()
        data = r.content
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
    if pin and digest(data) != pin:
        raise ValueError(f"Source changed: {url}")
    if not path.exists():
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    return data


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def unique(items):
    (item,) = list(items)
    return item


def origin(asset):
    orig = asset["origins"][0]
    if not any(
        root["url"] == "s3://vesuvius-challenge-open-data" and root["usage"] == "public-read"
        for root in orig["access_roots"]
    ):
        raise ValueError("Not an anonymous public bucket asset")
    return orig["path"]


def invert(m):
    m = np.asarray(m)
    assert m.shape == (3, 4) and np.linalg.det(m[:, :3]) > 0.90
    return np.linalg.inv(np.vstack((m, [0, 0, 0, 1])))[:3].tolist()


def volume(cache, v, source):
    p = v["properties"]
    assert p["license"]["name"] == "CC BY-NC 4.0" and p["data_format"] == "uint8"
    path = origin(unique(o for o in v["data"] if o["type"] == "ome-zarr-vcd3d"))
    assert path.startswith(v["sample_id"] + "/volumes/" + v["id"] + "-")
    out = {"id": v["id"], "shape": p["shape"][::-1], "path": path, "headers": {}}
    for level in ["", "0/", "6/"] if source else ["", "0/"]:
        rel = level + "zarr.json"
        b = cached(cache / path / rel, BUCKET + path + rel)
        h = json.loads(b)
        out["headers"][rel] = digest(b)
        if not level:
            info = h["attributes"]["ome"]["multiscales"][0]
            assert [a["name"] for a in info["axes"]] == list("zyx")
            for ds in info["datasets"]:
                if ds["path"] in ("0", "6"):
                    factor = 2 ** int(ds["path"])
                    units = {a.get("unit") for a in info["axes"]}
                    assert units in ({None}, {"micrometer"})
                    spacing = p["pixel_size_um"] if units == {"micrometer"} else 1
                    ops = ds["coordinateTransformations"]
                    assert ops[0] == {"type": "scale", "scale": [factor * spacing] * 3}
                    if len(ops) > 1:
                        assert len(ops) == 2 and ops[1]["type"] == "translation"
                        np.testing.assert_allclose(
                            ops[1]["translation"], [(factor - 1) * spacing / 2] * 3
                        )
                    out["axis_unit"] = "micrometer" if spacing != 1 else "voxel"
            continue
        scale = 2 ** int(level[:-1])
        assert h["shape"] == [(n + scale - 1) // scale for n in p["shape"]], (v["id"], h)
        assert h["data_type"] == "uint8" and h["fill_value"] == 0
        assert (
            h["zarr_format"] == 3 and h["chunk_grid"]["configuration"]["chunk_shape"] == [1024] * 3
        )
        c = h["codecs"][0]["configuration"]
        assert c["chunk_shape"] == [64] * 3 and c["index_location"] == "end"
        assert [a["name"] for a in c["index_codecs"]] == ["bytes", "crc32c"]
        assert c["codecs"][-1] == {
            "name": "vc-delta3d",
            "configuration": {"predictor": "fast", "quant": 1},
        }
    return out


def pair(cache, samples, key):
    name = "PHerc" + key
    s = samples[name]
    c = unique(
        v
        for v in s["volumes"].values()
        if "vctomo-pag1000" in v["long_id"]
        and v["id"].startswith("20261202" if key == "0306B" else "20261223")
    )
    a = unique(
        v
        for v in s["volumes"].values()
        if v["scan_id"] == c["scan_id"] and "pag" not in v["long_id"] and v["id"].startswith("2025")
    )
    scan = s["scans"][a["scan_id"]]
    assert scan["properties"]["license"]["name"] == "CC BY-NC 4.0"
    pitch = a["properties"]["pixel_size_um"]
    assert pitch == c["properties"]["pixel_size_um"] == scan["properties"]["pixel_size_um"]
    assert a["properties"]["energy_keV"] == c["properties"]["energy_keV"]
    result = {
        "scroll": name,
        "acquisition": a["scan_id"],
        "pitch": pitch,
        "keV": a["properties"]["energy_keV"],
        "primary": key in PRIMARY,
        "A": volume(cache, a, True),
        "C": volume(cache, c, False),
        "meshes": {},
    }
    listing = cached(
        cache / (name + ".xml"), BUCKET + "?list-type=2&delimiter=/&prefix=" + name + "/transforms/"
    )
    e = ET.fromstring(listing)
    assert e.findtext("{*}IsTruncated") == "false"
    dirs = [t.text for t in e.findall("{*}CommonPrefixes/{*}Prefix")]
    result["official_folders"] = dirs
    for block in s["sample"]["properties"].get("volume_transforms") or []:
        if block["from_volume_id"] != a["id"]:
            continue
        for t in block["transforms"]:
            if t["to_volume_id"] == c["id"]:
                result["official"] = {"matrix": t["matrix"], "steps": t["steps"]}
    path = c["id"] + "-to-" + a["id"] + "-r1/fit/transform.json"
    if key in PRIMARY:
        raw = cached(cache / "campbell" / name / path, CAMPBELL + name + "/" + path)
        tr = json.loads(raw)
        assert tr["fixed_volume"] == a["long_id"]
        result["campbell"] = {
            "matrix": invert(tr["transformation_matrix"]),
            "file": path,
            "sha256": digest(raw),
        }
    if any(c["id"] + "-to-" + a["id"] in p or a["id"] + "-to-" + c["id"] in p for p in dirs):
        raw = cached(cache / name / "transforms" / path, BUCKET + name + "/transforms/" + path)
        mat = invert(json.loads(raw)["transformation_matrix"])
        np.testing.assert_allclose(mat, result["official"]["matrix"], atol=1e-6)
        result["official"].update(file=path, sha256=digest(raw))
    if key in ("1447", "0211", "0306B", "0343", "0814"):
        for seg, rec in sorted(s["segments"].items()):
            if rec["original_volume_id"] != a["id"]:
                continue
            data = [
                o
                for o in rec["data"]
                if o["type"] == "tifxyz-transformed"
                and (o.get("parameters") or {}).get("target_volume") == a["id"]
            ]
            if not data:
                continue
            mesh = origin(unique(data))
            assert "-on-" + a["id"] + "-" in mesh and mesh.endswith(".tifxyz/")
            credits = rec["creation"]["metadata"].get("credits") or {}
            authors = credits.get("authors", [])
            if key == "1447" and seg.startswith("2026092818314"):
                authors = ["Youssef Nader"]
            result["meshes"][seg] = {"path": mesh, "credits": authors, "files": {}}
    print(name, result["A"]["id"], result["C"]["id"], len(result["meshes"]), dirs, flush=True)
    return result


def collect_meshes(cache, pairs):
    known = rescan_catalog()["segments"]

    def fetch(job):
        key, seg, info, fn = job
        rel = info["path"] + fn
        pin = None
        if key == "1447":
            item = known[seg]["files"][fn]
            assert item["url"] == BUCKET + rel
            pin = item["h"]
        b = cached(cache / "meshes" / (seg + ".tifxyz") / fn, BUCKET + quote(rel), pin)
        return info, fn, digest(b)

    jobs = [
        (k, s, i, f)
        for k, v in pairs.items()
        for s, i in v["meshes"].items()
        for f in ("meta.json", "x.tif", "y.tif", "z.tif")
    ]
    with ThreadPoolExecutor(8) as pool:
        for info, f, h in pool.map(fetch, jobs):
            info["files"][f] = h


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    cache = args.cache
    samples = json.loads(cached(cache / "catalog.json", BUCKET + "metadata.json", CATALOG))[
        "samples"
    ]
    with ThreadPoolExecutor(6) as pool:
        names = PRIMARY + ADDITIONAL
        pairs = dict(zip(names, pool.map(lambda k: pair(cache, samples, k), names), strict=True))
    collect_meshes(cache, pairs)
    write(args.out, pairs)


if __name__ == "__main__":
    main()
