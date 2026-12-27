"""Small, pinned public inputs and offline input replay."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numcodecs
import numpy as np

from . import mesh, volumes
from .trace import segment_record
from .transforms import resource
from .volumes import B, array_hash, sha


def _match(blob, pin):
    if len(blob) != pin["n"] or sha(blob) != pin["h"]:
        raise ValueError("Trace object size or SHA-256 changed")


def _decode(payload, codec):
    size = 31 * 128 * 128
    if codec is not None:
        if (
            len(payload) < 16
            or int.from_bytes(payload[4:8], "little") != size
            or int.from_bytes(payload[12:16], "little") != len(payload)
        ):
            raise ValueError("Unexpected Blosc tile size")
        payload = numcodecs.get_codec(codec).decode(payload)
    if len(payload) != size:
        raise ValueError("Invalid original tile")
    return np.frombuffer(payload, "u1").reshape(31, 128, 128)


class Inputs:
    """Collect exact source bytes. Reuse a saved set without network fallback."""

    def __init__(self, archive=None, *, workers=4):
        self.archive = archive
        self.objects = {}
        self.used = {}
        self.workers = workers

    @classmethod
    def example(cls):
        return cls(load_arrays(resource("example.npz")))

    def _object(self, key, url, limit, optional=False):
        if self.archive is None:
            data, _ = volumes.fetch(url, limit=limit, missing_ok=optional)
        else:
            if key not in self.archive:
                raise ValueError(f"Missing replay object {key}")
            data = self.archive[key].tobytes()
            if len(data) > limit:
                raise ValueError("Unexpectedly large input")
            if not data and optional:
                data = None
        self.used[key] = np.frombuffer(data or b"", dtype="u1")
        return data

    def original(self, segment, source=None):
        """Read a verified tifxyz. Custom folders must match the named segment."""
        d = segment_record(segment)
        if source is not None:
            source = Path(source)
            if (
                source.is_symlink()
                or (source / "transfer.json").exists()
                or (source / "mask.tif").exists()
            ):
                raise ValueError("Expected the original, four-file trace")
        with tempfile.TemporaryDirectory(prefix="scanpair-") as tmp:
            for name, pin in d["files"].items():
                key = "mesh_" + name
                if source is None:
                    data = self._object(key, pin["url"], pin["n"])
                else:
                    path = source / name
                    if not path.is_file() or path.is_symlink() or path.stat().st_size != pin["n"]:
                        raise ValueError("Expected the original coordinate files for this ID")
                    data = path.read_bytes()
                    self.used[key] = np.frombuffer(data, dtype="u1")
                _match(data, pin)
                (Path(tmp) / name).write_bytes(data)
            m = mesh.read(tmp)
        if array_hash(m.xyz) != d["source_hash"] or m.scale != (0.05, 0.05):
            raise ValueError("Unexpected source coordinates")
        return m

    def layers(self, segment, box, ks):
        """Read just the Zarr v2 tiles of the official A surface volume."""
        d = segment_record(segment)
        origin = d["surface"] + "/0/"
        x, y, w, h = box

        def read(key):
            header = key == ".zarray"
            payload = self._object(
                "a_" + key.replace("/", "_"), origin + key, 8192 if header else 600000, not header
            )
            self.objects[key] = None if payload is None else {"n": len(payload), "h": sha(payload)}
            return payload

        raw = read(".zarray")
        if sha(raw) != d["surface_header_sha256"]:
            raise ValueError("Original surface header changed")
        head = json.loads(raw)
        sep = head.get("dimension_separator", ".")
        codec = head["compressor"]
        if not (
            head["shape"] == [31, d["rows"], d["cols"]]
            and head["chunks"] == [31, 128, 128]
            and head["dtype"] == "|u1"
            and head["order"] == "C"
            and head["zarr_format"] == 2
            and head["fill_value"] == 0
            and not head.get("filters")
            and (
                (codec is None and sep == "/")
                or (
                    isinstance(codec, dict)
                    and codec.get("id") == "blosc"
                    and codec.get("cname") == "lz4"
                    and sep == "."
                )
            )
        ):
            raise ValueError("Unexpected surface layout or codec")
        out = np.zeros((len(ks), h, w), dtype=np.uint8)
        present = np.zeros((h, w), dtype=bool)
        for i in range(y // 128, (y + h - 1) // 128 + 1):
            for j in range(x // 128, (x + w - 1) // 128 + 1):
                chunk = read(sep.join(("0", str(i), str(j))))
                if chunk is None:
                    continue
                tile = _decode(chunk, codec)
                x0, x1 = max(x, j * 128), min(x + w, j * 128 + 128)
                y0, y1 = max(y, i * 128), min(y + h, i * 128 + 128)
                dst = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x))
                out[(slice(None), *dst)] = tile[
                    ks, y0 - i * 128 : y1 - i * 128, x0 - j * 128 : x1 - j * 128
                ]
                present[dst] = True
        return out, present

    def block(self, lo, hi):
        bounds = np.array([lo, hi], dtype="<i8")
        if self.archive is None:
            audits = []
            block = volumes.crop(B, lo, hi, workers=self.workers, audit=audits.append)
            empty = sum(o["sha256"] is None for o in audits)
        else:
            if not np.array_equal(bounds, self.archive["bounds"]):
                raise ValueError("Native read bounds differ")
            block = self.archive["native"]
            empty = int(self.archive["absent"])
            if not 0 <= empty <= 512:
                raise ValueError("Bad absent tile count")
        if block.shape != tuple((bounds[1] - bounds[0])[::-1]) or block.dtype != np.uint8:
            raise ValueError("Wrong native block")
        self.used.update(bounds=bounds, native=block, absent=np.array(empty, dtype="<i8"))
        return block


def load_arrays(path):
    # Reject unbounded archives before their arrays are materialized.
    from zipfile import ZipFile

    with ZipFile(path) as z:
        if len(z.filelist) > 32 or sum(k.file_size for k in z.filelist) > 128 * 1024**2:
            raise ValueError("Oversize replay archive")
    with np.load(path, allow_pickle=False) as z:
        return dict(z)
