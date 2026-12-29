import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import {
  prepare,
  predict,
  resolveMethod,
  filterGrid,
  distance,
} from "../src/transfer/model.js";

function read(path, gzip = false) {
  const buf = readFileSync(new URL("../../" + path, import.meta.url));
  return JSON.parse(gzip ? gunzipSync(buf) : buf);
}
const root = "src/scanpair/data/reconstructions/";
const index = read(root + "index.json");
function model(key) {
  return prepare(read(root + key + ".json"), index.pairs[key]);
}

test("all released maps reproduce every locked address and legal comparator", () => {
  let sites = 0,
    checks = 0,
    max = 0;
  for (const key of Object.keys(index.pairs)) {
    const m = model(key);
    const points = read(
      "research/data/calibration/" + key + ".json.gz",
      true,
    ).plan.sites.filter((s) => !["broad", "local"].includes(s.kind));
    const rows = read(
      "research/data/predictions/" + key + ".json.gz",
      true,
    ).rows;
    assert.equal(rows.length, points.length);
    for (const [i, r] of rows.entries()) {
      sites++;
      assert.equal(points[i].id, r.id);
      for (const name of [
        "auto",
        "ordinary",
        "guarded",
        "affine",
        "campbell",
        "official",
        "legacy",
      ]) {
        if (name !== "auto" && name !== "guarded" && !m.methods[name]) continue;
        const s = predict(points[i].xyz, m, name);
        const kind = resolveMethod(m, name);
        const expected = r.predictions[kind === "guarded" ? "policy" : kind];
        if (expected == null) assert.equal(s.q, null);
        else {
          const e = distance(s.q, expected);
          assert.ok(e < 1e-6, r.id + " " + name + " " + e);
          max = Math.max(e, max);
        }
        assert.ok(Math.abs(s.weight - r.weight) < 1e-11);
        assert.equal(s.region !== 5, r.inside);
        checks++;
      }
    }
  }
  assert.equal(sites, 4300);
  console.log({ sites, checks, max });
});
test("full-field inversion, hard frame boundaries and unsupported methods", () => {
  const m = model("1447");
  const p = predict([2399.5, 3167.5, 1759.5], m);
  assert.ok(
    distance(p.q, [2399.5067334435, 3167.5117533294, 1686.9228837564]) < 2e-7,
  );
  assert.equal(p.used, 0);
  assert.equal(predict([0, 1, -1], m).region, 1);
  assert.equal(predict([1200, 1800, 0], m).region, 2);
  assert.throws(() => predict([1500, 1500, 1000], model("0211"), "legacy"));
  assert.throws(() => predict([100, 100, 100], m, "periodic"));
});
test("strict mask is reversible and never fills a missing source point", () => {
  const f = {
    region: Uint8Array.of(0, 1, 2, 3, 4, 5),
    weights: Float32Array.of(0, 0, 0, 1, 0.3, 0),
    target: new Float32Array(18).fill(2),
  };
  const r = filterGrid(f, true);
  assert.equal(r.counts.withheld, 1);
  assert.equal(r.counts.retained, 2);
  assert.deepEqual([...r.mask], [0, 0, 0, 255, 255, 0]);
  assert.equal(r.target[17], -1);
  assert.equal(filterGrid(f, false).counts.retained, 3);
});
