"""Exercise the public readers without network access."""

import struct

import google_crc32c
import numpy as np
import pytest

from scanpair import A, B
from scanpair import volumes as v
from scanpair.inputs import Inputs, _decode
from scanpair.pair import make_pair
from scanpair.transforms import catalog


class Response:
    def __init__(self, status, payload=b"abcd", span=None):
        self.status_code = status
        self.headers = {"Content-Length": str(len(payload))}
        if span:
            self.headers["Content-Range"] = span
        self.content = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def stub(monkeypatch, *responses):
    queue = list(responses)
    requests = []

    class Session:
        def get(self, url, **kw):
            requests.append(kw)
            return queue.pop(0)

    monkeypatch.setattr(v, "_session", Session)
    monkeypatch.setattr(v.time, "sleep", lambda t: None)
    return requests


def test_missing_and_transport_errors_are_distinct(monkeypatch):
    addr = v.URLS[B] + "c/0/1/0"
    calls = stub(
        monkeypatch,
        Response(404),
        Response(404),
        Response(403),
        Response(503),
        Response(206, span="bytes 4-7/8"),
        Response(206, span="bytes 4-7/8"),
        Response(200),
    )
    assert v.fetch(addr, missing_ok=True) == (None, 0)
    with pytest.raises(ValueError, match="404"):
        v.fetch(addr)
    with pytest.raises(ValueError, match="403"):
        v.fetch(addr, missing_ok=True)
    assert v.fetch(addr, count=4, missing_ok=True) == (b"abcd", 8)
    assert calls[-1]["headers"] == {"Range": "bytes=-4"}
    assert not calls[-1]["allow_redirects"]
    with pytest.raises(ValueError, match="Incorrect CT byte range"):
        v.fetch(addr, offset=3, count=4)
    with pytest.raises(ValueError, match="HTTP 200"):
        v.fetch(addr, offset=0, count=4)
    assert len(calls) == 7
    with pytest.raises(ValueError):
        v.fetch("https://example.org/CT")
    with pytest.raises(ValueError):
        v.fetch(v.BASE + "../other")
    with pytest.raises(ValueError):
        v.fetch(addr, count=0)


def test_persistent_outage_is_never_an_empty_tile(monkeypatch):
    calls = stub(monkeypatch, *[Response(503) for _ in range(4)])
    with pytest.raises(OSError, match="Transient"):
        v.fetch(v.BASE + "a", missing_ok=True)
    assert len(calls) == 4


def test_index_checksum_and_byte_limits(monkeypatch):
    data = np.full((16, 16, 16, 2), 2**64 - 1, "<u8")
    data[1, 2, 3] = [1, 7]
    payload = data.tobytes()
    raw = payload + struct.pack("<I", google_crc32c.value(payload))
    assert len(raw) == v.INDEX_BYTES
    index = v.parse_index(raw)
    assert v._tile("s", index, len(raw) + 5, (1, 2, 4)) is None
    with pytest.raises(ValueError, match="outside shard"):
        v._tile("s", index, len(raw) + 5, (1, 2, 3))
    with pytest.raises(ValueError, match="CRC32C"):
        v.parse_index(b"\x00" + raw[1:])
    with pytest.raises(ValueError):
        v.parse_index(raw[:-1])


def test_xyz_crop_crosses_zyx_tiles(monkeypatch):
    monkeypatch.setattr(v, "verify_volume", lambda vol: True)
    monkeypatch.setattr(v, "_index", lambda shard: (None, None))

    def tile(shard, index, total, k):
        assert shard == v.URLS[B] + "c/0/0/0"
        assert k[0:2] == (2, 1)
        if k[2] == 1:
            return None
        zz, yy, xx = np.ogrid[:64, :64, :64]
        return (zz * 3 + 2 * yy + xx).astype("u1")

    monkeypatch.setattr(v, "_tile", tile)
    audit = []
    a = v.crop(B, [62, 65, 129], [67, 69, 132], audit=audit.append)
    assert a.shape == (3, 4, 5)
    assert a[0, 0].tolist() == [67, 68, 0, 0, 0]
    assert a[2, 3].tolist() == [79, 80, 0, 0, 0]
    assert audit[0]["zyx"] == [2, 1, 0] and audit[1]["sha256"] is None
    for box in [([-1, 0, 0], [1, 1, 1]), ([0, 0, 0], [3, 0, 3]), ([0, 0, 0], [5000, 5000, 5000])]:
        with pytest.raises(ValueError):
            v.crop(A, *box)


def test_missing_source_tile_is_not_a_measured_zero():
    ref = catalog()["example"]
    data = Inputs.example().archive
    data["a_0.16.12"] = np.empty(0, "u1")
    pair = make_pair(ref["segment"], ref["box"], inputs=Inputs(data))
    assert pair.metadata["source_objects"]["0.16.12"] is None
    assert not pair.present[:, :33].any() and pair.present[:, 33:].all()
    assert not pair.images[0, :, :, :33].any()
    assert not (pair.support[:, :, :33] & 1).any()
    assert np.any(pair.support[:, :, :33] == 2)
    assert np.any(pair.present & (pair.images[0, 15] == 0))
    del data["a_0.16.13"]
    with pytest.raises(ValueError, match="Missing replay object"):
        Inputs(data).layers(ref["segment"], ref["box"], [15])


def test_reject_bad_payloads_and_changed_sources(tmp_path):
    ref = catalog()["example"]
    with pytest.raises(ValueError, match="Blosc"):
        _decode(b"truncated", {"id": "blosc"})
    with pytest.raises(ValueError, match="tile"):
        _decode(b"truncated", None)
    io = Inputs.example()
    with pytest.raises(ValueError, match="bounds"):
        io.block([0, 0, 0], [1, 1, 1])
    io.archive["a_.zarray"][0] ^= 1
    with pytest.raises(ValueError, match="header changed"):
        io.layers(ref["segment"], ref["box"], [15])
    for key, data in io.archive.items():
        if key.startswith("mesh_"):
            (tmp_path / key[5:]).write_bytes(data.tobytes())
    mesh = Inputs().original(ref["segment"], tmp_path)
    assert mesh.valid.any()
    d = io.archive["mesh_x.tif"]
    d[-1] ^= 1
    (tmp_path / "x.tif").write_bytes(d.tobytes())
    with pytest.raises(ValueError, match="SHA-256"):
        Inputs().original(ref["segment"], tmp_path)
