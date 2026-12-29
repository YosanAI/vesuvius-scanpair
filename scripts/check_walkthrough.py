"""Test the published walkthrough, artifact links, transcript, navigation and playback."""

import argparse
import hashlib
import re
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urljoin

from check_viewer import hosted
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "media"


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def verify(browser, root):
    ctx = browser.new_context(viewport={"width": 1366, "height": 960})
    p = ctx.new_page()
    p.set_default_timeout(40000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    url = urljoin(root, "watch/")
    p.goto(url, wait_until="domcontentloaded")
    for key in ("ScanPair.mp4", "poster.jpg", "ScanPair.vtt", "ScanPair.srt"):
        # Fetch through the page so the check uses the viewer's origin, policy
        # and browser network settings, including managed HTTPS proxies.
        observed = p.evaluate(
            """async path => {
                const response = await fetch(path);
                if (!response.ok) throw Error(path + " returned " + response.status);
                const bytes = await response.arrayBuffer();
                const hash = await crypto.subtle.digest("SHA-256", bytes);
                return Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, "0")).join("");
            }""",
            urljoin(url, key),
        )
        assert observed == digest((MEDIA / key).read_bytes()), key
    p.click("summary")
    text = " ".join(p.locator("details p").all_inner_texts())
    script = " ".join(
        x
        for x in (MEDIA / "ScanPair.srt").read_text().splitlines()
        if x and not x.isdigit() and "-->" not in x
    )
    assert re.sub(r"\s+", " ", text) == script
    for w in (320, 375, 390, 768, 1024, 1366):
        p.set_viewport_size({"width": w, "height": 900})
        assert p.evaluate("document.body.scrollWidth<=innerWidth")
    playable = p.evaluate(
        """() => document.querySelector('video').canPlayType('video/mp4; codecs="avc1.64001f, mp4a.40.2"')"""
    )
    if playable:
        p.wait_for_function("() => document.querySelector('video').readyState >= 1")
        meta = p.eval_on_selector("video", "v=>[v.videoWidth,v.videoHeight,v.duration]")
        assert meta[:2] == [1280, 720] and abs(meta[2] - 87) < 0.05
        p.eval_on_selector("video", "async v=>{v.muted=true;v.playbackRate=4;await v.play()}")
        p.wait_for_function("() => document.querySelector('video').ended", timeout=65000)
        print("Played through the end at 4x.", meta)
    else:
        print(
            "H.264/AAC unavailable in this browser. Verify playback with a codec-enabled browser or ffmpeg."
        )
    p.get_by_role("link", name="Inspect the fibers").click()
    p.wait_for_selector("#sheetReady:visible")
    assert p.input_value("#samples") == "0343-0892" and not errors, errors
    ctx.close()
    print("Verified all film files, transcript, six widths and return to PHerc0343.")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--chromium")
    a.add_argument("--url")
    args = a.parse_args()
    with nullcontext(args.url) if args.url else hosted() as base, sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=args.chromium)
        try:
            verify(b, base)
        finally:
            b.close()
