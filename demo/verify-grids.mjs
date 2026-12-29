// Exhaustive, optional browser-engine cross-check. Inputs are the public geometry cache
// and the exported CLI grids from research/geometry.py.
import { readFileSync as read, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { hash, inspectLocal, confirmFrame } from "./src/transfer/files.js";
import { decodeTIFF } from "./src/transfer/tiff.js";
import { prepare, transfer, filterGrid } from "./src/transfer/model.js";

const [source, output] = process.argv.slice(2);
assert(
  source && output,
  "node demo/verify-grids.mjs CACHE/meshes EXPORTS/auto",
);
const dir = fileURLToPath(
  new URL("../src/scanpair/data/reconstructions/", import.meta.url),
);
const readJSON = (f) => JSON.parse(read(f));
const index = readJSON(dir + "index.json");
let n = 0,
  valid = 0,
  xyzMismatch = 0,
  masks = 0,
  max = 0;
for (const [sid, info] of Object.entries(index.meshes)) {
  const folder = resolve(source, sid + ".tifxyz"),
    dest = resolve(output, sid + ".tifxyz");
  const files = readdirSync(folder).map(
    (n) => new File([read(resolve(folder, n))], n),
  );
  const mesh = await inspectLocal(files, index);
  const rec = index.pairs[info.pair];
  assert.equal(mesh.segment, sid);
  confirmFrame(mesh, rec, false);
  const m = prepare(readJSON(dir + info.pair + ".json"), rec);
  const grid = filterGrid(await transfer(mesh, m), false);
  const receipt = readJSON(resolve(dest, "transfer.json"));
  assert.deepEqual(grid.counts, receipt.counts);
  let diff = 0;
  for (const tag of ["mask", "region", "wave_weight", "x", "y", "z"]) {
    const src = new Uint8Array(read(resolve(dest, tag + ".tif")));
    const plane = await decodeTIFF(src, ["mask", "region"].includes(tag));
    assert.equal(plane.data.length, grid.rows * grid.cols);
    if (tag === "mask") {
      assert.deepEqual(plane.data, grid.mask);
      for (let i = 0; i < plane.data.length; i++)
        if (!!plane.data[i] !== !!grid.mask[i]) masks++;
    } else if (tag === "region") {
      assert.deepEqual(plane.data, grid.region);
    } else if (tag === "wave_weight") {
      for (let i = 0; i < plane.data.length; i++)
        assert.ok(Math.abs(plane.data[i] - grid.weights[i]) < 1e-7);
    } else {
      const j = "xyz".indexOf(tag);
      for (let i = 0; i < plane.data.length; i++) {
        const e = Math.abs(plane.data[i] - grid.target[3 * i + j]);
        if (e) {
          diff++;
          max = Math.max(e, max);
        }
      }
    }
  }
  assert.equal(await hash(grid.target), receipt.output_grid_sha256);
  n++;
  valid += grid.counts.retained;
  xyzMismatch += diff;
  console.log(
    sid,
    info.pair,
    grid.counts.retained,
    diff,
    (await hash(grid.target)) === receipt.output_grid_sha256,
  );
}
console.log({ n, valid, xyzMismatch, masks, max });
assert.equal(n, 33);
assert.equal(masks, 0);
assert.equal(xyzMismatch, 0);
