# Can VC3D edit the exports?

**Yes, in three small inspection windows on the tested Linux build.** Three grids imported at their native target coordinates. We made a small push edit on two disposable surfaces and reopened both after restarting VC3D. The third surface is a difficult, extrapolated control for visual inspection. No human usability study was conducted.

[PHerc1447 interior before](1447-interior.png) · [Difficult boundary](1447-difficult.png) · [After restart](1447-reopened.png) · [PHerc0343 before](0343-before.png) · [After restart](0343-reopened.png) · [Import dialog](import.png)

![Actual VC3D workspace after reopening the PHerc0343 edited copy, showing orthogonal views and the surface](0343-reopened.png)

| Original trace | C grid in the examples | UV (column, row) | C point before editing in XYZ | Result |
| --- | --- | --- | --- | --- |
| `20250502205333` | [1447 interior](../../example/PHerc1447-interior-C.tifxyz/) | 91, 72 | 3931.631, 3257.442, 13735.919 | Prior full map. 101 changed vertices, maximum 0.400328 voxel |
| `20250502182142` | [1447 boundary](../../example/PHerc1447-edge-C.tifxyz/) | 41, 44 | 4756.494, 2783.992, 21181.285 | Prior full map. Imported and inspected, left unedited |
| `20261007213123` | [0343](../../example/PHerc0343-C.tifxyz/) | 132, 63 | 5592.964, 4788.218, 10395.647 | New guarded wave active. 101 changed vertices, maximum 0.400454 voxel |

**Inspect the source grid as well.** The [wider PHerc1447 view](../figures/1447-1047-wide.png) shows the original contour crossing several visible layers in cut 2. Editing this grid demonstrates that VC3D can use the exported geometry. Check the source before continuing a trace.

## Repeat on a disposable project

1. Use the [VC3D stable release](https://github.com/ScrollPrize/villa/releases/tag/stable). The tested [Linux x86-64 AppImage](https://github.com/ScrollPrize/villa/releases/download/stable/VC3D-f7756c7-2026-11-03-linux-x86_64.AppImage) identifies source `f7756c758c450880389ca0e48acc0d3a95b43099`. SHA-256 was `17d9f2649c5f42b76c39e4e09ec87412002f505577e48400693c477b581e9c05`. Stable releases can move. The binary is not included.
2. From the repository root, build sparse inspection volumes from the supplied native bytes. This needs no cloud data service. Use new directories.

```sh
python research/vc3d_roi.py 1447 --out output/check1447/volumes
python research/vc3d_roi.py 0343 --out output/check0343/volumes
mkdir -p output/check1447/import output/check0343/import
cp -R example/PHerc1447-interior-C.tifxyz output/check1447/import/20250502205333.tifxyz
cp -R example/PHerc1447-edge-C.tifxyz output/check1447/import/20250502182142.tifxyz
cp -R example/PHerc0343-C.tifxyz output/check0343/import/20261007213123.tifxyz
```

3. Create a **separate local project and store per volume**. Add `20261223155235.zarr` under `check1447/volumes` or `20261223155043.zarr` under `check0343/volumes`. Each has the full C dimensions, a voxel pitch of 8.640 µm and level-zero ZYX storage. The only populated regions are two 128³ cubes for PHerc1447 and one for PHerc0343. The rest is blank, including most of the imported surface. The generated `*-tiles.json` records bounds and checksums. Using the full official target instead is appropriate for real work.
4. Open **File → Stores → Import from Folder**, point at the corresponding `import` folder and use the current C volume and coordinate scale **1**. Do not apply another volume transform. Select the segment, find the XYZ point in the table and Ctrl-click on the surface to synchronize focus. Inspect XY, XZ and YZ and nearby slices with and without the surface overlay. Verify the volume ID in the project. At the PHerc1447 boundary the trace cuts through a disturbed region. Local correspondence does not show that it remains on a single layer.
5. On a copy, enable editing, move the cursor onto the surface and make a small push or pull. Save the segment, wait for the save to finish, close VC3D, restart, reopen the project, and reselect the surface. Check the coordinates, mask and retained edit. The magnitude depends on timing and settings.

## What was actually checked

The official application ran under Xvfb with software rendering. We used desktop events for import and the application's own agent bridge to focus, enable editing, move the cursor, start and stop a push (about 40 ms) and save. A push without a valid hover initially had no effect. Revisions were read back from the closed object stores. The screenshot files are actual application captures. This verifies geometry import, persistence and frame binding on that build. It does not test every VC3D version or an end-to-end annotation workflow.

* All three initial stored XYZ grids matched the Python float32 arrays byte for byte, including invalid entries. PHerc1447 interior also matched the browser [video export](../../media/export.json).
* [PHerc1447 initial](initial1447.json), [saved](post-save1447.json), [reopened](reopened1447.json), [changed values](changes1447.json) and [successful save job](save-job.json).
* [PHerc0343 initial](initial0343.json), [saved](post-save0343.json), [reopened](reopened0343.json), [changed values](changes0343.json) and [successful save job](save-job0343.json).
* The validity masks survived the edits. Both stored post-save geometries matched what reopened. A separate correction-point warning about a missing or superseded object-store attachment appeared during project switching. No correction points were needed for this check. Persistence of those annotations is unverified.

```sh
python research/vc3d_check.py
```

This offline check reconstructs the initial exports and applies the saved deltas to compare digests. It does not launch VC3D. The optional `--extract 0343 --store PATH.vcobj --out NEW.json` reads deltas from a **closed**, disposable store using this build's schema, original segment names and single-edit history.

[Return to the study](../README.md) · [Data and credits](../../NOTICE.md)
