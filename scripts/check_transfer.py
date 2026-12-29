"""Check the compiled viewer with real browser events, downloads and independent Python readback.

Run from a built checkout. The optional --standalone server exposes only the supplied HTML.
Everything else, including maps, scripts, and CT pixels, must be embedded.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit
from zipfile import ZipFile

import numpy as np
import tifffile
from check_viewer import BUILD, CASES, ROOT, hosted
from PIL import Image
from playwright.sync_api import sync_playwright

from scanpair import window
from scanpair.mesh import Mesh, write
from scanpair.reconstruction import get_map, inventory, load_source, predict, transfer_grid

PUBLIC = BUILD / "transfer"
SAMPLES = json.loads((PUBLIC / "samples.json").read_bytes())
INDEX = inventory()
SITES = {x["id"]: x for x in SAMPLES["sites"]}
START = next(iter(SITES))
EXAMPLE = ROOT / "example/PHerc1447-A.tifxyz"
WIDTHS = (
    320,
    360,
    375,
    390,
    414,
    520,
    560,
    561,
    640,
    740,
    741,
    768,
    820,
    840,
    915,
    916,
    980,
    1024,
    1080,
    1081,
    1200,
    1201,
    1280,
    1366,
    1440,
    1920,
)


@contextmanager
def isolated(path):
    path = Path(path).resolve()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            with path.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            yield f"http://127.0.0.1:{srv.server_port}/"
        finally:
            srv.shutdown()
            th.join()


def delay(p):
    p.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")


def ready(p, site=START):
    if site:
        p.wait_for_function(
            """id=>document.getElementById('caseKind')?.textContent.includes(id)&&
          !document.getElementById('evidence').hidden""",
            arg=site,
            timeout=45000,
        )
    else:
        p.locator("#privateTitle").wait_for(state="visible")
    p.wait_for_selector('#workspace[aria-busy="false"]:not(.failed)')
    if not site or SITES[site]["segment"]:
        p.wait_for_selector("#exportMesh:enabled", state="attached")
    delay(p)


def layout(p):
    result = p.evaluate("""()=> {
      const check=['body','.wrap','.top','.picker','.scene','.tools','.inspector','#meshStage','.evidence',
          '.patient','.options','.sliceBar','.panelTitle','.coords','.actions','.modes','.details','.legend',
          '.meshBody','.metric','.caption','footer','dialog[open]'];
      const d=[];
      for(const name of check)for(const el of document.querySelectorAll(name)){
        const r=el.getBoundingClientRect();
        if(r.width && (r.x<-1||r.right>innerWidth+1||el.scrollWidth>el.clientWidth+1))
          d.push([name,r.x,r.right,el.scrollWidth-el.clientWidth]);
      }
      return d;
    }""")
    assert not result, (p.viewport_size, result)
    q = p.locator("#original").bounding_box()
    if q:
        assert abs(q["width"] - q["height"]) < 1


def snapshot(p, selector):
    return p.eval_on_selector(
        selector,
        """async c=>{
        const bytes=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
        return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)));
    }""",
    )


def grab(p, selector):
    with p.expect_download() as d:
        p.click(selector)
    item = d.value
    assert item.failure() is None
    data = item.path().read_bytes()
    item.delete()
    # Space separate user clicks. Chromium rate-limits bursts of Blob downloads.
    p.wait_for_timeout(165)
    return data


def load_bundled(site):
    sid = site["segment"]
    info = SAMPLES["surfaces"][sid]
    grid = np.frombuffer(gzip.decompress((PUBLIC / info["file"]).read_bytes()), "<f4").reshape(
        info["rows"], info["cols"], 3
    )
    return Mesh(grid, np.isfinite(grid).all(2) & (grid >= 0).all(2), tuple(info["scale"]), {})


def verify_export(p, mesh, m, method="auto", strict=False):
    p.wait_for_selector("#exportMesh:enabled")
    blob = grab(p, "#exportMesh")
    ref, region, weight, counts, choice = transfer_grid(mesh, m, method, strict)
    with ZipFile(BytesIO(blob)) as z:
        assert z.testzip() is None
        folder = m["scroll"] + "-" + m["target"] + ".tifxyz/"
        assert set(z.namelist()) == {
            folder + n
            for n in (
                "x.tif",
                "y.tif",
                "z.tif",
                "region.tif",
                "wave_weight.tif",
                "mask.tif",
                "preview.png",
                "meta.json",
                "transfer.json",
            )
        }

        def plane(name):
            return tifffile.imread(BytesIO(z.read(folder + name + ".tif")))

        actual = np.stack([plane(name) for name in "xyz"], axis=-1)
        np.testing.assert_array_equal(ref.xyz, actual)
        np.testing.assert_array_equal(255 * ref.valid, plane("mask"))
        np.testing.assert_array_equal(region, plane("region"))
        np.testing.assert_allclose(weight, plane("wave_weight"), rtol=0, atol=1e-7)
        meta = json.loads(z.read(folder + "meta.json"))
        receipt = json.loads(z.read(folder + "transfer.json"))
        assert receipt["method"] == choice
        assert receipt["map_sha256"] == m["sha256"]
        assert receipt["counts"] == counts
        assert receipt["support_only"] is strict
        assert receipt["output_grid_sha256"] == hashlib.sha256(actual.tobytes()).hexdigest()
        assert meta["coordinates"] == {"volume_uuid": m["target"], "scale_factor": 1}
        with TemporaryDirectory() as d:
            output = Path(d) / "test"
            expected = write(output, ref, {"target_volume": m["target"]})
            for name, val in json.loads((output / "meta.json").read_text()).items():
                assert val == meta[name], (name, val, meta[name])
            assert receipt["output_uuid"] == expected["output_uuid"]
        lut = np.array(
            [
                list(bytes.fromhex(r["color"][1:]))
                for _, r in sorted(receipt["region_codes"].items())
            ]
        )
        image = np.asarray(Image.open(BytesIO(z.read(folder + "preview.png"))).convert("RGB"))
        np.testing.assert_array_equal(lut[region], image)
    return receipt


def move(p, selector, a, b):
    loc = p.locator(selector)
    loc.scroll_into_view_if_needed()
    info = loc.bounding_box()

    def position(uv):
        return (info["x"] + uv[0] * info["width"], info["y"] + uv[1] * info["height"])

    p.mouse.move(*position(a))
    p.mouse.down()
    p.mouse.move(*position(b), steps=9)
    p.mouse.up()


def line(p, site, plane="xy"):
    p.click('[data-tool="draw"]')
    move(p, "#original", (0.23, 0.31), (0.78, 0.68))
    data = json.loads(grab(p, "#traceDownload"))
    assert data["plane"] == plane and data["site"] == site["id"]
    model = get_map(data["source"], data["target"])
    assert model["sha256"] == data["map_sha256"]
    a, b = np.array(data["original"]), np.array(data["alternate"])
    actual = predict(a, model, data["method"])
    assert len(a) > 8 and actual.in_frame.all()
    np.testing.assert_allclose(actual.xyz, b, rtol=0, atol=1e-6)
    if plane == "xy":
        z = site["origins"][0][2] + site["side"] // 2
        assert (a[:, 2] == z).all()
        expected = a[0] - np.array(site["origins"][0])
        np.testing.assert_allclose(
            expected[:2], np.array([0.23, 0.31]) * site["side"] - 0.5, atol=0.4
        )
        assert abs(np.median(a[:, 2] - b[:, 2])) > 1
    for field, points in [("lengthA", a), ("lengthC", b)]:
        assert (
            abs(
                np.linalg.norm(np.diff(points, axis=0), axis=1).sum() * model["pitch_um"]
                - data["summary"][field]
            )
            < 1e-6
        )
    p.click("#resetLine")
    p.click('[data-tool="point"]')


def switches(p, site):
    p.uncheck("#overlays")
    for plane in ("xy", "xz", "yz", "fiber"):
        if plane == "fiber" and not site["segment"]:
            assert p.is_disabled('[data-plane="fiber"]')
            continue
        p.click(f'[data-plane="{plane}"]')
        p.locator("#contrast").fill("151")
        p.locator("#targetOffset").fill("1")
        initial = snapshot(p, "#alternate")
        source = snapshot(p, "#original")
        assert source != initial
        methods = p.locator("#method option").evaluate_all("opts=>opts.map(o=>o.value)")
        for method in methods[1:] + methods[:1]:
            p.select_option("#method", method)
            assert snapshot(p, "#alternate") == initial
            assert snapshot(p, "#original") == source
            assert p.input_value("#contrast") == "151"
            assert "NaN" not in p.inner_text("#methodError")
    p.click("#resetView")
    ready(p, site["id"])


def catalog(p):
    p.click("#catalogButton")
    assert p.locator("#catalogPair option").count() == 18
    for key, rec in INDEX["pairs"].items():
        p.select_option("#catalogPair", key)
        p.wait_for_function(
            "sha=>document.getElementById('catalogBody').textContent.includes(sha)",
            arg=rec["sha256"],
        )
        assert rec["target"] in p.inner_text("#catalogBody")
        assert hashlib.sha256(grab(p, "#catalogSave")).hexdigest() == rec["sha256"]
    p.keyboard.press("Escape")
    print("Verified 18 map downloads and exact volume IDs.")


def sections(p, site):
    if "section" not in site:
        assert p.is_hidden("#fibers")
        return
    p.click("#fibers")
    p.wait_for_selector("#sheetReady:visible")
    layout(p)
    assert p.is_visible("#sheetCaution") == bool(site.get("inspection"))
    if site["id"] == "1447-1047":
        assert "crosses multiple visible layers" in p.inner_text("#sheetCaution")
    if site["id"] in ("1447-1047", "0343-0892"):
        assert p.is_visible("#wideStudy")
        target = "research/figures/" + site["id"] + "-wide.png"
        assert p.get_attribute("#wideStudy", "href").endswith(target) and (ROOT / target).is_file()
    else:
        assert p.is_hidden("#wideStudy")
    p.uncheck("#sheetOverlay")
    xy = snapshot(p, "#axialC")
    first = snapshot(p, "#sheetA")
    target = []
    for choice in site["section"]["methods"][1:]:
        p.select_option("#sheetMethod", choice)
        assert snapshot(p, "#axialC") == xy
        assert snapshot(p, "#sheetA") == first
        target.append(tuple(snapshot(p, "#sheetC")))
        err = site["error_vox"]["policy" if choice == "guarded" else choice]
        um = err * INDEX["pairs"][site["key"]]["pitch_um"]
        assert f"{um:.2f} µm" in p.inner_text("#fiberReport")
    assert len(set(target)) >= 2
    p.check("#sheetOverlay")
    assert snapshot(p, "#axialC") != xy
    p.click("#sheetZoom")
    assert snapshot(p, "#sheetA") != first
    p.keyboard.press("Escape")


def examples(p):
    for k, site in SITES.items():
        if k != START:
            p.select_option("#samples", k)
            ready(p, k)
        assert p.input_value("#samples") == k
        src = INDEX["pairs"][site["key"]]
        assert src["target"] == p.inner_text("#cID")
        m = get_map(src["source"], src["target"])
        switches(p, site)
        sections(p, site)
        assert hashlib.sha256(grab(p, "#downloadMap")).hexdigest() == src["sha256"]
        p.click("#mapDetails")
        assert m["sha256"] in p.inner_text("#methodInfo")
        p.keyboard.press("Escape")
        if site["segment"]:
            mesh = load_bundled(site)
            receipt = verify_export(p, mesh, m)
            assert receipt["segment"] == site["segment"]
            assert receipt["input_sha256"] == INDEX["meshes"][site["segment"]]["files"]
            if key_is_illustrated(k):
                line(p, site)
                p.click('[data-plane="fiber"]')
                line(p, site, "fiber")
                p.click("#resetView")
            if k == START:
                p.check("#supportOnly")
                strict = verify_export(p, mesh, m, strict=True)
                assert strict["counts"]["withheld"] > 0
                p.uncheck("#supportOnly")
                p.select_option("#method", "guarded")
                comparison = verify_export(p, mesh, m, "guarded")
                assert comparison["counts"]["new_wave_active"] > 0
                p.select_option("#method", "auto")
        else:
            assert p.locator("#exportMesh").is_hidden()
    print(
        "All native sites, fixed CT under method changes, real XY and tangent strokes, "
        "masks, receipts, region previews and ZIP readbacks passed."
    )


def key_is_illustrated(site):
    return site in (START, "0343-0892")


def interaction(p):
    p.click("#reference")
    p.click("#blind")
    assert p.inner_text("#cXYZ") == "Prediction hidden"
    assert p.is_disabled("#reveal") and p.is_disabled("#reference") and p.is_disabled("#mapDetails")
    assert p.inner_text("#methodError") == "Hidden"
    p.click("#following")
    ready(p, "0343-0892")
    assert p.inner_text("#cXYZ") == "Prediction hidden"
    p.click("#original", position={"x": 100, "y": 120})
    p.click("#alternate", position={"x": 110, "y": 121})
    mark = p.inner_text("#cXYZ")
    assert p.inner_text("#methodError") == "Hidden"
    p.click("#reveal")
    assert "µm" in p.inner_text("#readTitle") and p.inner_text("#cXYZ") != mark
    p.click("#resetView")
    p.click("#blinkCT")
    assert p.inner_text("#cChip") == "A"
    p.wait_for_function("()=>document.getElementById('cChip').textContent==='C'")
    p.click("#blinkCT")
    assert p.inner_text("#cChip") == "C"
    p.click("#expandMesh")
    old = snapshot(p, "#surface")
    move(p, "#surface", (0.43, 0.50), (0.76, 0.66))
    assert snapshot(p, "#surface") != old
    p.click('[data-mesh="uv"]')
    assert p.is_disabled("#meshPlus")
    p.click("#surface")
    if p.is_hidden("#selection"):
        # Some decimated surfaces have a central hole. Try visible vertices.
        for x in range(15, 86, 5):
            u = x / 100
            move(p, "#surface", (u, 0.51), (u, 0.51))
            if p.is_visible("#selection"):
                break
    assert "Nearest control" in p.inner_text("#selection")
    p.click('[data-mesh="3d"]')
    p.keyboard.press("Escape")
    p.click('[data-plane="xz"]')
    p.locator("#depth").fill("3")
    p.locator("#targetOffset").fill("-2")
    p.click("#zoomIn")
    p.select_option("#method", "ordinary")
    p.click("#share")
    url = p.url
    assert "sample=0343-0892" in url and "plane=xz" in url and "map=ordinary" in url
    assert "trim=-2" in url and "slice=3" in url and "zoom=1.50" in url
    p.reload()
    ready(p, "0343-0892")
    assert p.input_value("#method") == "ordinary" and p.input_value("#targetOffset") == "-2"
    assert p.inner_text("#zoomValue") == "1.5×"
    assert p.locator('[data-plane="xz"]').get_attribute("aria-pressed") == "true"
    p.click('[data-tool="pan"]')
    a = snapshot(p, "#original")
    move(p, "#original", (0.3, 0.48), (0.7, 0.51))
    assert a != snapshot(p, "#original")
    print(
        "Blind before selecting a new site, C marking, reveal, blink, rotation, UV picking, "
        "zoom, pan and share / reload passed."
    )


def local_files(p):
    p.click("#openFiles")
    assert p.locator("#sourceID option").count() == 19
    p.set_input_files("#files", [str(EXAMPLE / "x.tif")])
    p.locator('#fileStatus[data-error="true"]').wait_for()
    assert p.is_disabled("#applyFiles")
    p.set_input_files("#directory", str(EXAMPLE))
    p.wait_for_selector("#applyFiles:enabled")
    assert p.input_value("#sourceID") == "1447" and p.is_disabled("#sourceID")
    assert p.input_value("#targetID") == "20261223155235"
    p.click("#applyFiles")
    ready(p, None)
    assert p.is_hidden("#scene") and p.is_hidden("#share")
    mesh, m, prov = load_source(EXAMPLE)
    receipt = verify_export(p, mesh, m)
    assert receipt["input_sha256"] == prov["input_sha256"]
    assert receipt["counts"]["retained"] == 14377
    p.click("#backSamples")
    ready(p, "0343-0892")
    with TemporaryDirectory() as d:
        dest = Path(d) / "private.tifxyz"
        dest.mkdir()
        # A small original grid, with a 2x mask and fractional coordinates. No public file matches.
        v, u = np.mgrid[:10, :16]
        for name, values in zip("xyz", [2400 + u * 2.2, 3167 + v, 1759 + u + 0.3 * v], strict=True):
            tifffile.imwrite(dest / (name + ".tif"), values.astype("f4"), metadata=None)
        mask = np.ones((20, 32), np.uint8) * 255
        mask[1, 1] = 0
        tifffile.imwrite(dest / "mask.tif", mask, metadata=None)

        def submit(obj):
            (dest / "meta.json").write_text(
                json.dumps(dict(format="tifxyz", type="seg", scale=[0.05, 0.05], **obj))
            )
            p.set_input_files("#files", [str(f) for f in dest.iterdir()])

        p.click("#openFiles")
        for bad in [{"scale_factor": 2}, {"volume_uuid": m["target"]}, {"axes": "ZYX"}]:
            submit(bad)
            p.locator('#fileStatus[data-error="true"]').wait_for()
            assert p.is_disabled("#applyFiles")
        submit({})
        p.locator("#confirmBox").wait_for()
        p.select_option("#sourceID", "1447")
        assert p.is_disabled("#applyFiles")
        p.check("#confirm")
        p.click("#applyFiles")
        ready(p, None)
        mesh, m, _ = load_source(dest, m["source"], confirm_level_zero=True)
        receipt = verify_export(p, mesh, m)
        assert receipt["frame_evidence"] == "user-confirmed"
        assert receipt["counts"]["valid_source"] == 159
        p.click("#openFiles")
        submit({"coordinates": {"volume_uuid": m["source"], "scale_factor": 1, "axes": "XYZ"}})
        p.wait_for_selector("#applyFiles:enabled")
        assert p.is_disabled("#sourceID")
        p.click("#applyFiles")
        ready(p, None)
        assert verify_export(p, mesh, m)["frame_evidence"] == "metadata"
    p.click(".brand")
    ready(p)
    print(
        "Local folder import, private grid, scale, ID, axes checks, mask reduction and CLI comparison passed."
    )


def local_ct(p):
    # Build the same payload as the CLI using independent embedded 128³ crops.
    path = ROOT / "example/PHerc0343-A.tifxyz"
    mesh, m, prov = load_source(path)
    example = SITES["0343-0892"]
    _, header = window.window_plan(mesh, m, prov, example["uv"])
    raw = gzip.decompress((PUBLIC / example["pixels"]["file"]).read_bytes())
    voxels = np.frombuffer(raw, "u1").reshape(2, 128, 128, 128)[:, 16:112, 16:112, 16:112]
    header["absent_tiles"] = [0, 0]
    data = window.encode(header, voxels)
    previous = p.url
    p.click("#openFiles")
    p.set_input_files("#directory", str(path))
    p.click("#applyFiles")
    ready(p, None)
    p.click("#attachCT")
    assert p.is_visible("#useSample")
    p.click("#useSample")
    p.locator("#scene").wait_for()
    p.wait_for_selector("#reference", state="hidden")
    assert p.is_hidden("#share") and p.is_hidden("#evidence")
    p.click("#attachCT")
    assert "--uv 132 63" in p.inner_text("#windowCommand")
    assert p.is_enabled("#copyWindow")
    for width in [320, 390, 768, 1370]:
        p.set_viewport_size({"width": width, "height": 830})
        delay(p)
        layout(p)

    def load(b):
        p.set_input_files(
            "#windowFile",
            {"name": "test.spct", "mimeType": "application/octet-stream", "buffer": b},
        )

    invalid = data[:-1] + bytes([data[-1] ^ 1])
    load(invalid)
    p.get_by_text("Window checksum failed.", exact=False).wait_for()
    load(window.encode(dict(header, input_sha256={}), voxels))
    p.get_by_text("different grid or mask", exact=False).wait_for()
    load(window.encode(dict(header, target_volume=header["source_volume"]), voxels))
    p.get_by_text("Wrong map or reconstruction", exact=False).wait_for()
    load(data)
    p.locator("#windowDialog").wait_for(state="hidden")
    assert p.is_hidden("#share") and p.is_hidden("#evidence")
    assert "132, 63" in p.inner_text("#localNote")
    # A real CLI export at a different vertex has no stored study reference.
    p.click("#attachCT")
    p.set_input_files("#windowFile", str(ROOT / "example/PHerc0343-u134-v58.spct"))
    p.locator("#windowDialog").wait_for(state="hidden")
    assert "134, 58" in p.inner_text("#localNote")
    assert p.is_hidden("#share") and p.is_hidden("#evidence") and p.is_hidden("#reference")
    p.click('[data-plane="fiber"]')
    p.uncheck("#overlays")
    delay(p)
    fixed = snapshot(p, "#alternate")
    p.select_option("#method", "ordinary")
    p.wait_for_selector("#exportMesh:enabled")
    delay(p)
    assert fixed == snapshot(p, "#alternate")
    p.check("#overlays")
    p.click("#blind")
    p.click("#alternate")
    p.click("#reveal")
    assert "µm" in p.inner_text("#readTitle")
    p.click('[data-tool="draw"]')
    move(p, "#original", (0.28, 0.54), (0.72, 0.43))
    assert p.is_visible("#traceDownload")
    verify_export(p, mesh, m, "ordinary")
    assert p.url == previous
    p.click("#backSamples")
    ready(p)
    print(
        "Verified local CT, reference and link isolation, wrong grid, wrong volume, checksum, fixed fiber plane, marks and export."
    )


def sizes(p):
    for w in WIDTHS:
        p.set_viewport_size({"width": w, "height": 900 if w > 1200 else 768})
        delay(p)
        layout(p)
    print("No overflow at", len(WIDTHS), "widths from 320 to 1920.")
    p.set_viewport_size({"width": 1370, "height": 900})
    delay(p)


def mobile(browser, url, offline):
    for w in (320, 375, 390):
        ctx = browser.new_context(
            viewport={"width": w, "height": 770},
            is_mobile=True,
            device_scale_factor=2,
            has_touch=True,
        )
        p = ctx.new_page()
        p.goto(url + "#sample=0343-0892")
        ready(p, "0343-0892")
        if offline:
            ctx.set_offline(True)
        layout(p)
        p.tap("#openFiles")
        layout(p)
        p.tap('#local [aria-label="Close"]')
        p.tap("#catalogButton")
        p.wait_for_selector("#catalogSave:enabled")
        layout(p)
        p.tap('#catalog [aria-label="Close"]')
        p.tap('[data-tool="draw"]')
        box = p.locator("#original").bounding_box()
        cdp = ctx.new_cdp_session(p)

        def touch(action, x=None, y=None, *, box=box, cdp=cdp):
            pts = (
                []
                if x is None
                else [{"x": box["x"] + x * box["width"], "y": box["y"] + y * box["height"]}]
            )
            cdp.send("Input.dispatchTouchEvent", {"type": "touch" + action, "touchPoints": pts})

        touch("Start", 0.18, 0.34)
        touch("Move", 0.36, 0.4)
        touch("Move", 0.77, 0.57)
        touch("End")
        p.wait_for_selector("#traceDownload:visible")
        assert "points in C" in p.inner_text("#readout")
        layout(p)
        # Bring the control fully into view and let a touch fling settle before tapping.
        p.locator("#blind").evaluate("b=>b.scrollIntoView({block:'center',behavior:'instant'})")
        delay(p)
        p.wait_for_timeout(750)
        p.tap("#blind")
        p.wait_for_selector("#reveal:visible", timeout=5000)
        p.tap("#original")
        p.tap("#alternate", position={"x": 57, "y": 67})
        p.tap("#reveal")
        assert "µm" in p.inner_text("#readTitle")
        p.tap('[data-plane="fiber"]')
        p.tap("#zoomIn")
        assert p.inner_text("#zoomValue") == "1.5×"
        p.tap("#fibers")
        p.wait_for_selector("#sheetReady:visible")
        layout(p)
        p.tap("#sheetZoom")
        p.tap('#sheetView [aria-label="Close"]')
        p.tap('[data-mesh="uv"]')
        p.tap("#expandMesh")
        layout(p)
        ctx.close()
    print(
        "Touch strokes, dialogs, blind reveal, fiber, zoom and surface controls passed at 320, 375, 390."
    )


def failure_tests(browser, url):
    def respond(payload):
        return lambda route: route.fulfill(**payload)

    for suffix, response, reason in [
        ("maps/index.json", {"status": 503, "body": "down"}, "503"),
        ("maps/1447.json", {"status": 200, "body": "wrong"}, "Checksum"),
        (SITES[START]["pixels"]["file"], {"status": 200, "body": "wrong"}, "Checksum"),
    ]:
        ctx = browser.new_context()
        p = ctx.new_page()
        p.route("**/transfer/" + suffix, respond(response), times=1)
        p.goto(url)
        p.wait_for_selector("#notice")
        assert reason in p.inner_text("#notice")
        assert not p.is_enabled("#exportMesh")
        p.click("#retry")
        ready(p)
        ctx.close()
    print("Index, model and native-pixel failures blocked exports and recovered.")


def exercise(browser, url, offline, local):
    ctx = browser.new_context(viewport={"width": 1370, "height": 900}, accept_downloads=True)
    p = ctx.new_page()
    errors = []
    requests = []
    p.on("pageerror", lambda e: errors.append(str(e)[:400]))
    p.on("request", lambda r: requests.append((r.method, r.url.split("#")[0], r.resource_type)))
    p.on("dialog", lambda d: d.dismiss())
    p.set_default_timeout(20000)
    p.goto(url, wait_until="domcontentloaded")
    ready(p)
    assert p.title().startswith("ScanPair · Same scan")
    sizes(p)
    catalog(p)
    examples(p)
    p.click(".brand")
    ready(p)
    interaction(p)
    if offline:
        ctx.set_offline(True)
    local_files(p)
    local_ct(p)
    if offline:
        ctx.set_offline(False)
    p.click('.modes a[href*="case="]')
    p.wait_for_selector("#export:enabled", timeout=50000)
    assert "Separate scans" in p.title()
    for case in CASES:
        p.evaluate("id=>{location.hash='case='+id}", case)
        p.wait_for_function(
            """id=>document.getElementById('caseSelect').value===id&&
          !document.getElementById('export').disabled""",
            arg=case,
        )
    p.click(".brand")
    ready(p)
    assert not errors, errors
    allowed = {url}
    if not offline:
        allowed.update(
            urljoin(url, asset.relative_to(BUILD).as_posix())
            for asset in BUILD.rglob("*")
            if asset.is_file() and asset.name != "_headers"
        )
    for method, path, kind in requests:
        assert method == "GET", (method, path[:90])
        if offline:
            assert kind == "document", (kind, path[:90])
        u = urlsplit(path)
        if u.query:
            # Netlify adds this exact script on its public free tier. Chromium
            # also reports it as "other" during a cross-workflow reload.
            assert (
                not offline
                and not local
                and kind in {"script", "other"}
                and path == urljoin(url, "/.netlify/scripts/hud?variant=public")
            ), (kind, path[:90])
        else:
            assert path in allowed, (kind, path[:90])
    print("Both workflows and all six bookmarks.", len(requests), "known same-origin GETs.")
    ctx.close()
    mobile(browser, url, offline)
    if local:
        failure_tests(browser, url)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--url")
    group.add_argument("--standalone", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=args.chromium)
        try:
            if args.url:
                exercise(browser, args.url.split("#")[0], False, False)
            elif args.standalone:
                with isolated(args.standalone) as url:
                    exercise(browser, url, True, False)
            else:
                with hosted() as url:
                    exercise(browser, url, False, True)
        finally:
            browser.close()
