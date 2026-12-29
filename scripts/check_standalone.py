"""Open a built standalone file directly with networking disabled, using Playwright."""

from __future__ import annotations

import argparse
import base64
from pathlib import Path
from urllib.parse import urlsplit

from check_transfer import ROOT, layout, local_ct, ready, verify_export
from playwright.sync_api import sync_playwright

from scanpair.reconstruction import load_source


def check_notices(page):
    url = page.locator('a[download="ScanPair-Notices.txt"]').get_attribute("href")
    assert url.startswith("data:text/plain;charset=utf-8;base64,")
    notices = base64.b64decode(url.split(",", 1)[1], validate=True)
    for file in [ROOT / "LICENSE", ROOT / "NOTICE.md", *(ROOT / "LICENSES").glob("*.txt")]:
        assert file.read_bytes() in notices, file


def test_file(engine, path):
    with sync_playwright() as w:
        browser = getattr(w, engine).launch()
        print(engine, browser.version)
        ctx = browser.new_context(
            accept_downloads=True, viewport={"width": 1370, "height": 850}, offline=True
        )
        p = ctx.new_page()
        issues = []
        requests = []
        p.on("pageerror", lambda e: issues.append(str(e)[:240]))
        p.on(
            "request",
            lambda r: requests.append((r.method, urlsplit(r.url).scheme, r.resource_type)),
        )
        p.on("dialog", lambda d: d.dismiss())
        p.set_default_timeout(25000)
        p.goto(path.resolve().as_uri(), wait_until="domcontentloaded", timeout=60000)
        ready(p)
        layout(p)
        check_notices(p)
        mesh, model, _ = load_source(ROOT / "example/PHerc1447-interior-A.tifxyz")
        assert verify_export(p, mesh, model)["counts"]["retained"] == 14055
        local_ct(p)
        p.click('.modes a[href*="case="]')
        p.wait_for_selector("#export:enabled", timeout=45000)
        assert "Separate scans" in p.title()
        check_notices(p)
        p.click(".brand")
        ready(p)
        assert not issues, issues
        assert all(
            verb == "GET" and scheme in ("file", "data", "blob") for verb, scheme, kind in requests
        ), requests[:7]
        print(
            "Direct file passed. No external requests. Original route, export, local CT and return."
        )
        ctx.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--engine", choices=("chromium", "firefox"), default="firefox")
    a = parser.parse_args()
    test_file(a.engine, a.path)
