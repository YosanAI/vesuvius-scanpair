# Round-trip examples

These folders are individual real public `tifxyz` surfaces. Use the **A** folder as input. Each **C** folder is a reference output at scale 1. All IDs and source file digests are in the [manifest](../research/data/pairs.json).

| Name prefix | Segment | Applied default | Retained / valid | Retained outside new calibration support |
| --- | --- | --- | ---: | ---: |
| PHerc1447 | 20250502185519 | Prior nonlinear | 14,377 / 15,521 | 14,377 |
| PHerc1447-interior | 20250502205333 | Prior nonlinear | 14,055 / 14,055 | 2,170 |
| PHerc1447-edge | 20250502182142 | Prior nonlinear | 12,081 / 12,081 | 12,081 |
| PHerc0211 | 20261028201525 | Ordinary | 22,420 / 22,420 | 0 |
| PHerc0343 | 20261007213123 | Guarded | 26,890 / 26,890 | 0 |
| PHerc0306B | 20261028110559 | Guarded | 73,417 / 73,417 | 30,390 |

From the [installed project](../README.md#install-and-export-offline), create a fresh destination.

```sh
scanpair transfer mesh example/PHerc0343-A.tifxyz output/0343-C.tifxyz --auto
```

Compare `output_grid_sha256` inside `transfer.json` to the [reference](PHerc0343-C.tifxyz/transfer.json). It covers the decoded float32 XYZ grid with −1 at invalid vertices. Check `mask.tif`, `region.tif` and `wave_weight.tif` separately. The exported C geometry keeps the UV layout. An extrapolated vertex can be geometrically valid and still lie on the wrong sheet. The [guide](../MAPS.md) explains the mask, target metadata, new calibration footprint and exact alternatives. For PHerc0306B also try `--method official`. For a demonstrated import and edit using the PHerc0343 grid, see [VC3D](../research/vc3d/README.md).

For a local inspection without a server, load the PHerc0343 A folder, click **Open CT** and choose [PHerc0343-u134-v58.spct](PHerc0343-u134-v58.spct). This pair of 96³ native windows has no study reference. Check the [window instructions](../MAPS.md#inspect-a-vertex-in-ct) for its placement and the regeneration command.

Do not use the same volume ID for A and C. Keep the originals. Preserve [the original contributors’ credits and CC BY-NC 4.0 terms](../NOTICE.md).
