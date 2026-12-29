"""Anonymous, range-only VC-Delta3D reader. Arrays are ZYX. Bounds are half-open XYZ."""

import hashlib
import itertools
import os
import re
import struct
import threading
import time
from functools import lru_cache
from pathlib import Path

import google_crc32c
import numpy as np
import requests
import vc_delta3d

S3 = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/"
TRAILER = 65540
LOCAL = threading.local()
LOCKS = [threading.Lock() for _ in range(223)]
COUNTER = threading.Lock()
TOTAL = [0, 0]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def a_hash(a):
    return sha(np.ascontiguousarray(a).tobytes())


def get(url, start=None, n=None):
    if (
        not url.startswith(S3)
        or ".." in url
        or not re.fullmatch(r"PHerc[0-9A-Z]+/volumes/[a-zA-Z0-9._/-]+", url[len(S3) :])
    ):
        raise ValueError("Only public CT paths are permitted")
    if not hasattr(LOCAL, "session"):
        session = requests.Session()
        session.auth = lambda request: request
        session.headers.update(
            {"Accept-Encoding": "identity", "User-Agent": "ScanPair-reproduction/2"}
        )
        LOCAL.session = session
    headers = {}
    if n is not None:
        if not 0 < n <= 1048576 or (start is not None and start < 0):
            raise ValueError("Invalid range")
        headers["Range"] = f"bytes=-{n}" if start is None else f"bytes={start}-{start + n - 1}"
    for i in range(6):
        wait = 0.65 * 2**i
        try:
            with LOCAL.session.get(
                url, headers=headers, stream=True, timeout=(8, 35), allow_redirects=False
            ) as r:
                if r.status_code == 404 and start is None and n == TRAILER:
                    return b"", 0
                if r.status_code >= 500 or r.status_code == 429:
                    delay = r.headers.get("Retry-After", "")
                    if delay.isdigit():
                        wait = max(wait, int(delay))
                    if wait > 90:
                        raise ValueError("Rate limited. Retry later.")
                    raise OSError(f"Transient HTTP {r.status_code}")
                if r.status_code != (206 if n else 200):
                    raise ValueError(f"HTTP {r.status_code} from {url}")
                size = int(r.headers.get("Content-Length", -1))
                if not 0 < size <= 1048576:
                    raise OSError("Invalid length")
                if n:
                    spec = r.headers.get("Content-Range", "")
                    total = int(spec.split("/")[-1])
                    pos = start if start is not None else total - n
                    if pos < 0 or n != size or spec != f"bytes {pos}-{pos + n - 1}/{total}":
                        raise ValueError("Mismatched byte range")
                else:
                    total = size
                b = r.content
                if len(b) != size:
                    raise OSError("Partial response")
                with COUNTER:
                    TOTAL[0] += 1
                    TOTAL[1] += size
                return b, total
        except (requests.RequestException, OSError):
            if i >= 5:
                raise
            time.sleep(wait)


def cached(path, make, offline):
    with LOCKS[hash(path) % len(LOCKS)]:
        if path.is_file():
            raw = path.read_bytes()
            if len(raw) < 32 or hashlib.sha256(raw[32:]).digest() != raw[:32]:
                raise ValueError(f"Bad local checksum {path}")
            return raw[32:]
        if offline:
            raise FileNotFoundError(path)
        data = make()
        path.parent.mkdir(exist_ok=True, parents=True)
        tmp = path.with_suffix(f".{os.getpid()}.part")
        tmp.write_bytes(hashlib.sha256(data).digest() + data)
        tmp.replace(path)
        return data


def index(raw):
    if len(raw) != TRAILER or google_crc32c.value(raw[:-4]) != struct.unpack("<I", raw[-4:])[0]:
        raise ValueError("Shard index CRC32C mismatch")
    return np.frombuffer(raw[:-4], "<u8").reshape(16, 16, 16, 2)


class Reader:
    def __init__(self, volume, cache, level=0, offline=False):
        if level not in (0, 6) or not re.fullmatch("[0-9]{14}", volume["id"]):
            raise ValueError("Unexpected level or volume")
        self.path = Path(cache) / volume["id"] / str(level)
        self.base = S3 + volume["path"]
        self.level = level
        self.offline = offline
        self.shape = (np.array(volume["shape"]) + 2**level - 1) // (2**level)
        for key in ("zarr.json", f"{level}/zarr.json"):
            url = self.base + key
            raw = cached(self.path / key, lambda url=url: get(url)[0], offline)
            if sha(raw) != volume["headers"][key]:
                raise ValueError("Volume header changed: " + url)
        self.base += str(level) + "/c/"

        # Scope the caches to this volume. Do not keep old Reader objects alive.
        self.shard = lru_cache(maxsize=2048)(self._read_shard)
        self.tile = lru_cache(maxsize=128)(self._read_tile)

    def _read_shard(self, shard):
        def load():
            raw, total = get(self.base + shard, n=TRAILER)
            if raw:
                index(raw)
            return struct.pack("<Q", total) + raw

        raw = cached(self.path / "shards" / shard, load, self.offline)
        return (index(raw[8:]) if raw[8:] else None), struct.unpack("<Q", raw[:8])[0]

    def _read_tile(self, k):
        shard = "/".join(str(i // 16) for i in k)
        ix, total = self.shard(shard)
        if ix is None:
            return None
        start, n = map(int, ix[tuple(i % 16 for i in k)])
        if start == n == 2**64 - 1:
            return None
        if n <= 0 or start + n > total - TRAILER:
            raise ValueError("Outside indexed shard")

        def load():
            b, size = get(self.base + shard, start, n)
            if size != total:
                raise ValueError("Changed shard length")
            return b

        raw = cached(self.path / "tiles" / "-".join(map(str, k)), load, self.offline)
        if len(raw) != n:
            raise ValueError("Length differs from index")
        return np.frombuffer(vc_delta3d.decompress(raw, 64**3), np.uint8).reshape(64, 64, 64)

    def crop(self, lo, hi):
        lo, hi = np.asarray(lo), np.asarray(hi)
        if (
            lo.shape != (3,)
            or hi.shape != (3,)
            or lo.dtype.kind not in "iu"
            or hi.dtype.kind not in "iu"
            or np.any(lo < 0)
            or np.any(hi > self.shape)
            or np.any(lo >= hi)
            or np.prod(hi - lo) > 64 * 1024**2
        ):
            raise ValueError(f"Invalid volume bounds {lo} through {hi}")
        b, e = lo[::-1], hi[::-1]
        array = np.zeros(e - b, dtype=np.uint8)
        absent = 0
        keys = [range(i, j) for i, j in zip(b // 64, (e + 63) // 64, strict=True)]
        if np.prod([len(r) for r in keys]) > 512:
            raise ValueError("Too many chunks for a single request")
        for k in itertools.product(*keys):
            tile = self.tile(k)
            if tile is None:
                absent += 1
                continue
            p = np.array(k) * 64
            begin, finish = np.maximum(b, p), np.minimum(e, p + 64)

            def part(origin, begin=begin, finish=finish):
                return tuple(
                    slice(a, z) for a, z in zip(begin - origin, finish - origin, strict=True)
                )

            array[part(b)] = tile[part(p)]
        return array, absent
