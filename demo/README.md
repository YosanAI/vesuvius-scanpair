# ScanPair viewer

**[Open the public viewer](https://vesuvius-scanpair.netlify.app/)** · [Install ScanPair](../README.md) · [Interpret an export](../docs/usage.md#read-a-browser-download)

The page opens on segment `20250502185519` at layer 15. The six examples contain measurements, including two weak results and the partially supported checkpoint. There is no volume server to configure. A modern browser with Web Crypto, gzip decompression and Canvas 2D is required. Serve the site over HTTPS or localhost.

## Controls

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

Open [localhost](http://127.0.0.1:8000/) in a browser. The build verifies the case list, payload digests, byte counts, decoded grid and image hashes and the numeric checkpoint. Only allowlisted files go into `dist/`. The app loads the selected surface volumes and axial data on demand and caches a limited number of decoded arrays. Failed requests and checksum errors block export until a successful retry.

[netlify.toml](../netlify.toml) uses `demo` as the base, runs `npm run build` and publishes `dist`. A manual deploy can publish that tested static directory. The free hosting platform can add its badge at response time. The [headers](public/_headers) allow its public inline script by digest and permit the viewport-dependent style element. The application itself uses local scripts and same-origin data. A future change in the hosting script may require reviewing that digest.

## Test the viewer

Run these from the repository root with the Python environment activated and the viewer already built.

```sh
python -m pip install -r requirements-viewer.txt .
python -m playwright install chromium
python scripts/check_viewer.py
python scripts/check_viewer.py --url https://vesuvius-scanpair.netlify.app/
```

Pass `--chromium /path/to/chromium` to use a system browser. The suite opens isolated browser contexts, checks widths from 320 to 1440 CSS pixels, exercises keyboard and touch events, changes methods and layers, reads both types of NumPy download, and compares probe intensities, coordinates, scores and support with the local data. The local suite additionally simulates a missing index and a truncated CT file. Touch uses browser emulation.

## Rebuild the data

From the repository root, use the [pinned viewer dependencies](../requirements-viewer.txt). Both commands require a new destination and use the same raw-input cache. Merge the resulting directories to get the structure of `demo/public/data/`. Keep generated files outside the tracked assets until verified. Add `--offline` after populating the cache.

```sh
python scripts/build_examples.py --cache cache/viewer --out output/surface
python scripts/native_sections.py --cache cache/viewer --out output/axial
cp -R output/axial/. output/surface/
python scripts/figures.py --out output/figures
```

The five benchmark examples are reconstructed from public input pins. The edge case uses the separately verified example inputs. The figures read the checked-in viewer measurements. The same gray window is used throughout. Install DejaVu Sans for the same typography.

Each surface `.bin` contains a gzip stream with 31 row-major uint8 planes followed by the full little-endian float32 XYZ lattice. The A file also contains the source-object and guard planes as uint8. [cases.json](public/data/cases.json) specifies shapes, addresses, method IDs and digests. An axial file contains 128² uint8 planes in the channel order of its adjacent JSON. Tiny differences in floating-point centre coordinates are allowed (absolute tolerance 10⁻⁸ voxel). The integer bounds, images and grid digests are checked separately.
