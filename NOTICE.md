# Rights, credits and changes

## What you can reuse

| Material | Terms |
| --- | --- |
| Original Python, JavaScript, HTML, CSS, tests, build scripts, documentation text and original logo | [MIT](LICENSE), © 2026 YosanAI |
| Villa registration conventions, fitting and sampling code used or adapted here | [MIT](LICENSES/Villa-MIT.txt), © 2024 Vesuvius Challenge |
| Vesuvius Challenge CT from all included reconstructions, surface layers, tifxyz geometry and source metadata | [CC BY-NC 4.0](LICENSES/CC-BY-NC-4.0.txt) under the [official data terms](https://scrollprize.org/data) |
| Derived maps, fitted coefficients, control measurements, footprints, support flags and numerical benchmark data | Distributed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) to preserve source conditions wherever rights apply |
| Packaged examples, viewer samples, CT figures, video and public-grid exports | Adaptations of the above data under CC BY-NC 4.0. Rights to your own meshes stay with their owners. |
| Locally hosted Inter and IBM Plex Mono web fonts | SIL Open Font License 1.1. See [Inter](LICENSES/Inter-OFL.txt) and [IBM Plex](LICENSES/Plex-OFL.txt). |

The MIT grant covers software. It does not grant commercial rights to the scans or derived assets. The wheel contains both code and data, so its metadata lists both licenses. Preserve attribution, link the license, indicate changes and check source notices before reuse. Each dependency keeps its own license.

## Sources

Giorgio Angelotti, Stephen Parsons, Sean Johnson, Elian Rafael Dal Prà, Johannes Rudolph, Paul Tafforeau, Alessandro Mirone, Paul Henderson, Hendrik Schilling, Forrest McDonald, David Josey, Youssef Nader, C. Seth Parker, W. Brent Seales. *Vesuvius Challenge - CT Scans of Herculaneum Papyri*. Vesuvius Challenge.

PHerc1447 is held by the Biblioteca Nazionale di Napoli “Vittorio Emanuele III”, Officina dei Papiri Ercolanesi. Both acquisitions took place at ESRF Grenoble. Credit the Vesuvius Challenge and its contributing tracing and rendering teams. The scans and 18 original surface grids used here are listed in the [official catalog](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/metadata.json). The decoded catalog rechecked on December 28, 2026 had SHA-256 `0a354596fb522753a1099151794b5b86b0090317c6813d78ebc1846549238876`. Its scan and volume records identify CC BY-NC 4.0. The [bucket license](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/LICENSE.txt) and data page give that default for assets without an override.

* [Trace catalog](src/scanpair/data/catalog.json) records the original mesh files, their digests, surface stores and shape for every segment. The [volume reader](src/scanpair/volumes.py) pins level-zero descriptors. Preserve the segment and volume IDs with each crop.
* Youssef Nader supplied w058, w060 and w062, IDs `20260928183143`, `20260928183144` and `20260928183145`. See [ink-8um-pherc1447-surfaces](https://huggingface.co/datasets/YoussefMoNader/ink-8um-pherc1447-surfaces/tree/7e4d918712a8) and the catalog credits. The other fifteen records do not specify an individual author. w058 carries a [trace caveat](https://github.com/ScrollPrize/villa/issues/3076).
* [Same-scan input manifest](research/data/pairs.json) gives the acquisition, pitch, original A and alternate C URLs relative to the bucket, native header hashes, segment paths, contributor metadata and file hashes. It covers 36 reconstructions and 33 meshes. The 18 PHerc1447 meshes above are part of the 33. Additional credits follow the catalog.
* PHerc0211 `20261028201525` — Priyank Aranke. PHerc0343 `20261007213123` — Erwin Nieuwlaar. PHerc0306B `20261028110559` — Liam Warner (segmentation, ink) and Nicola Bodill (papyrology). The 12 PHerc0814 records have no individual author in the catalog field used here. Credit the tracing teams and preserve individual and institutional notices on the source assets.
* The viewer and walkthrough use contrast-adjusted native slices and samples interpolated along the supplied geometry. Missing areas are masked. The visualization of rotation is an exaggerated diagram. VC3D screenshots show local native target windows and a disposable geometry edit. The walkthrough has synthetic English narration created with OpenAI Sound. It contains no music.
* No legacy EduceLab-Scrolls images, ink prediction layers or manual ink labels are included.

## Methods

Ryan Campbell documented the reconstruction discrepancy in [Villa #3139](https://github.com/ScrollPrize/villa/issues/3139) and supplied [global transforms](https://github.com/campbelltron1/villa/tree/2c0d964e8919718f4cad0d76d32ce554c2900ac2/transforms-20261223). The separate-scan route through C uses a refitted field. In the same-scan study we invert his ten full-height C→A matrices and replay his published held-height fit separately. [wide.json](research/data/campbell/wide.json) is the unmodified [measurement file](https://github.com/campbelltron1/villa/blob/2c0d964e8919718f4cad0d76d32ce554c2900ac2/transforms-20261223/scripts/tf/wide.json) from that snapshot, SHA-256 `e77b990e261f8105adbf8a997ded98beabed18c550ec0e839cf0e48b6431bd1a`. Original credit and dataset conditions apply. PHerc0306B uses the inverted affine component of the exact official registration as a comparator. The new controls and models are described in the [study](research/README.md).

Johannes Rudolph and contributors developed the [Villa registration pipeline](https://github.com/ScrollPrize/villa/pull/2505). [Three upstream fit modules](research/vendor/villa/README.md) and their [MIT notice](research/vendor/villa/LICENSE) are included unchanged. ScanPair uses them on its own control points for a fit-only comparison. The [VC3D edit check](research/vc3d/README.md) used the official Linux application. Its binary is not bundled.

For prior work on canvas conventions, see Sebastien Chicoineau and Chris Thomas, [tifxyz-canvas-map](https://github.com/slchicoineau-creator/tifxyz-canvas-map/tree/21083f2de92c0bedf3081e7843ce84dd48c48e82), and their [Villa discussion](https://github.com/ScrollPrize/villa/issues/1912#issuecomment-6282845826). Their software maps between different renders of a segment. No code or lookup tables from that project are bundled here.

Thanks to [ScrollPrize/villa and its contributors](https://github.com/ScrollPrize/villa/tree/c8f498097390750cf514c4029281f332ed863a15) for the deformation and tifxyz conventions and reference implementation. Changes include local CT matching across acquisitions, refitting, a periodic correction, inversion, vertex filtering, strict interpolation support, crop selection, resampling, analysis, packaging and visualization. CT display contrast can differ from stored uint8 intensities.

This is independent, AI-assisted research. No endorsement by the data providers, contributors or prize organizers is implied.
