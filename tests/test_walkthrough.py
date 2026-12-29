"""Check the walkthrough evidence against the shipped A → C transformations."""

import hashlib
import json
from pathlib import Path

import numpy as np
import tifffile

from scanpair.reconstruction import export_mesh, get_map, predict

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "media"


def test_recorded_stroke_replays_in_three_dimensions():
    line = json.loads((MEDIA / "trace.json").read_bytes())
    model = get_map(line["source"], line["target"])
    assert line["map_sha256"] == model["sha256"]
    assert line["site"] == "0343-0892" and line["method"] == "guarded"
    assert line["pitch_um"] == model["pitch_um"]
    a = np.asarray(line["original"])
    c = np.asarray(line["alternate"])
    assert a.shape == c.shape == (225, 3)
    assert line["summary"]["kept"] == line["summary"]["samples"] == len(a)
    result = predict(a, model, line["method"])
    assert result.in_frame.all() and (result.wave_weight > 0).all()
    np.testing.assert_allclose(c, result.xyz, atol=1e-8, rtol=0)
    assert line["plane"] == "xy" and np.ptp(c[:, 2]) > 0.01
    for points, key in ((a, "lengthA"), (c, "lengthC")):
        length = np.linalg.norm(np.diff(points, axis=0), axis=1).sum() * model["pitch_um"]
        np.testing.assert_allclose(length, line["summary"][key], atol=1e-8, rtol=0)
    distance = np.max(np.abs(c[:, 2] - line["plane_centers"][1][2]))
    np.testing.assert_allclose(distance, line["summary"]["maxOffset"], atol=1e-8, rtol=0)


def test_recorded_export_reproduces_grid_and_mask(tmp_path):
    browser = json.loads((MEDIA / "export.json").read_bytes())
    folder = ROOT / "example/PHerc1447-interior-C.tifxyz"
    exported = tmp_path / "output.tifxyz"
    receipt = export_mesh(ROOT / "example/PHerc1447-interior-A.tifxyz", exported)
    assert {Path(k).name for k in browser["files"]} == {f.name for f in exported.iterdir()}
    assert len(browser["files"]) == 9
    assert browser["receipt"] == json.loads((folder / "transfer.json").read_bytes())
    assert browser["receipt"] == receipt
    for name in ("x", "y", "z", "mask", "region", "wave_weight"):
        f = name + ".tif"
        np.testing.assert_array_equal(tifffile.imread(folder / f), tifffile.imread(exported / f))


def test_walkthrough_digest_and_caption_times():
    movie = (MEDIA / "ScanPair.mp4").read_bytes()
    assert len(movie) < 10_000_000
    assert hashlib.sha256(movie).hexdigest() == (
        "ba2c40052faf822db22aa36fd181a5978f865fa56fda8b4ad70626032dfaba29"
    )
    vtt = (MEDIA / "ScanPair.vtt").read_text().strip().split("\n\n")
    srt = (MEDIA / "ScanPair.srt").read_text().strip().split("\n\n")
    assert vtt.pop(0) == "WEBVTT"
    assert len(srt) == len(vtt) == 32

    def seconds(stamp):
        h, m, s = stamp.split(":")
        return 3600 * int(h) + 60 * int(m) + float(s)

    end = 0
    for i, (sub, cue) in enumerate(zip(srt, vtt, strict=True), 1):
        number, times, content = sub.split("\n", 2)
        assert int(number) == i
        assert times.replace(",", ".") + "\n" + content == cue
        start, stop = map(seconds, times.replace(",", ".").split(" --> "))
        assert end <= start < stop <= 87
        assert content.strip()
        end = stop
    assert end > 85
