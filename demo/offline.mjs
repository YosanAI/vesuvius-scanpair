// Create a portable HTML with a local module map, both workflows, all maps, and no server.
import { readFileSync, writeFileSync, readdirSync } from "node:fs";
import { posix, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
const dest = process.argv[2];
assert(dest, "node offline.mjs DESTINATION.html");
const root = fileURLToPath(new URL("./dist/", import.meta.url));
const file = (name) => readFileSync(resolve(root, name));
const encoded = (name) => file(name).toString("base64");
const text = (name) => file(name).toString("utf8");
function css(name) {
  return text(name).replace(
    /url\("\.\.\/fonts\/([a-z]+\.woff2)"\)/g,
    (_, base) =>
      'url("data:font/woff2;base64,' + encoded("fonts/" + base) + '")',
  );
}
const assets = {},
  imports = {};
for (const entry of readdirSync(root, {
  recursive: true,
  withFileTypes: true,
}).sort((a, b) => {
  const x = posix.join(a.parentPath, a.name);
  const y = posix.join(b.parentPath, b.name);
  return x < y ? -1 : x > y ? 1 : 0;
})) {
  if (!entry.isFile()) continue;
  const path = posix.relative(root, entry.parentPath + "/" + entry.name);
  if (path.endsWith(".js") && path !== "router.js") {
    const module = text(path).replace(
      /from (["'])(\.\.?\/[\w./-]+\.js)\1/g,
      (_, q, spec) => 'from "sp:' + posix.join(posix.dirname(path), spec) + '"',
    );
    imports["sp:" + path] =
      "data:text/javascript;base64," + Buffer.from(module).toString("base64");
  } else if (
    path.startsWith("data/") ||
    (path.startsWith("transfer/") && /\.(json|bin)$/.test(path))
  ) {
    assets[path] = encoded(path);
  }
}
const styles = { separate: css("style.css"), same: css("transfer/studio.css") };
const mark = "data:image/svg+xml;base64," + encoded("mark.svg");
const inject = [
  '<script type="importmap">' + JSON.stringify({ imports }) + "</script>",
  "<script>globalThis.scanpairOffline=" +
    JSON.stringify(assets) +
    ";globalThis.scanpairStyles=" +
    JSON.stringify(styles).replaceAll("<", "\\u003c") +
    ";</script>",
  '<script type="module">' + text("router.js") + "</script>",
].join("\n");
// A standalone copy carries all redistribution notices even away from the web.
const licenses = [
  "NOTICE.md",
  "LICENSE",
  "Villa-MIT.txt",
  "CC-BY-NC-4.0.txt",
  "Inter-OFL.txt",
  "Plex-OFL.txt",
]
  .map((name) => "==== " + name + " ====\n\n" + text("licenses/" + name))
  .join("\n\n");
const credits =
  '<p><a download="ScanPair-Notices.txt" href="data:text/plain;charset=utf-8;base64,' +
  Buffer.from(licenses).toString("base64") +
  '">Save credits and licenses (offline)</a></p>';
const html = text("index.html")
  .replace(
    /(<dialog id="(?:credits"|guide" aria-labelledby="guideTitle")[^>]*>[\s\S]*?)(<\/dialog>)/g,
    (_, content, close) => content + credits + close,
  )
  .replaceAll(
    'href="watch/"',
    'href="https://vesuvius-scanpair.netlify.app/watch/"',
  )
  .replaceAll('"mark.svg"', '"' + mark + '"')
  .replace('<script type="module" src="router.js"></script>', () => inject);
assert(
  html.split(credits).length === 3 &&
    html.includes("globalThis.scanpairOffline={") &&
    !html.includes('src="router.js"'),
);
writeFileSync(resolve(dest), html);
console.log(
  "Embedded",
  Object.keys(assets).length,
  "checked assets,",
  Object.keys(imports).length,
  "modules,",
  Buffer.byteLength(html),
  "bytes.",
);
