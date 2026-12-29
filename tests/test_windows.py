"""Independent checks on all seven trace windows, including public crop placement."""

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from scanpair import window
from scanpair.mesh import Mesh
from scanpair.reconstruction import get_map, inventory, load_source

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "demo/public/transfer"
SAMPLES = json.loads((PUBLIC / "samples.json").read_text())
INPUT = ROOT / "example/PHerc0343-A.tifxyz"


@pytest.mark.parametrize(
    "site", [s for s in SAMPLES["sites"] if s["segment"]], ids=lambda s: s["id"]
)
def test_inspection(site):
    index = inventory()
    model = get_map(index["pairs"][site["key"]]["source"])
    entry = SAMPLES["surfaces"][site["segment"]]
    data = gzip.decompress((PUBLIC / entry["file"]).read_bytes())
    g = np.frombuffer(data, "<f4").reshape(entry["rows"], entry["cols"], 3)
    mesh = Mesh(g, (g >= 0).all(-1), tuple(entry["scale"]), {})
    prov = {"input_sha256": index["meshes"][site["segment"]]["files"]}
    _, info = window.window_plan(mesh, model, prov, site["uv"])
    trim = (site["side"] - window.SIDE) // 2
    assert (np.asarray(site["origins"]) + trim).tolist() == info["origins"]
    assert info["source"] == site["source"]
    data = gzip.decompress((PUBLIC / site["pixels"]["file"]).read_bytes())
    sides = (site["side"],) * 3
    a = np.frombuffer(data, "u1").reshape((2,) + sides)
    data = window.encode(info, a[(slice(None),) + (slice(trim, trim + 96),) * 3])
    assert hashlib.sha256(data[:-32]).digest() == data[-32:]
    header, pixels = data[:-32].split(b"\n", 1)
    assert json.loads(header)["source"] == site["source"]
    assert (
        np.frombuffer(pixels, "u1").reshape(2, 96, 96, 96)[:, 24:72, 24:72, 24:72]
        == a[(slice(None),) + (slice(trim + 24, trim + 72),) * 3]
    ).all()


def test_windows_refuse_invalids(tmp_path, monkeypatch):
    from scanpair import native

    def never(*args, **kwargs):
        pytest.fail("unexpected network request")

    monkeypatch.setattr(native, "get", never)
    path = tmp_path / "check.spct"
    cache = tmp_path / "cache"
    with pytest.raises(ValueError, match="Incomplete CT cache"):
        window.export_window(INPUT, path, [132, 63], cache)
    assert not path.exists() and not cache.exists()
    with pytest.raises(ValueError, match="outside"):
        window.export_window(INPUT, path, [132, 63], INPUT / "cache")
    with pytest.raises(ValueError, match="valid source vertex"):
        window.export_window(INPUT, path, [-1, 63], cache, public=True)
    mesh, m, info = load_source(INPUT)
    v, u = np.argwhere(~mesh.valid)[0]
    with pytest.raises(ValueError, match="valid source vertex"):
        window.window_plan(mesh, m, info, [int(u), int(v)])
    empty = np.zeros((96,) * 3, "u1")
    with pytest.raises(ValueError, match="Empty"):
        window.encode({}, [empty, empty])
    path.write_bytes(b"keep")
    with pytest.raises(ValueError, match="fresh output"):
        window.export_window(INPUT, path, [132, 63], cache, public=True)
    assert path.read_bytes() == b"keep"


def test_unscored_window_on_public_trace():
    payload = (ROOT / "example/PHerc0343-u134-v58.spct").read_bytes()
    assert hashlib.sha256(payload).hexdigest() == (
        "f5c3497c979091d00d2d411f51d623881ed691fbe9d9071df31b1130d6ebf999"
    )
    header, pixels = payload[:-32].split(b"\n", 1)
    desc = json.loads(header)
    assert desc["uv"] == [134, 58] and desc["absent_tiles"] == [0, 0]
    _, expected = window.window_plan(*load_source(INPUT), desc["uv"])
    crops = np.frombuffer(pixels, "u1").reshape(2, 96, 96, 96)
    assert payload == window.encode(dict(expected, absent_tiles=[0, 0]), crops)
    # Cross-check every voxel also present in the independently extracted scored window.
    site = next(s for s in SAMPLES["sites"] if s["id"] == "0343-0892")
    raw = gzip.decompress((PUBLIC / site["pixels"]["file"]).read_bytes())
    saved = np.frombuffer(raw, "u1").reshape(2, 128, 128, 128)
    for i in range(2):
        lo = np.array(desc["origins"][i][::-1])
        base = np.array(site["origins"][i][::-1])
        left, right = np.maximum(lo, base), np.minimum(lo + 96, base + 128)
        assert (right > left).all()

        def cut(origin, left=left, right=right):
            return tuple(slice(a, b) for a, b in zip(left - origin, right - origin, strict=True))

        np.testing.assert_array_equal(crops[i][cut(lo)], saved[i][cut(base)])
