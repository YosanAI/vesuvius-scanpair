import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { locate, paired } from "../src/data.js";

const { examples } = JSON.parse(readFileSync("public/data/cases.json"));
function sample(ex, key) {
  const bin = readFileSync("public/data/" + ex.id + "/" + key + ".bin");
  const data = gunzipSync(bin),
    n = 31 * ex.box[2] * ex.box[3];
  const grid = new Float32Array(data.buffer, data.byteOffset + n, ex.shape[0] * ex.shape[1] * 3);
  return { grid, img: data.subarray(0, n) };
}
test("the physical transfer reaches the checked position", () => {
  const ex = examples.find((x) => x.id === "edge");
  const a = sample(ex, "original"),
    b = sample(ex, "direct");
  const idx = (15 * 64 + 32) * 64 + 32;
  assert.deepEqual([a.img[idx], b.img[idx]], [132, 138]);
  const counts = [0, 0, 0, 0];
  a.img.forEach((v, i) => counts[paired(v, b.img[i])]++);
  assert.deepEqual(counts, [67084, 12400, 0, 47492]);
  const p = locate(b.grid, ex, 1663, 2139, 15, 8.139);
  const expected = [4587.062108534579, 6430.008468941809, 13030.233392014552];
  assert(Math.max(...p.map((v, i) => Math.abs(v - expected[i]))) < 1e-8);
  assert.equal(locate(b.grid, ex, 0, 0, 15, 8.139), null);
});
test("all candidate methods use the same physical sampling step", () => {
  for (const ex of examples)
    for (const name of Object.keys(ex.files)) {
      const { grid } = sample(ex, name);
      const [x, y, w, h] = ex.box;
      const pitch = name === "original" ? 8.64 : 8.139;
      const xyz = [0, 15, 30].map((k) => locate(grid, ex, x + w / 2, y + h / 2, k, pitch));
      const span = xyz[0].map((v, i) => v - xyz[2][i]);
      assert(Math.abs(Math.hypot(...span) * pitch - 30 * 8.64) < 1e-7);
      assert(xyz[1].every((v, i) => Math.abs(v - (xyz[0][i] + xyz[2][i]) / 2) < 1e-8));
    }
});
test("the primary count excludes three reserved layers", () => {
  for (const ex of examples)
    for (const stat of Object.values(ex.methods)) {
      assert.equal(stat.best.length, 31);
      assert.equal(
        stat.forward,
        stat.best.filter((k, i) => i === k && ![11, 15, 19].includes(i)).length,
      );
    }
});
