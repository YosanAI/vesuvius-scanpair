"""Headless Chromium checks against the local production build or its public URL."""

from __future__ import annotations

import argparse
import gzip
import json
import tempfile
import threading
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from scanpair.mesh import Mesh
from scanpair.trace import locate

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "demo/dist"
CATALOG = json.loads((BUILD / "data/cases.json").read_bytes())
CASES = {e["id"]: e for e in CATALOG["examples"]}


@contextmanager
def hosted():
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=BUILD, **kwargs)

        def log_message(self, *args):
            pass

        def end_headers(self):
            for item in (BUILD / "_headers").read_text().splitlines()[1:]:
                self.send_header(*item.strip().split(": ", 1))
            super().end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{srv.server_port}/"
        finally:
            srv.shutdown()
            thread.join()


def data(ex, key):
    buf = gzip.decompress((BUILD / "data" / ex["id"] / ex["files"][key]["file"]).read_bytes())
    _, _, w, h = ex["box"]
    values = np.frombuffer(buf, "u1", 31 * h * w).reshape(31, h, w)
    grid = np.frombuffer(buf, "<f4", int(np.prod(ex["shape"])) * 3, values.size).reshape(
        *ex["shape"], 3
    )
    return values, grid


def ready(page):
    # The router mounts this template after its stylesheet loads. Before then
    # Playwright treats a missing status element as hidden, even on a cold GET.
    page.locator("#status").wait_for(state="attached", timeout=42000)
    page.locator("#status").wait_for(state="hidden", timeout=42000)
    page.wait_for_function("document.querySelector('#scene').width>100")
    page.evaluate(
        "()=>new Promise(res=>requestAnimationFrame(()=>requestAnimationFrame(()=>res(true))))"
    )


def snapshot(page):
    return page.eval_on_selector(
        "#scene",
        """c=>{
      const a=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
      let h=0;
      for(let i=0;i<a.length;i+=52) h=(Math.imul(31,h)+a[i])|0;
      return h;
    }""",
    )


def layout(page):
    sizes = page.evaluate("""()=>Object.fromEntries(['body','#stage','.toolbar','#profile','.method','footer'].map(s=>{
      const e=document.querySelector(s),b=e.getBoundingClientRect();
      return [s,[b.x,b.width,b.right,e.scrollWidth-e.clientWidth]]
    }))""")
    for key, (left, width, right, extra) in sizes.items():
        assert left >= -1 and width > 0 and right <= page.viewport_size["width"] + 1, (key, sizes)
        assert extra <= 1, (key, sizes)
    rect = page.locator("#stage").bounding_box()
    assert abs(rect["width"] - rect["height"]) < 1


def verify_view(page, name, method):
    ex = CASES[name]
    x, y, _, _ = ex["box"]
    a, _ = data(ex, "original")
    b, grid = data(ex, method)
    vals = page.evaluate("""()=>{
      const el=s=>document.getElementById(s), range=el("layer");
      const x=+el('px').value,y=+el('py').value;
      const readings=[];
      for(let k=0;k<31;k++){
        range.value=String(k);range.dispatchEvent(new Event('input',{bubbles:true}));
        readings.push([el("aValue").textContent,el("bValue").textContent,+el("support").dataset.class,el("nativeB").textContent]);
      }
      range.value="15";range.dispatchEvent(new Event('input',{bubbles:true}));
      return [x,y,readings];
    }""")
    u, v, rec = vals
    mesh = Mesh(grid, (grid >= 0).all(-1), (0.05, 0.05), {})
    for k, (va, vb, support, coord) in enumerate(rec):
        left, right = int(a[k, v - y, u - x]), int(b[k, v - y, u - x])
        assert (va, vb) == (str(left or "—"), str(right or "—")), (name, method, u, v, k)
        assert support == (left > 0) + 2 * (right > 0)
        if k in (0, 15, 30):
            ref = locate(mesh, ex["segment"], u, v, k)["xyz"]
            assert np.max(np.abs(np.array(coord.split()[1:], float) - ref)) <= 0.00501
    if name != "edge":
        stats = ex["methods"][method]
        assert page.inner_text("#matches") == f"{stats['forward']} / 28"
        assert abs(float(page.inner_text("#texture")) - stats["texture"]) < 0.000051
    else:
        assert [int(page.inner_text("#" + i)) for i in ("aValue", "bValue")] == [132, 138]


def download(page, name, method, one=None):
    page.click("#export")
    page.locator('input[value="all" i]' if one is None else 'input[value="one"]').check()
    with page.expect_download() as event:
        page.click("#downloadBtn")
    ex = CASES[name]
    a, g = data(ex, "original")
    b, h = data(ex, method)
    sel = slice(None) if one is None else slice(one, one + 1)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "browser.npz"
        event.value.save_as(path)
        with np.load(path, allow_pickle=False) as z:
            meta = json.loads(z["metadata"].tobytes())
            assert meta["method"] == method and meta["segment"] == ex["segment"]
            assert meta["license"].endswith("/by-nc/4.0/")
            assert np.array_equal(z["images"], np.stack([a[sel], b[sel]]))
            assert np.array_equal(z["support"], (a[sel] > 0).astype("u1") + 2 * (b[sel] > 0))
            assert np.array_equal(z["source_xyz"], g) and np.array_equal(z["target_xyz"], h)
            assert z["present"].all()
            if name != "edge":
                assert int(z["guarded"].sum()) == ex["analysisPixels"]
            assert z["layers"].tolist() == np.arange(31)[sel].tolist()


def desktop(browser, url):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    r = page.goto(url, wait_until="domcontentloaded", timeout=50000)
    assert r.status == 200
    ready(page)
    layout(page)
    assert page.locator('a[href="https://github.com/YosanAI/vesuvius-scanpair"]').count() == 1
    for w, h in [
        (1280, 720),
        (1025, 768),
        (1024, 810),
        (841, 1050),
        (768, 1024),
        (550, 900),
        (390, 844),
        (360, 740),
        (320, 650),
        (1440, 900),
    ]:
        page.set_viewport_size({"width": w, "height": h})
        ready(page)
        layout(page)
    print("11 desktop and narrow layouts passed", flush=True)
    for name, ex in CASES.items():
        page.locator(f"[data-example='{name}']").click()
        ready(page)
        for method in ex["files"]:
            if method == "original":
                continue
            if page.input_value("#method") != method:
                page.select_option("#method", method)
                ready(page)
            verify_view(page, name, method)
        print(name, "all probes, depth steps, masks, XYZ and scores passed", flush=True)
    download(page, "edge", "direct")
    page.locator("#scene").press("ArrowRight")
    assert page.input_value("#px") == "1664"
    page.locator("#scene").press("[")
    assert page.input_value("#layer") == "14"
    page.locator("#layer").press("Home")
    assert page.input_value("#layer") == "0" and page.is_disabled("#prev")
    page.locator("#layer").press("End")
    assert page.input_value("#layer") == "30" and page.is_disabled("#next")
    page.locator("#profile").press("Home")
    page.locator("#profile").press("ArrowRight")
    assert page.input_value("#layer") == "1"
    page.locator('[data-example="R08.1"]').click()
    ready(page)
    page.select_option("#method", "spline")
    ready(page)
    page.click("#next")
    download(page, "R08.1", "spline", 16)
    download(page, "R08.1", "spline")
    print("NumPy downloads passed for 1 and 31 layers, including the checkpoint", flush=True)
    page.locator("#divider").press("Home")
    r1 = snapshot(page)
    page.locator("#divider").press("End")
    ready(page)
    assert snapshot(page) != r1
    page.locator("#divider").press("Shift+ArrowLeft")
    assert page.get_attribute("#divider", "aria-valuenow") == "90"
    page.click("#reset")
    ready(page)
    stage = page.locator("#stage").bounding_box()

    def at(x, y):
        return stage["x"] + x * stage["width"], stage["y"] + y * stage["height"]

    page.mouse.move(*at(0.5, 0.5))
    page.mouse.down()
    page.mouse.move(*at(0.28, 0.5), steps=6)
    page.mouse.up()
    assert abs(int(page.get_attribute("#divider", "aria-valuenow")) - 28) <= 1
    page.mouse.move(*at(0.68, 0.7))
    page.mouse.wheel(0, -200)
    page.wait_for_function("document.getElementById('zoomValue').value!=='1.0×'")
    ready(page)
    before = snapshot(page)
    page.mouse.down()
    page.mouse.move(*at(0.54, 0.45), steps=6)
    page.mouse.up()
    ready(page)
    assert snapshot(page) != before
    before = snapshot(page)
    page.click("#validity")
    ready(page)
    assert page.is_visible("#legend") and snapshot(page) != before
    before = snapshot(page)
    page.click("#color")
    ready(page)
    assert snapshot(page) != before
    page.click("#copyLink")
    shared = page.url
    assert "#case=R08.1" in shared and "method=spline" in shared
    page.reload(wait_until="domcontentloaded")
    ready(page)
    assert page.input_value("#method") == "spline" and page.input_value("#layer") == "16"
    assert page.get_attribute("#validity", "aria-checked") == "true"
    assert page.get_attribute("#color", "aria-checked") == "false"
    page.click("#expand")
    page.keyboard.press("Escape")
    assert page.get_attribute("#expand", "aria-pressed") == "false"
    page.click("[data-view=sections]")
    ready(page)
    for cut in ["x", "y", "axial"]:
        page.click(f'[data-cut="{cut}"]')
        ready(page)
        before = snapshot(page)
        page.mouse.click(*at(0.35, 0.31 if cut != "axial" else 0.5))
        ready(page)
        assert snapshot(page) != before, cut
    assert page.is_disabled("#layer")
    page.click("[data-view=trace]")
    ready(page)
    before = snapshot(page)
    page.locator("#scene").press("ArrowLeft")
    ready(page)
    assert snapshot(page) != before
    page.click("[data-view=compare]")
    ready(page)
    page.click("[data-dialog=guide]")
    assert page.is_visible("#guide")
    page.keyboard.press("Escape")
    assert not page.is_visible("#guide")
    page.locator("[data-dialog=study]").last.click()
    assert page.is_visible("#study")
    page.keyboard.press("Escape")
    assert not errors, errors
    ctx.close()
    print(
        "Divider, pan, wheel, keyboard, color, validity, deep link, cuts and 3D passed", flush=True
    )


def mobile(browser, url):
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=2,
        is_mobile=True,
        has_touch=True,
        accept_downloads=True,
    )
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(url, wait_until="domcontentloaded", timeout=50000)
    ready(page)
    layout(page)
    assert page.is_visible("#quickPoint")
    assert page.inner_text("#quickA") == "148" and page.inner_text("#quickB") == "175"
    rect = page.locator("#scene").bounding_box()

    def at(x, y):
        return {"x": rect["x"] + x * rect["width"], "y": rect["y"] + y * rect["height"]}

    page.touchscreen.tap(**at(0.25, 0.3))
    assert int(page.input_value("#px")) == 480
    page.locator("#next").tap()
    assert page.input_value("#layer") == "16"
    page.locator("#validity").tap()
    assert page.is_visible("#legend")
    rect = page.locator("#scene").bounding_box()
    assert page.inner_text("#quickA") == page.inner_text("#aValue")
    assert page.inner_text("#quickB") == page.inner_text("#bValue")
    session = ctx.new_cdp_session(page)

    def touch(kind, *args):
        session.send(
            "Input.dispatchTouchEvent",
            {"type": kind, "touchPoints": [dict(**at(*v), id=i) for i, v in enumerate(args)]},
        )

    touch("touchStart", (0.5, 0.5))
    touch("touchMove", (0.72, 0.5))
    touch("touchEnd")
    ready(page)
    assert abs(int(page.get_attribute("#divider", "aria-valuenow")) - 72) <= 1
    touch("touchStart", (0.25, 0.48), (0.56, 0.48))
    touch("touchMove", (0.12, 0.48), (0.85, 0.48))
    touch("touchEnd")
    ready(page)
    assert float(page.inner_text("#zoomValue")[:-1]) > 2
    before = snapshot(page)
    touch("touchStart", (0.26, 0.46))
    touch("touchMove", (0.46, 0.61))
    touch("touchEnd")
    ready(page)
    assert snapshot(page) != before
    page.select_option("#caseSelect", "R04.2")
    ready(page)
    assert page.inner_text("#matches") == "2 / 28"
    page.select_option("#method", "composed")
    ready(page)
    assert page.inner_text("#matches") == "1 / 28"
    page.locator("[data-view=trace]").tap()
    page.locator("#stage[data-mode=trace]").wait_for(timeout=4000)
    ready(page)
    rect = page.locator("#scene").bounding_box()
    assert page.get_attribute("#stage", "data-mode") == "trace"
    before = snapshot(page)
    touch("touchStart", (0.4, 0.5))
    for i in range(1, 6):
        touch("touchMove", (0.4 + i * 0.05, 0.5 - i * 0.01))
        page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>resolve(true)))")
    touch("touchEnd")
    ready(page)
    assert snapshot(page) != before
    assert not errors, errors
    ctx.close()
    print("Mobile tap, drag, pinch, pan, selection and trace rotation passed", flush=True)


def failures(browser, url):
    def unavailable(route):
        route.fulfill(status=503, body="Temporary failure")

    def truncated(route):
        route.fulfill(status=200, body=b"incomplete")

    for path, damage, intercept in [
        ("cases.json", "503", unavailable),
        ("R09.0/direct.bin", "checksum", truncated),
    ]:
        ctx = browser.new_context()
        page = ctx.new_page()
        page.route("**/data/" + path, intercept, times=1)
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_selector("#retry")
        message = page.inner_text("#loadMessage")
        assert damage in message, (path, message)
        assert page.is_disabled("#export")
        page.click("#retry")
        ready(page)
        assert page.is_enabled("#export")
        ctx.close()
    print("Failed index and corrupted CT both block export, retry recovers", flush=True)


def exercise(browser, url, local):
    url = url.split("#")[0] + "#case=R09.0"
    desktop(browser, url)
    mobile(browser, url)
    if local:
        failures(browser, url)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--chromium", help="installed Chromium executable, optional with Playwright browsers"
    )
    p.add_argument("--url", help="production URL, default starts a local server")
    a = p.parse_args()
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, executable_path=a.chromium)
        try:
            if a.url:
                exercise(b, a.url, False)
            else:
                with hosted() as u:
                    exercise(b, u, True)
        finally:
            b.close()
