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
  assert(/^[A-Za-z0-9._/-]+$/.test(file) && !file.includes("..") && !file.startsWith("/"));
  const src = path + "/" + file;
  assert(lstatSync(src).isFile());
  const v = read(src);
  bytes.set(file, v);
  return v;
}
const sha = (v) => createHash("sha256").update(v).digest("hex");
for (const f of source) {
  add("src", f);
  if (f.endsWith(".js")) execFileSync(process.execPath, ["--check", "src/" + f]);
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
    assert.equal(raw.length, 31 * tile + grid + (key === "original" ? tile * 2 : 0));
    assert.equal(sha(raw.subarray(0, 31 * tile)), f.pixels);
    assert.equal(sha(raw.subarray(31 * tile, 31 * tile + grid)), f.grid);
    if (ex.id === "edge") assert.equal(raw[15 * tile + 32 * 64 + 32], key === "original" ? 132 : 138);
  }
  const ax = JSON.parse(add("public", dir + "axial.json"));
  const plane = add("public", dir + "axial.bin");
  assert.equal(sha(plane), ax.sha256);
  assert.equal(sha(gunzipSync(plane)), ax.samples);
  assert.deepEqual(ax.channels, Object.keys(ex.files));
}
if (existsSync("dist")) {
  assert(lstatSync("dist").isDirectory(), "dist must be a plain output folder");
  rmSync("dist", { recursive: true });
}
mkdirSync("dist");
for (const [f, data] of bytes) {
  if (f.includes("/")) mkdirSync("dist/" + f.slice(0, f.lastIndexOf("/")), { recursive: true });
  write("dist/" + f, data);
}
console.log("Verified", info.examples.length, "cases and wrote", bytes.size, "static files.");
