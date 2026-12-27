"""Read small, verified, level-zero CT regions from the public PHerc1447 bucket.

Coordinates passed to crop() are half-open XYZ. Native blocks are returned in
ZYX order. A missing shard is distinct from a failed request or corrupt tile.
"""

from __future__ import annotations

import hashlib
import itertools
import re
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import google_crc32c
import numpy as np
import requests
import vc_delta3d

BASE = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/PHerc1447/"
A = "20250521151220"
B = "20261223111419"
C = "20261223155235"
PITCH = {A: 8.64, B: 8.139, C: 8.64}
SHAPES = {A: (8343, 8343, 24297), B: (8732, 8732, 23878), C: (8343, 8343, 24298)}
URLS = {
    A: BASE + "volumes/20250521151220-8.640um-1.2m-116keV-masked-fast-q1-c64-v0.3.2.vcd3d.zarr/0/",
    B: BASE + "volumes/20261223111419-8.139um-1.6m-99keV-masked-fast-q1-c64-v0.3.2.vcd3d.zarr/0/",
}
HEADERS = {
    A: "cd227cf54ae71ff1942136ac8ba3b77db6ab2218cc3bc1b6fb60dfd5ff9390a1",
    B: "23463297b88444457f45c896d1b5e296ee7b96c511e457f923e8c617e2c669a5",
}
INDEX_BYTES = 16**3 * 16 + 4
ABSENT = (2**64 - 1,) * 2


def sha(data):
    return hashlib.sha256(data).hexdigest()


def array_hash(a):
    return sha(np.ascontiguousarray(a).tobytes())


class _Anonymous(requests.auth.AuthBase):
    def __call__(self, req):
        # No ambient .netrc credentials. Retain TLS and proxy configuration.
        req.headers.pop("Authorization", None)
        return req


_client = threading.local()


def _session():
    if not hasattr(_client, "http"):
        s = requests.Session()
        s.auth = _Anonymous()
        s.headers.update({"Accept-Encoding": "identity", "User-Agent": "Vesuvius-ScanPair/1.0"})
        _client.http = s
    return _client.http


def fetch(url, *, limit=1048576, offset=None, count=None, missing_ok=False):
    """GET one item or a strict byte range. Return payload and total object size."""
    if (
        not url.startswith(BASE)
        or ".." in url
        or not re.fullmatch(r"[a-zA-Z0-9._/-]+", url[len(BASE) :])
    ):
        raise ValueError("Only exact public PHerc1447 addresses are supported")
    headers = {}
    if offset is not None and count is None:
        raise ValueError("A byte offset requires a count")
    if count is not None:
        if not 0 < count <= limit or (offset is not None and offset < 0):
            raise ValueError("Invalid byte range")
        headers["Range"] = (
            f"bytes=-{count}" if offset is None else f"bytes={offset}-{offset + count - 1}"
        )
    for trial in range(4):
        wait = 0.5 * 2**trial
        try:
            with _session().get(
                url, headers=headers, stream=True, allow_redirects=False, timeout=(10, 35)
            ) as r:
                if r.status_code == 404 and missing_ok:
                    return None, 0
                if r.status_code == 429 or r.status_code >= 500:
                    after = r.headers.get("Retry-After", "")
                    if after.isdigit():
                        wait = max(wait, int(after))
                    if wait > 90:
                        raise ValueError(f"Public reads rate limited. Retry in {wait} seconds.")
                    raise OSError(f"Transient HTTP {r.status_code} from public store")
                if r.status_code != (206 if count else 200):
                    raise ValueError(f"Unexpected HTTP {r.status_code} for {url}")
                size = int(r.headers.get("Content-Length", -1))
                if size <= 0 or size > limit:
                    raise ValueError("Unexpected public object length")
                total = size
                if count:
                    spec, sep, tot = r.headers.get("Content-Range", "").partition("/")
                    if not sep or not tot.isdigit():
                        raise ValueError("Missing CT byte range")
                    total = int(tot)
                    start = total - count if offset is None else offset
                    if (
                        start < 0
                        or size != count
                        or start + count > total
                        or spec != f"bytes {start}-{start + count - 1}"
                    ):
                        raise ValueError("Incorrect CT byte range")
                data = r.content
                if len(data) != size:
                    raise OSError("Incomplete public object")
                return data, total
        except (requests.RequestException, OSError):
            if trial == 3:
                raise
            time.sleep(wait)


@lru_cache(maxsize=2)
def verify_volume(volume):
    raw, _ = fetch(URLS[volume] + "zarr.json", limit=8192)
    if sha(raw) != HEADERS[volume]:
        raise ValueError("Native CT metadata changed. Recheck shape, voxel size and codec.")
    return True


def parse_index(raw):
    if len(raw) != INDEX_BYTES or google_crc32c.value(raw[:-4]) != struct.unpack("<I", raw[-4:])[0]:
        raise ValueError("CT shard index CRC32C mismatch")
    return np.frombuffer(raw[:-4], "<u8").reshape(16, 16, 16, 2)


@lru_cache(maxsize=256)
def _index(shard):
    raw, total = fetch(shard, count=INDEX_BYTES, missing_ok=True)
    return (None if raw is None else parse_index(raw)), total


def _key(volume, k):
    return URLS[volume] + "c/" + "/".join(str(i // 16) for i in k)


def _tile(shard, index, total, k):
    if index is None:
        return None
    position = tuple(i % 16 for i in k)
    offset, n = entry = tuple(map(int, index[position]))
    if entry == ABSENT:
        return None
    if not 0 < n <= 1048576 or offset + n > total - INDEX_BYTES:
        raise ValueError("CT tile outside shard")
    payload, size = fetch(shard, offset=offset, count=n)
    if size != total:
        raise ValueError("CT shard changed during read")
    decoded = vc_delta3d.decompress(payload, 64**3)
    return np.frombuffer(decoded, np.uint8).reshape(64, 64, 64)


def crop(volume, lower, upper, *, workers=4, audit=None):
    """Download a bounded rectangular block. Absent tiles yield zero and an audit flag."""
    if volume not in URLS:
        raise ValueError("Select the original A or repeat B volume")
    lo, hi = np.asarray(lower), np.asarray(upper)
    if (
        lo.shape != (3,)
        or hi.shape != (3,)
        or lo.dtype.kind not in "iu"
        or hi.dtype.kind not in "iu"
        or np.any(lo < 0)
        or np.any(hi > SHAPES[volume])
        or np.any(lo >= hi)
    ):
        raise ValueError("Expected in-frame half-open XYZ voxel bounds")
    b, e = lo.astype(np.int64)[::-1], hi.astype(np.int64)[::-1]
    spans = [range(int(i), int(j)) for i, j in zip(b // 64, (e + 63) // 64, strict=True)]
    if np.prod([len(r) for r in spans]) > 512 or np.prod(e - b) > 64 * 1024**2:
        raise ValueError("Region too large. Choose a smaller box.")
    verify_volume(volume)
    coords = list(itertools.product(*spans))
    indices = {k: _index(k) for k in sorted({_key(volume, t) for t in coords})}

    def load(k):
        shard = _key(volume, k)
        return _tile(shard, *indices[shard], k)

    out = np.zeros(e - b, np.uint8)
    with ThreadPoolExecutor(max_workers=min(workers, 6)) as pool:
        for k, tile in zip(coords, pool.map(load, coords), strict=True):
            if audit is not None:
                audit({"zyx": list(k), "sha256": array_hash(tile) if tile is not None else None})
            if tile is None:
                continue
            p = np.array(k) * 64
            start, stop = np.maximum(b, p), np.minimum(e, p + 64)

            def part(origin, start=start, stop=stop):
                return tuple(
                    slice(i, j) for i, j in zip(start - origin, stop - origin, strict=True)
                )

            out[part(b)] = tile[part(p)]
    return out
