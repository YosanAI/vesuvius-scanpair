// Exact UV samples and intersections of the mesh triangles with two native, fixed XY slices.
import { packed } from "./files.js";
import { METHOD_NAMES, resolveMethod, clamp } from "./model.js";

const $ = (id) => document.getElementById(id);
let request = 0;
function decode(meta, bytes) {
  const { radius, step, side, methods } = meta,
    n = 2 * radius + 1,
    N = 2 * radius * step + 1;
  let at = 0;
  function take(length) {
    const start = at;
    at += length;
    return bytes.subarray(start, at);
  }
  const plane = { A: take(side * side), C: take(side * side) };
  const vertices = {},
    pixels = {};
  for (const m of methods) {
    const block = take(n * n * 3 * 4);
    const view = new DataView(block.buffer, block.byteOffset, block.byteLength);
    vertices[m] = Float32Array.from({ length: n * n * 3 }, (_, i) =>
      view.getFloat32(4 * i, true),
    );
  }
  for (const m of methods) pixels[m] = take(N * N);
  if (at !== bytes.length) throw Error("Unexpected surface image dimensions.");
  return { plane, vertices, pixels, n, N };
}
export function intersections(points, n, z) {
  const lines = [];
  function triangle(a, b, c) {
    const hits = [];
    for (const [i, j] of [
      [a, b],
      [b, c],
      [c, a],
    ]) {
      const za = points[3 * i + 2],
        zb = points[3 * j + 2];
      if (za < z === zb < z) continue;
      const t = (z - za) / (zb - za);
      hits.push(
        [0, 1].map((k) => points[3 * i + k] * (1 - t) + points[3 * j + k] * t),
      );
    }
    if (hits.length === 2) lines.push(hits);
  }
  for (let v = 0; v < n - 1; v++)
    for (let u = 0; u < n - 1; u++) {
      const a = v * n + u,
        b = a + 1,
        c = a + n + 1,
        d = a + n;
      if ([a, b, c, d].some((i) => points[3 * i] < 0)) continue;
      triangle(a, b, c);
      triangle(a, c, d);
    }
  return lines;
}

function pixels(data, side, contrast) {
  const el = document.createElement("canvas");
  el.width = el.height = side;
  const ctx = el.getContext("2d");
  const img = ctx.createImageData(side, side);
  for (let i = 0; i < data.length; i++) {
    const g = data[i]
      ? clamp(Math.round((data[i] - 98) * (contrast / 100) + 124), 0, 255)
      : 0;
    img.data.set([g, g, g, 255], 4 * i);
  }
  ctx.putImageData(img, 0, 0);
  return el;
}

function drawPlane(el, values, meta, points, n, side, show, contrast) {
  const { width: w, height: h } = el;
  const ctx = el.getContext("2d");
  const length = meta.side;
  const [cx, cy, z] = meta.xy[side];
  const scale = w / length;
  const top = (h - w) / 2;
  ctx.drawImage(pixels(values, length, contrast), 0, top, w, w);
  if (show) {
    const project = ([x, y]) => [
      (x - cx + 0.5) * scale + w * 0.5,
      (y - cy + 0.5) * scale + h * 0.5,
    ];
    ctx.beginPath();
    for (const [from, to] of intersections(points, n, z)) {
      ctx.moveTo(...project(from));
      ctx.lineTo(...project(to));
    }
    ctx.strokeStyle = "#121518c9";
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.strokeStyle = side === "A" ? "#ffc675" : "#52ffe0";
    ctx.lineWidth = 2.7;
    ctx.stroke();
  }
  $("plane" + side).textContent = "XY · Z " + z;
}

export async function showSection(s) {
  if (!s.site?.section || s.blind || s.local || !s.ready) return;
  const token = ++request;
  const site = s.site,
    meta = site.section;
  const dialog = $("sheetView");
  $("sheetReady").hidden = true;
  $("sheetStatus").hidden = false;
  $("sheetStatus").textContent = "Verifying native surface samples…";
  $("sheetKicker").textContent = s.model.scroll + " · " + site.segment;
  dialog.showModal();
  try {
    const result = await packed(meta.pixels);
    if (token !== request || !dialog.open || s.site !== site) return;
    const { plane, vertices, pixels: surface, n, N } = decode(meta, result);
    $("sheetCaution").hidden = !site.inspection;
    $("sheetCaution").textContent = site.inspection || "";
    const wide = $("wideStudy");
    wide.hidden = !site.wide_mm2;
    if (site.wide_mm2) {
      wide.textContent =
        "Compare three XY sections across " +
        site.wide_mm2.toFixed(1) +
        " mm² on GitHub ↗";
      wide.href =
        "https://github.com/YosanAI/vesuvius-scanpair/blob/main/research/figures/" +
        site.id +
        "-wide.png";
    } else {
      wide.removeAttribute("href");
      wide.textContent = "";
    }
    const select = $("sheetMethod");
    select.replaceChildren(
      ...meta.methods.slice(1).map((key) => new Option(METHOD_NAMES[key], key)),
    );
    const active = resolveMethod(s.model, s.method);
    select.value = meta.methods.includes(active) ? active : "ordinary";
    let zoom = false;
    $("sheetZoom").setAttribute("aria-pressed", "false");
    $("sheetOverlay").checked = true;
    function draw() {
      const choice = select.value;
      for (const key of ["A", "C"]) {
        const method = key === "A" ? "source" : choice;
        const el = $("sheet" + key);
        const image = pixels(surface[method], N, s.contrast);
        el.width = el.height = N;
        const ctx = el.getContext("2d");
        const margin = zoom ? N / 4 : 0;
        ctx.drawImage(
          image,
          margin,
          margin,
          N - 2 * margin,
          N - 2 * margin,
          0,
          0,
          N,
          N,
        );
        drawPlane(
          $("axial" + key),
          plane[key],
          meta,
          vertices[method],
          n,
          key,
          $("sheetOverlay").checked,
          s.contrast,
        );
      }
      const name = choice === "guarded" ? "policy" : choice;
      const e = site.error_vox[name] * s.model.pitch_um;
      $("fiberReport").textContent =
        meta.area_mm2.toFixed(2) +
        " mm² source patch · " +
        (zoom ? "center detail · " : "") +
        "center CT error " +
        e.toFixed(2) +
        " µm · " +
        ((meta.side * s.model.pitch_um) / 1000).toFixed(2) +
        " mm across XY" +
        (meta.absent?.some(Boolean)
          ? " · Indexed blank CT chunks in A / C: " + meta.absent.join(" / ")
          : "");
    }
    select.onchange = $("sheetOverlay").onchange = draw;
    $("sheetZoom").onclick = () => {
      zoom = !zoom;
      $("sheetZoom").setAttribute("aria-pressed", String(zoom));
      draw();
    };
    draw();
    $("sheetStatus").hidden = true;
    $("sheetReady").hidden = false;
  } catch (error) {
    if (token === request)
      $("sheetStatus").textContent = error.message + " Close and try again.";
  }
}
