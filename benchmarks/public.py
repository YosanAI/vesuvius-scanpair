"""Optional, read-only public data verification. Cache only SHA-256 pinned inputs."""

from __future__ import annotations

import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from match import remeasure
from metrics import ROOT, score

from scanpair import A, B, volumes
from scanpair.inputs import Inputs
from scanpair.trace import geometry, render, segment_record, transfer
from scanpair.transforms import METHODS
from scanpair.volumes import array_hash, sha


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Public:
    def __init__(self, cache, workers=3, offline=False):
        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.workers = workers
        self.offline = offline
        self.original = lru_cache(maxsize=2)(self.original)
        self.mesh = lru_cache(maxsize=8)(self.mesh)

    def verified(self, key, hash_, read):
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", key), "Invalid cache key")
        p = self.cache / key
        if p.is_symlink():
            raise ValueError(f"Refusing symlink {p}")
        if p.exists():
            data = p.read_bytes()
        else:
            if self.offline:
                raise FileNotFoundError(f"Missing cached {key}")
            data = read()
        require(sha(data) == hash_, f"Public input changed for {key}")
        if not p.exists():
            with tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as tmp:
                tmp.write(data)
            try:
                os.link(tmp.name, p)
            finally:
                Path(tmp.name).unlink()
        return data

    def block(self, name, volume, box, digest):
        data = self.verified(
            name + ".u8", digest, lambda: volumes.crop(volume, *box, workers=self.workers).tobytes()
        )
        return np.frombuffer(data, "u1").reshape(tuple((np.array(box[1]) - box[0])[::-1]))

    def position(self, row, pose):
        a = self.block(f"{row['id']:03d}-source", A, row["boxes"][0], row["hashes"]["source"])
        b = self.block(f"{row['id']:03d}-new", B, row["boxes"][1], row["hashes"]["new"])
        return remeasure(a, b, row, pose)

    def original(self, segment):
        saved = {}
        for file, pin in segment_record(segment)["files"].items():
            data = self.verified(
                segment + "-" + file,
                pin["h"],
                lambda pin=pin: volumes.fetch(pin["url"], limit=pin["n"])[0],
            )
            saved["mesh_" + file] = np.frombuffer(data, "u1")
        return Inputs(saved).original(segment)

    def mesh(self, segment, method):
        return transfer(self.original(segment), segment, method)[0]

    def layers(self, record):
        orig = segment_record(record["segment"])["surface"] + "/0/"
        saved = {}
        for key, pin in record["objects"].items():
            safe = key.replace("/", "_")
            data = self.verified(
                record["segment"] + "-" + safe,
                pin["h"],
                lambda key=key, pin=pin: volumes.fetch(orig + key, limit=pin["n"])[0],
            )
            saved["a_" + safe] = np.frombuffer(data, "u1")
        src = Inputs(saved)
        a, present = src.layers(record["segment"], record["box"], np.arange(31))
        require(src.objects == record["objects"], "Different A objects")
        require(
            array_hash(a) == record["A"] and array_hash(present) == record["A_present"],
            "A raster changed",
        )
        return a, present

    def window(self, record):
        name = record["id"]
        segment = record["segment"]
        box = record["box"]
        a, present = self.layers(record)
        raw = self.block(name, B, record["B_box"], record["B_hash"])
        origin, end = np.array(record["B_box"])
        original = self.original(segment)
        layers = np.arange(31)
        _, _, bounds = geometry(original, box, layers, A)
        require(np.array_equal(bounds, record["A_box"]), "A bounds changed")
        source = [a]
        for method in METHODS:
            m = self.mesh(segment, method)
            ref = record["methods"][method]
            require(array_hash(m.xyz) == ref["grid"], f"{name} {method} vertex difference")
            g, h, (lo, hi) = geometry(m, box, layers)
            require(
                np.array_equal([lo, hi], ref["block"])
                and (lo >= origin).all()
                and (hi <= end).all(),
                f"{name} {method} sample bounds",
            )
            local = tuple(
                slice(i, j) for i, j in zip((lo - origin)[::-1], (hi - origin)[::-1], strict=True)
            )
            block = raw[local]
            require(array_hash(block) == ref["raw"], "Native subregion mismatch")
            b, ok = render(g, h, block, lo)
            require(
                np.array_equal(ok, b > 0) and array_hash(ok.astype("u1") * 255) == ref["mask"],
                f"{name} {method} positivity check",
            )
            require(array_hash(b) == ref["pixels"], f"{name} {method} pixels changed")
            source.append(b)
        return np.stack(source), present

    def verify_windows(self, sites, reference, select=None):
        total = 0
        errors = []
        for index, rec in enumerate(sites):
            if select is not None and rec["id"] not in select:
                continue
            stacks, present = self.window(rec)
            m, g, h = score(stacks, present)
            err = float(abs(m - reference["matrices"][index]).max())
            require(
                err < 3e-10
                and np.array_equal(g, reference["coverage"][index])
                and np.allclose(h, reference["lateral"][index], rtol=0, atol=3e-10),
                "Window coefficient or guard differs",
            )
            total += m.size
            errors.append(err)
            print(f"{rec['id']}  {m.size} correlations verified", flush=True)
        require(errors, "No selected window")
        return {"windows": len(errors), "correlations": total, "maximum_difference": max(errors)}

    def verify_grids(self, segments):
        count = positive = 0
        with np.load(ROOT / "vertex_samples.npz", allow_pickle=False) as z:
            for key in segments:
                src = self.original(key)
                out, report = transfer(src, key, frame_only=True)
                a, b, pa, pb, off = z[key]
                require(
                    np.array_equal(
                        off,
                        (src.xyz[:, :, 2][out.valid] < 1503.5)
                        | (src.xyz[:, :, 2][out.valid] > 23199.5),
                    ),
                    "Height flags differ",
                )
                require(
                    not np.any((a > 0) & (pa == 0) | (b > 0) & (pb == 0)), "Signal on absent tile"
                )
                expected = (a > 0) & (b > 0) & (off == 0)
                valid = self.mesh(key, "direct").valid
                require(
                    np.array_equal(valid[out.valid], expected) and valid.sum() == expected.sum(),
                    "Vertex flags differ",
                )
                count += report["both_frames"]
                positive += int(valid.sum())
        return {"frames": count, "paired": positive}
