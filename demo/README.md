# ScanPair viewer

**[Same scan · New reconstruction](https://vesuvius-scanpair.netlify.app/)** · [Separate scans](https://vesuvius-scanpair.netlify.app/#case=R09.0) · [Walkthrough](https://vesuvius-scanpair.netlify.app/watch/) · [Install ScanPair](../README.md)

## Same scan · New reconstruction

The default route shows an original A reconstruction alongside C, a reconstruction of the same X-rays. The main views use native cubes with no registration warp applied to the images. All coordinates refer to level-zero XYZ voxel centers. The 11 examples include gains, ordinary fits, fallback, the only primary lost hit and the largest remaining error. These are illustrations chosen after scoring.

| Action | What to check |
| --- | --- |
| **Pick** or **Draw** on A | The C ring or polyline is the projection of mapped XYZ, with a depth readout. Dashed marks lie more than one voxel from the displayed plane. **Line** saves the 3D coordinates and lengths. |
| **XY**, **XZ**, **YZ**, **Fiber plane** | Use horizontal and vertical cuts to inspect depth. The fiber view is tangent to the UV grid where a local normal exists. The C view uses the same axes with an integer crop translation. |
| **Slice** and **C trim** | Move both planes, then move only C. Contrast and camera stay fixed when the map changes. Blink alternates A and C in the right pane. Zoom with the wheel or buttons and use the hand to pan. |
| **Blind check** | Start before picking a point. Mark C, adjusting trim if needed, and reveal. Your mark has its own 3D distance in µm. At a public example, **CT reference** is a separate image match at the original center. The study numbers do not follow a moving cursor. |
| **Fibers** | Seven public trace views compare native CT sampled along UV triangles. Changing maps changes the C sampling surface. The XY panels underneath keep the same CT pixels. Toggle true triangle intersections and zoom to 2×. |
| **3D** and **UV** | Rotate, zoom or select a vertex. On the four volume-only examples the points show calibration controls. Amber identifies extrapolation. Masking may remove the entire grid. |
| **Maps** and **Map JSON** | Check the exact original and alternate volume IDs, acquisition, calibration outcome and release method. Every map is loaded by ID. No private mesh is used for fitting. |
| **Open tifxyz** | Read one original folder. Verify any missing metadata in your own project first. Select a vertex and use **Open CT** for [local inspection](../MAPS.md#inspect-a-vertex-in-ct). **Export tifxyz** saves a new C grid and a [coverage receipt](../MAPS.md#understand-the-output). |
| **Copy link** | Save the public sample, map, plane and display settings. Drawings and manual marks remain private. Link sharing is disabled for local grids. |

Keyboard arrows move the cursor on a focused CT panel and rotate the focused mesh. Escape exits enlarged views and dialogs. On a narrow screen use the toolbar buttons for zoom and the hand to pan. For a real project verify the output at coordinate scale 1 in [VC3D](../research/vc3d/README.md).

The hosted app requests only same-origin assets. The hosting platform can log requests for public maps and examples. File bytes and user marks stay on the device. Use the standalone version for disconnected work. The optional Python command to fetch a local CT window contacts the public bucket only with an explicit public flag. See [data rights](../NOTICE.md).

## Separate scans

[Open the original workflow](https://vesuvius-scanpair.netlify.app/#case=R09.0) · [Interpret an NPZ export](../docs/usage.md#read-a-browser-download)

This route opens on segment `20250502185519` at layer 15. The six examples contain measurements, including two weak results and the partially supported checkpoint. There is no volume server to configure. A modern browser with Web Crypto, gzip decompression and Canvas 2D is required. Serve the site over HTTPS or localhost.

### Separate-scan controls

| Task | Pointer or touch | Keyboard |
| --- | --- | --- |
| Compare | Drag the split. Double-click the handle to centre it. | Focus the divider. Arrows move it, Shift takes larger steps, Home or End reveals an entire channel. |
| Inspect | Tap a location or enter full-raster X and Y. | Focus the image and use the arrows. Hold Shift to move five pixels. |
| Change depth | Move the slider, tap the profile or use the step buttons. | Brackets step through 0–30. The slider also takes arrow keys. |
| Navigate | Wheel or pinch to zoom. Drag the zoomed image to pan both channels. | Plus and minus zoom. Zero resets the view. F expands it. Escape returns. |
| Read support | Toggle validity or scan tint. | V changes validity and T changes tint. |
| Check geometry | Pick a curved section or the fixed axial slice. Drag the 3D trace to rotate. | Arrows move the section crosshair or turn the mesh. |

Amber identifies 116 keV A and cyan identifies 99 keV B. To compare gray levels, turn tint off. The displayed grayscale clips `(value − 27) × 1.68` to 0–255. The probes and downloads keep the original uint8 samples. The profile uses the selected surface pixel at every layer. The compact readout on phones follows the axial cursor separately when the axial plane is active.

The validity overlay marks both positive samples in green, A alone in amber, B alone in cyan and neither with dark hatching. A missing sample is unknown. Its zero placeholder has no biological or semantic meaning. The benchmark uses a stricter all-method, all-layer interior mask. Scores apply to the entire 128 × 128 window.

**Sections** provides two curved reslices through surface position and depth, plus a 128 × 128 axial plane in the A scanner. B is sampled at the mapped coordinates of those same A voxels. The axial plane stays fixed while the surface layer changes. Its marker is independent from the surface probe. The 3D view draws the transferred B grid, omits faces with invalid corners, and marks the selected patch in amber. The scale bar is in physical units. The display is a local inspection aid. Neither its surface nor an exact depth hit certifies the identity of the underlying sheet.

**Copy view** records the selected window and settings in a URL fragment. **Export pair** writes a local NumPy archive of the current window, never the display tint. See the [data notice](../NOTICE.md) before sharing.

## Build locally

Use Node.js 24 and npm. There are no external frontend packages.

```sh
cd demo
npm ci --no-audit --no-fund
npm test
npm run build
python -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Open [localhost](http://127.0.0.1:8000/) in a browser. The build verifies the map index, all reconstruction maps, CT payloads, surface and plane samples, the separate-scan case list, payload digests, byte counts, decoded grid and image hashes and the numeric checkpoint. Only allowlisted files go into `dist/`. The app loads the selected public assets on demand and caches a limited number of decoded arrays. Failed requests and checksum errors block export until a successful retry.

[netlify.toml](../netlify.toml) uses `demo` as the base, runs `npm run build` and publishes `dist`. A manual deploy can publish that tested static directory. The free hosting platform can add its badge at response time. The [headers](public/_headers) allow its public inline script by digest and permit the viewport-dependent style element. The application itself uses local scripts and same-origin data. A future change in the hosting script may require reviewing that digest.

## Standalone HTML

After building, run this from the demo directory.

```sh
npm run offline -- ../ScanPair-Offline.html
```

Open the resulting HTML directly in a modern desktop browser. It includes both workflows, all CT examples, 18 maps, the web fonts and JavaScript modules. Allow space for the roughly 70 MB file and its decoded images. Choose **Data & credits → Save credits and licenses (offline)** for the embedded notices. **Watch**, GitHub, external license links and copied online sample links use the internet when opened. The captioned [MP4](../media/ScanPair.mp4) is separate. Keep [NOTICE.md](../NOTICE.md) and [licenses](../LICENSES/) with the file when redistributing it. If managed browser settings prevent file URLs, serve the HTML from localhost.

## Test the viewer

Run these from the repository root with the Python environment activated and the viewer already built.

```sh
python -m pip install -r requirements-viewer.txt .
python -m playwright install chromium firefox
python scripts/check_transfer.py
python scripts/check_viewer.py
python scripts/check_transfer.py --standalone ScanPair-Offline.html
python scripts/check_standalone.py ScanPair-Offline.html --engine firefox
python scripts/check_standalone.py ScanPair-Offline.html --engine chromium
python scripts/check_walkthrough.py --chromium /usr/bin/chromium
```

The first two scripts and the walkthrough test also accept `--url https://vesuvius-scanpair.netlify.app/`. Pass `--chromium /path/to/chromium` to select an installed browser. For video testing use a build with H.264/AAC support. The transfer suite checks native pixels, drawing, fixed-plane method comparisons, private input, offline CT windows, invalid files, map digests, masks, ZIP readback, touch interaction and layouts between 320 and 1920 pixels. The standalone suite opens a real file with all networking disabled.

The separate-scan suite opens isolated browser contexts, checks widths from 320 to 1440 CSS pixels, exercises keyboard and touch events, changes methods and layers, reads both types of NumPy download, and compares probe intensities, coordinates, scores and support with the local data. The local suite additionally simulates a missing index and a truncated CT file. Touch uses browser emulation.

## Rebuild the data

For A → C native crops, traced surfaces, XY intersections, map regeneration and the all-grid JavaScript verification, see [research reproduction](../research/REPRODUCE.md). The rest of this section covers A → B.

From the repository root, use the [pinned viewer dependencies](../requirements-viewer.txt). Both commands require a new destination and use the same raw-input cache. Merge the resulting directories to get the structure of `demo/public/data/`. Keep generated files outside the tracked assets until verified. Add `--offline` after populating the cache.

```sh
python scripts/build_examples.py --cache cache/viewer --out output/surface
python scripts/native_sections.py --cache cache/viewer --out output/axial
cp -R output/axial/. output/surface/
python scripts/figures.py --out output/figures
```

The five benchmark examples are reconstructed from public input pins. The edge case uses the separately verified example inputs. The figures read the checked-in viewer measurements. The same gray window is used throughout. Install DejaVu Sans for the same typography.

Each surface `.bin` contains a gzip stream with 31 row-major uint8 planes followed by the full little-endian float32 XYZ lattice. The A file also contains the source-object and guard planes as uint8. [cases.json](public/data/cases.json) specifies shapes, addresses, method IDs and digests. An axial file contains 128² uint8 planes in the channel order of its adjacent JSON. Tiny differences in floating-point centre coordinates are allowed (absolute tolerance 10⁻⁸ voxel). The integer bounds, images and grid digests are checked separately.
