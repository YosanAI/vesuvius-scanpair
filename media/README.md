# ScanPair walkthrough

[Play with transcript](https://vesuvius-scanpair.netlify.app/watch/) · [Download MP4](https://vesuvius-scanpair.netlify.app/watch/ScanPair.mp4) · [WebVTT](ScanPair.vtt) · [SubRip](ScanPair.srt) · [Try the scene](https://vesuvius-scanpair.netlify.app/#sample=0343-0892)

**87 seconds** · 1280 × 720 · 24 fps · H.264 with AAC audio · 9,756,285 bytes. English captions are burned in. The timed text files and [HTML transcript](../demo/src/watch.html) contain the same 32 cues. The English narration is synthetic, produced with OpenAI Sound. There is no music.

| Time | What is shown | How to check it |
| --- | --- | --- |
| 0–16 s | Why a saved trace can shift between reconstructions | Compare the same acquisition IDs in [the map table](../MAPS.md). |
| 16–32 s | An exaggerated diagram of a rotating residual | The pattern is a model. See [observed residuals](../research/figures/phase.png). It does not identify a scanner mechanism. |
| 32–51 s | A real 3D line, switching maps and comparing native fibers on PHerc0343 | [Viewer capture](viewer.png) · [225 mapped XYZ samples](trace.json) · [Fiber and XY comparison](../research/figures/0343-0892.png) |
| 51–70 s | The 2,160 primary and 412 trace checks, including missing references | [Study](../research/README.md) · [Counts by pair](../research/results/per-scroll.csv) |
| 70–87 s | Exporting PHerc1447 and reopening an edit in VC3D | [Browser ZIP manifest and receipt](export.json) · [Original export](../example/PHerc1447-interior-C.tifxyz/) · [Saved edits and evidence](../research/vc3d/README.md) |

PHerc0343 is a deliberately selected example outside the primary ten. The 11.67 to 2.38 µm change is the distance at **one measured site**, not a measurement of every point on the line. The study compares a frozen calibration rule to the best conventional fit per pair chosen in hindsight. The gain on volume points and loss on mesh points refer to that rule. The released PHerc1447 default uses the older full field. The VC3D demonstration used a disposable copy and narrow native CT windows. On the [wider view](../research/figures/1447-1047-wide.png), the original PHerc1447 contour crosses multiple visible layers. Check the source before using this grid.

## Check the evidence

Run these at the repository root in the [test environment](../research/REPRODUCE.md). The Python test independently recomputes both 3D lengths, predicted points and plane offsets. It also repeats the mesh export and compares the receipt and six TIFF planes. The browser check needs a built viewer and a browser with H.264 and AAC playback.

```sh
python -m pytest -q tests/test_walkthrough.py
ffmpeg -v error -xerror -i media/ScanPair.mp4 -map 0:v -map 0:a -f null -
python scripts/check_walkthrough.py --chromium /usr/bin/chromium
```

SHA-256 of `ScanPair.mp4` is `ba2c40052faf822db22aa36fd181a5978f865fa56fda8b4ad70626032dfaba29`.

CT, traces, film and derived samples are shared under [CC BY-NC 4.0](../LICENSES/CC-BY-NC-4.0.txt). Credit the Vesuvius Challenge, its tracing teams including Erwin Nieuwlaar for PHerc0343, and YosanAI for this adaptation. See [sources, changes and full attribution](../NOTICE.md).
