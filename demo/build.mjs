import {
  readFileSync as read,
  writeFileSync as write,
  mkdirSync,
  rmSync,
  existsSync,
  lstatSync,
} from "node:fs";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { gunzipSync } from "node:zlib";
import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";

process.chdir(fileURLToPath(new URL(".", import.meta.url)));
const source = [
  "index.html",
  "style.css",
  "app.js",
  "data.js",
  "export.js",
  "paint.js",
  "trace.js",
  "profile.js",
];
const assets = ["_headers", "mark.svg", "data/cases.json"];
const bytes = new Map();
function add(path, file) {
  assert(
    /^[A-Za-z0-9._/-]+$/.test(file) &&
      !file.includes("..") &&
      !file.startsWith("/"),
  );
  const src = path + "/" + file;
  assert(lstatSync(src).isFile());
  const v = read(src);
  bytes.set(file, v);
  return v;
}
const sha = (v) => createHash("sha256").update(v).digest("hex");
for (const f of source) {
  add("src", f);
  if (f.endsWith(".js"))
    execFileSync(process.execPath, ["--check", "src/" + f]);
}
for (const name of assets) add("public", name);
const info = JSON.parse(bytes.get("data/cases.json"));
assert.equal(info.schema, 1);
assert.deepEqual(
  info.examples.map((e) => e.id),
  ["R09.0", "R08.1", "R04.2", "R11.0", "R02.0", "edge"],
);
for (const ex of info.examples) {
  const dir = "data/" + ex.id + "/";
  const tile = ex.box[2] * ex.box[3],
    grid = ex.shape[0] * ex.shape[1] * 12;
  add("public", dir + "preview.png");
  for (const [key, f] of Object.entries(ex.files)) {
    assert.equal(f.file, key + ".bin");
    const payload = add("public", dir + f.file);
    assert.equal(sha(payload), f.sha256);
    const raw = gunzipSync(payload);
    assert.equal(
      raw.length,
      31 * tile + grid + (key === "original" ? tile * 2 : 0),
    );
    assert.equal(sha(raw.subarray(0, 31 * tile)), f.pixels);
    assert.equal(sha(raw.subarray(31 * tile, 31 * tile + grid)), f.grid);
    if (ex.id === "edge")
      assert.equal(
        raw[15 * tile + 32 * 64 + 32],
        key === "original" ? 132 : 138,
      );
  }
  const ax = JSON.parse(add("public", dir + "axial.json"));
  const plane = add("public", dir + "axial.bin");
  assert.equal(sha(plane), ax.sha256);
  assert.equal(sha(gunzipSync(plane)), ax.samples);
  assert.deepEqual(ax.channels, Object.keys(ex.files));
}
// Only checked, public inputs enter the static deployment. No home or project directory traversal.
const transferSources = [
  "router.js",
  "transfer/app.js",
  "transfer/model.js",
  "transfer/planes.js",
  "transfer/meshplot.js",
  "transfer/section.js",
  "transfer/tiff.js",
  "transfer/files.js",
  "transfer/studio.css",
];
for (const name of transferSources) {
  add("src", name);
  if (name.endsWith(".js"))
    execFileSync(process.execPath, ["--check", "src/" + name]);
}
for (const name of ["fonts/mono.woff2", "fonts/inter.woff2"])
  add("public", name);
for (const name of ["Inter-OFL", "Plex-OFL", "CC-BY-NC-4.0", "Villa-MIT"])
  bytes.set("licenses/" + name + ".txt", read("../LICENSES/" + name + ".txt"));
bytes.set("licenses/NOTICE.md", read("../NOTICE.md"));
bytes.set("licenses/LICENSE", read("../LICENSE"));
const maps = "../src/scanpair/data/reconstructions/";
const idx = read(maps + "index.json");
const pins = JSON.parse(idx);
assert.equal(Object.keys(pins.pairs).length, 18);
assert.equal(Object.keys(pins.meshes).length, 33);
assert(
  read("../src/scanpair/reconstruction.py", "utf8").includes(sha(idx)),
  "Unexpected map manifest",
);
bytes.set("transfer/maps/index.json", idx);
for (const [key, record] of Object.entries(pins.pairs)) {
  assert(/^\d{4}[AB]?$/.test(key));
  const v = read(maps + key + ".json");
  assert.equal(sha(v), record.sha256);
  const m = JSON.parse(v);
  for (const label of [
    "source",
    "target",
    "acquisition",
    "pitch_um",
    "decision",
    "selected",
  ])
    assert.equal(m[label], record[label]);
  assert.equal(m.direction, "A-to-C");
  assert.equal(m.level, 0);
  bytes.set("transfer/maps/" + key + ".json", v);
}
const examples = add("public", "transfer/samples.json");
const ct = JSON.parse(examples);
function checked(asset, n) {
  const input = add("public", "transfer/" + asset.file);
  assert.equal(input.length, asset.bytes);
  assert.equal(sha(input), asset.sha256);
  const raw = gunzipSync(input);
  assert.equal(raw.length, n);
  assert.equal(raw.length, asset.size);
  assert.equal(sha(raw), asset.raw_sha256);
  return raw;
}
assert.equal(ct.sites.length, 11);
for (const s of ct.sites) {
  assert(pins.pairs[s.key]);
  assert([96, 128].includes(s.side));
  checked(s.pixels, s.side ** 3 * 2);
  if (s.section) {
    const { side, radius, step, methods, pixels } = s.section;
    assert(
      s.segment && methods[0] === "source" && methods.includes("ordinary"),
    );
    checked(
      pixels,
      2 * side ** 2 +
        methods.length *
          ((2 * radius + 1) ** 2 * 12 + (2 * radius * step + 1) ** 2),
    );
  }
  if (s.segment) {
    assert.equal(pins.meshes[s.segment].pair, s.key);
    const data = ct.surfaces[s.segment],
      r = checked(data, data.rows * data.cols * 12);
    const start = 12 * (s.uv[1] * data.cols + s.uv[0]);
    for (let j = 0; j < 3; j++)
      assert.equal(r.readFloatLE(start + j * 4), s.source[j]);
  }
}
// The film is served on its own page. Never preload it in the transfer tool.
const film = read("../media/ScanPair.mp4");
assert.equal(
  sha(film),
  "ba2c40052faf822db22aa36fd181a5978f865fa56fda8b4ad70626032dfaba29",
);
bytes.set("watch/ScanPair.mp4", film);
for (const key of ["ScanPair.vtt", "ScanPair.srt", "poster.jpg"])
  bytes.set("watch/" + key, read("../media/" + key));
bytes.set("watch/index.html", read("src/watch.html"));
const original = bytes
  .get("index.html")
  .toString()
  .split("<body>")[1]
  .split("</body>")[0];
const studio = read("src/transfer/studio.html", "utf8");
const html =
  '<!doctype html>\n<html lang="en"><head>\n' +
  '<meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"/>\n' +
  '<meta name="theme-color" content="#101417"/><meta name="color-scheme" content="dark"/>\n' +
  '<meta name="description" content="Transfer papyrus surfaces between reconstructions of the same CT scan. Inspect matched samples, try a blind check and export a local tifxyz. Compare separate PHerc1447 scans."/>\n' +
  '<meta name="scanpair-maps" content="' +
  sha(idx) +
  '"/><meta name="scanpair-samples" content="' +
  sha(examples) +
  '"/>\n' +
  '<title>ScanPair · CT surface transfer</title><link rel="icon" href="mark.svg" type="image/svg+xml"/>\n' +
  "</head><body><noscript>ScanPair requires JavaScript for local CT inspection and mesh export.</noscript>\n" +
  '<template id="same">' +
  studio +
  '</template>\n<template id="separate">' +
  original +
  "</template>\n" +
  '<script type="module" src="router.js"></script>\n</body></html>\n';
bytes.set("index.html", Buffer.from(html));
console.log(
  "Checked",
  ct.sites.length,
  "native CT samples and",
  Object.keys(pins.pairs).length,
  "exact A-to-C maps.",
);

if (existsSync("dist")) {
  assert(lstatSync("dist").isDirectory(), "dist must be a plain output folder");
  rmSync("dist", { recursive: true });
}
mkdirSync("dist");
for (const [f, data] of bytes) {
  if (f.includes("/"))
    mkdirSync("dist/" + f.slice(0, f.lastIndexOf("/")), { recursive: true });
  write("dist/" + f, data);
}
console.log(
  "Verified",
  info.examples.length,
  "cases and wrote",
  bytes.size,
  "static files.",
);
