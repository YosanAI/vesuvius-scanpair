import { id, clamp, format, indexData, channel, axial, label, paired, locate } from "./data.js";
import { draw, layerPixels, slices, compareRect } from "./paint.js";
import { drawProfile } from "./profile.js";
import { downloadPair } from "./export.js";

const $$ = (selector) => document.querySelectorAll(selector);
const camera = () => ({ yaw: -0.48, pitch: 0.38, zoom: 1 });
const s = {
  info: null,
  ex: null,
  a: null,
  b: null,
  axial: null,
  ready: false,
  method: "direct",
  mode: "compare",
  cut: "x",
  k: 15,
  x: 0,
  y: 0,
  ax: 64,
  ay: 64,
  divider: 0.5,
  zoom: 1,
  panX: 0,
  panY: 0,
  color: true,
  valid: false,
  camera: camera(),
};
const scene = id("scene"),
  bar = id("divider"),
  layer = id("layer"),
  stage = id("stage");
let generation = 0,
  retry = null,
  paintPending = false,
  toastTimer;
let canvasGesture = null,
  dragDivider = null;
const pointers = new Map();
const fine = matchMedia("(pointer:fine)");
const say = (message) => {
  id("toast").textContent = message;
  id("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    id("toast").hidden = true;
  }, 2400);
};
function paint() {
  if (!paintPending) {
    paintPending = true;
    requestAnimationFrame(() => {
      paintPending = false;
      draw(s);
    });
  }
}
function selected(selector, key, choice) {
  $$(selector).forEach((el) => el.setAttribute("aria-pressed", String(el.dataset[key] === choice)));
}
function loading(msg, failed = false) {
  s.ready = false;
  id("status").hidden = false;
  id("profile").getContext("2d").clearRect(0, 0, id("profile").width, id("profile").height);
  id("loadMessage").textContent = msg;
  id("retry").hidden = !failed;
  id("status").querySelector(".spinner").hidden = failed;
  id("export").disabled = true;
  id("px").disabled = id("py").disabled = true;
  id("copyLink").disabled = true;
  stage.setAttribute("aria-busy", String(!failed));
  for (const i of [
    "aValue",
    "bValue",
    "quickA",
    "quickB",
    "quickPoint",
    "texture",
    "matches",
    "siteId",
    "segment",
    "support",
    "extent",
  ])
    id(i).textContent = "—";
  for (const i of ["note", "nativeA", "nativeB"]) id(i).textContent = "";
  pointers.clear();
  canvasGesture = null;
  dragDivider = null;
}
function fail(error) {
  const msg = error.name === "AbortError" ? "The connection timed out." : error.message;
  loading("Could not open the measured data. " + msg, true);
}
function cases() {
  const list = id("exampleList"),
    drop = id("caseSelect");
  list.replaceChildren();
  drop.replaceChildren();
  id("count").textContent = String(s.info.examples.length).padStart(2, "0");
  for (const ex of s.info.examples) {
    const button = document.createElement("button");
    button.className = "example";
    button.dataset.example = ex.id;
    button.innerHTML =
      '<img width="54" height="54" alt=""><span><span class="title"></span><span class="id"></span></span><svg><use href="#right"/></svg>';
    const img = button.querySelector("img");
    img.addEventListener("error", () => {
      img.hidden = true;
    });
    const name = "data/" + ex.id + "/preview.png";
    img.src = globalThis.scanpairOffline ? "data:image/png;base64," + globalThis.scanpairOffline[name] : name;
    button.querySelector(".title").textContent = ex.title;
    button.querySelector(".id").textContent = ex.id === "edge" ? "64 × 64" : ex.id;
    button.addEventListener("click", () => openCase(ex.id, s.method));
    list.append(button);
    drop.add(new Option(ex.title, ex.id));
  }
  drop.disabled = false;
}
function assignMethod(ex, m) {
  const el = id("method");
  for (const opt of el.options) opt.disabled = !Object.hasOwn(ex.files, opt.value);
  s.method = Object.hasOwn(label, m) && Object.hasOwn(ex.files, m) ? m : "direct";
  el.value = s.method;
  el.disabled = Object.keys(ex.files).length === 2;
  el.title = el.disabled
    ? "Only the checked direct transfer is available for this crop."
    : label[s.method];
}
function reset() {
  s.camera = camera();
  s.zoom = 1;
  s.divider = 0.5;
  s.panX = s.panY = 0;
  s.ax = s.ay = 64;
}
const number = (params, key, def, lo, hi) => {
  const v = Number(params?.get(key));
  return params?.has(key) && Number.isFinite(v) ? clamp(v, lo, hi) : def;
};
async function openCase(key, m, params = null) {
  const token = ++generation;
  const ex = s.info.examples.find((q) => q.id === key) || s.info.examples[0];
  const changed = ex !== s.ex;
  const [sx, sy, w, h] = ex.box;
  s.ex = ex;
  assignMethod(ex, m);
  id("caseSelect").value = ex.id;
  selected("[data-example]", "example", ex.id);
  if (changed || params) {
    reset();
    const marker = ex.id === "R09.0" ? [55, 27] : [w / 2, h / 2];
    s.x = Math.round(number(params, "x", marker[0] + sx, sx, sx + w - 1)) - sx;
    s.y = Math.round(number(params, "y", marker[1] + sy, sy, sy + h - 1)) - sy;
    s.k = Math.round(number(params, "layer", 15, 0, 30));
  }
  if (params) {
    s.color = params.get("tint") !== "0";
    s.valid = params.get("mask") === "1";
    s.mode = ["trace", "sections"].includes(params.get("view")) ? params.get("view") : "compare";
    s.cut = ["y", "axial"].includes(params.get("cut")) ? params.get("cut") : "x";
    s.divider = number(params, "split", 0.5, 0, 1);
    s.zoom = number(params, "zoom", 1, 1, 12);
    s.panX = number(params, "panX", 0, -6, 6);
    s.panY = number(params, "panY", 0, -6, 6);
    limitPan();
    s.camera = {
      zoom: number(params, "magnify", 1, 0.6, 4),
      yaw: number(params, "yaw", -0.48, -1000, 1000),
      pitch: number(params, "pitch", 0.38, -1.53, 1.53),
    };
    s.ax = Math.round(number(params, "ax", 64, 0, 127));
    s.ay = Math.round(number(params, "ay", 64, 0, 127));
  }
  retry = () => openCase(ex.id, s.method);
  loading("Loading " + ex.title.toLowerCase() + "…");
  try {
    const [a, b, section] = await Promise.all([
      channel(ex, "original"),
      channel(ex, s.method),
      axial(ex),
    ]);
    if (token !== generation) return;
    if (!section.images[s.method]) throw new Error("Missing registered section.");
    Object.assign(s, { a, b, axial: section, ready: true });
    id("status").hidden = true;
    stage.setAttribute("aria-busy", "false");
    id("px").disabled = id("py").disabled = id("export").disabled = id("copyLink").disabled = false;
    Object.assign(id("px"), { min: sx, max: sx + w - 1 });
    Object.assign(id("py"), { min: sy, max: sy + h - 1 });
    id("siteId").textContent = ex.id === "edge" ? "Checkpoint" : ex.id;
    id("segment").textContent = ex.segment;
    id("extent").textContent = `${w} × ${h} px · 31 layers`;
    id("note").textContent = ex.note;
    const stats = ex.methods[s.method];
    id("scoreLabel").textContent = stats ? "Texture r" : "Joint samples";
    id("depthLabel").textContent = stats ? "Exact depth" : "All layers";
    id("texture").textContent = stats ? format(stats.texture, 4) : "47,492";
    id("matches").textContent = stats ? stats.forward + " / 28" : "1,532 px";
    update();
  } catch (error) {
    if (token === generation) fail(error);
  }
}
async function boot() {
  retry = boot;
  loading("Opening PHerc1447…");
  try {
    s.info = await indexData();
    cases();
    const params = new URLSearchParams(location.hash.slice(1));
    await openCase(params.get("case"), params.get("method"), params);
  } catch (error) {
    fail(error);
  }
}
// A compact readout stays visible while the full inspector is below the fold.
function quickReading() {
  let values, caption;
  if (s.mode === "sections" && s.cut === "axial") {
    const [x, y] = s.axial.meta.A.bounds[0];
    const i = s.ay * 128 + s.ax;
    caption = "XY " + (x + s.ax) + " · " + (y + s.ay);
    values = [s.axial.images.original[i], s.axial.images[s.method][i]];
  } else {
    caption = "X " + (s.ex.box[0] + s.x) + " · Y " + (s.ex.box[1] + s.y);
    values = layerPixels(s);
  }
  id("quickPoint").textContent = caption;
  id("quickA").textContent = values[0] || "—";
  id("quickB").textContent = values[1] || "—";
}
function probe() {
  quickReading();
  drawProfile(s);
  const { ex, a, b, k, x, y } = s;
  const [ox, oy, w, h] = ex.box;
  const idx = (k * h + y) * w + x;
  const [va, vb] = layerPixels(s);
  const mask = paired(va, vb);
  id("px").value = x + ox;
  id("py").value = y + oy;
  id("aValue").textContent = va || "—";
  id("bValue").textContent = vb || "—";
  id("support").dataset.class = mask;
  id("support").textContent = ["Neither", "A only", "B only", "Both"][mask];
  id("support").title = a.present[y * w + x] ? "Positive sample support" : "Missing A tile";
  const pos = (grid, step) =>
    locate(grid, ex, x + ox, y + oy, k, step)
      ?.map((u) => format(u))
      .join("  ") || "Outside trace";
  id("nativeA").textContent = "A  " + pos(a.xyz, 8.64);
  id("nativeB").textContent = "B  " + pos(b.xyz, 8.139);
  if (s.valid) {
    let joint = 0;
    const start = idx - y * w - x;
    for (let j = start; j < start + w * h; j++) if (a.values[j] && b.values[j]) joint++;
    id("legendNote").textContent =
      `${joint.toLocaleString("en-US")} / ${(w * h).toLocaleString("en-US")} paired pixels on layer ${k}`;
  }
}
function viewHint() {
  const touch = !fine.matches;
  if (s.mode === "trace")
    return touch ? "Drag to rotate · Pinch to zoom" : "Drag to rotate · Scroll to zoom";
  if (s.mode === "sections")
    return s.cut === "axial"
      ? "Fixed axial plane · Pick a voxel"
      : "Pick a column and depth in either scan";
  return touch
    ? "Drag split · Tap to probe · Pinch to zoom"
    : "Drag split · Click to probe · Scroll to zoom";
}
function modeUI() {
  const trace = s.mode === "trace",
    sec = s.mode === "sections",
    xy = sec && s.cut === "axial";
  const noZoom = sec;
  stage.dataset.mode = s.mode;
  id("viewer").classList.toggle("no-depth", xy);
  selected("[data-view]", "view", s.mode);
  selected("[data-cut]", "cut", s.cut);
  id("viewHint").textContent = viewHint();
  id("zoomValue").hidden = noZoom;
  id("zoomIn").hidden = id("zoomOut").hidden = noZoom;
  id("reset").disabled = sec && !xy;
  id("validity").disabled = trace;
  id("legend").hidden = !s.valid || trace || xy;
  id("validity").setAttribute("aria-checked", String(s.valid));
  id("color").setAttribute("aria-checked", String(s.color));
  if (s.mode !== "compare") id("returnProbe").hidden = true;
  scene.setAttribute(
    "aria-label",
    trace
      ? "Transferred 3D trace. Drag or press arrows to rotate."
      : sec
        ? "Aligned CT sections. Pick a location in either image."
        : "Paired CT. Tap to probe. Drag to pan. Pinch or scroll to zoom. Use arrow keys to move the probe and brackets to change layers.",
  );
}
function syncZoom() {
  const z = s.mode === "trace" ? s.camera.zoom : s.zoom;
  id("zoomValue").value = z.toFixed(1) + "×";
  id("zoomOut").disabled = z <= (s.mode === "trace" ? 0.6 : 1);
  id("zoomIn").disabled = z >= (s.mode === "trace" ? 4 : 12);
  scene.classList.toggle("zoomed", s.mode === "compare" && s.zoom > 1);
  bar.style.left = 100 * s.divider + "%";
  bar.setAttribute("aria-valuenow", Math.round(100 * s.divider));
  bar.setAttribute("aria-valuetext", Math.round(100 * s.divider) + "% scan A");
  paint();
}
function update() {
  if (!s.ready) return;
  modeUI();
  layer.value = String(s.k);
  id("k").textContent = s.k;
  layer.style.setProperty("--progress", (s.k * 100) / 30 + "%");
  const um = 8.64 * (15 - s.k);
  id("depth").value = (um > 0 ? "+" : "") + format(um) + " µm";
  layer.disabled = s.mode === "sections" && s.cut === "axial";
  id("prev").disabled = layer.disabled || s.k === 0;
  id("next").disabled = layer.disabled || s.k === 30;
  probe();
  syncZoom();
}
function limitPan() {
  const max = (s.zoom - 1) * 0.5;
  s.panX = clamp(s.panX, -max, max);
  s.panY = clamp(s.panY, -max, max);
}
function zoomTo(value, x = 0.5, y = 0.5) {
  if (!s.ready || s.mode === "sections") return;
  if (s.mode === "trace") s.camera.zoom = clamp(value, 0.6, 4);
  else {
    const level = clamp(value, 1, 12);
    s.panX = (x - 0.5) * (1 - level / s.zoom) + (s.panX * level) / s.zoom;
    s.panY = (y - 0.5) * (1 - level / s.zoom) + (s.panY * level) / s.zoom;
    s.zoom = level;
    limitPan();
  }
  syncZoom();
}
function zoomBy(factor, x = 0.5, y = 0.5) {
  zoomTo(factor * (s.mode === "trace" ? s.camera.zoom : s.zoom), x, y);
}
function findProbe() {
  const [, , w, h] = s.ex.box;
  s.panX = s.zoom * (0.5 - (s.x + 0.5) / w);
  s.panY = s.zoom * (0.5 - (s.y + 0.5) / h);
  limitPan();
  paint();
}
function changeK(k) {
  if (!s.ready || layer.disabled) return;
  s.k = clamp(Math.round(k), 0, 30);
  update();
}
function changePoint(x, y, follow = false) {
  if (!s.ready) return;
  s.x = clamp(Math.round(x), 0, s.ex.box[2] - 1);
  s.y = clamp(Math.round(y), 0, s.ex.box[3] - 1);
  probe();
  const r = compareRect(s);
  if (
    follow &&
    s.zoom > 1 &&
    ((s.x / s.ex.box[2]) * r.w + r.x < 0.01 ||
      (s.x / s.ex.box[2]) * r.w + r.x > 0.98 ||
      (s.y / s.ex.box[3]) * r.h + r.y < 0.01 ||
      (s.y / s.ex.box[3]) * r.h + r.y > 0.98)
  )
    findProbe();
  paint();
}
function relative(ev) {
  const r = stage.getBoundingClientRect();
  return [(ev.clientX - r.left) / r.width, (ev.clientY - r.top) / r.height];
}
function choose(x, y) {
  if (s.mode === "trace") return;
  if (s.mode === "sections") {
    for (const [l, t, w, h] of slices(s)) {
      if (x >= l && y >= t && x < l + w && y < t + h) {
        const u = (x - l) / w,
          v = (y - t) / h;
        if (s.cut === "axial") {
          s.ax = Math.floor(u * 128);
          s.ay = Math.floor(v * 128);
          quickReading();
          paint();
        } else {
          s.k = Math.floor(v * 31);
          if (s.cut === "x") s.x = Math.floor(u * s.ex.box[2]);
          else s.y = Math.floor(u * s.ex.box[3]);
          update();
        }
        return;
      }
    }
    return;
  }
  const box = compareRect(s);
  changePoint(
    Math.floor(((x - box.x) / box.w) * s.ex.box[2]),
    Math.floor(((y - box.y) / box.h) * s.ex.box[3]),
  );
}
function split(x) {
  s.divider = clamp(x, 0, 1);
  syncZoom();
}
bar.addEventListener("pointerdown", (ev) => {
  if (!s.ready || ev.button !== 0 || dragDivider !== null) return;
  dragDivider = ev.pointerId;
  bar.setPointerCapture(ev.pointerId);
  split(relative(ev)[0]);
});
bar.addEventListener("pointermove", (ev) => {
  if (dragDivider === ev.pointerId) split(relative(ev)[0]);
});
for (const name of ["pointerup", "pointercancel", "lostpointercapture"])
  bar.addEventListener(name, (ev) => {
    if (dragDivider === ev.pointerId) dragDivider = null;
  });
bar.addEventListener("keydown", (ev) => {
  const change = ev.shiftKey ? 0.1 : 0.02;
  const val = {
    ArrowRight: s.divider + change,
    ArrowLeft: s.divider - change,
    ArrowUp: s.divider + change,
    ArrowDown: s.divider - change,
    Home: 0,
    End: 1,
  };
  if (Object.hasOwn(val, ev.key)) {
    ev.preventDefault();
    split(val[ev.key]);
  }
});
bar.addEventListener("dblclick", () => split(0.5));
function pinch() {
  const [[x, y], [u, v]] = [...pointers.values()];
  return { dist: Math.hypot(x - u, y - v), x: (x + u) / 2, y: (y + v) / 2 };
}
scene.addEventListener("pointerdown", (ev) => {
  if (!s.ready || ev.button !== 0 || pointers.size >= 2) return;
  scene.setPointerCapture(ev.pointerId);
  const [x, y] = relative(ev);
  pointers.set(ev.pointerId, [x, y]);
  canvasGesture =
    pointers.size === 1 ? { x, y, oldX: x, oldY: y, moved: false } : { pinch: pinch(), moved: true };
});
scene.addEventListener("pointermove", (ev) => {
  if (!pointers.has(ev.pointerId) || !canvasGesture) return;
  const [x, y] = relative(ev),
    g = canvasGesture;
  pointers.set(ev.pointerId, [x, y]);
  if (pointers.size === 2 && g.pinch) {
    const n = pinch(),
      old = g.pinch;
    if (old.dist > 0.01) zoomBy(n.dist / old.dist, old.x, old.y);
    if (s.mode === "compare") {
      s.panX += n.x - old.x;
      s.panY += n.y - old.y;
      limitPan();
    }
    g.pinch = n;
    paint();
    return;
  }
  if (!g.moved && Math.hypot(x - g.x, y - g.y) * stage.clientWidth < 4) return;
  g.moved = true;
  const dx = x - g.oldX,
    dy = y - g.oldY;
  if (s.mode === "compare") {
    s.panX += dx;
    s.panY += dy;
    limitPan();
  } else if (s.mode === "trace") {
    s.camera.yaw += dx * 4;
    s.camera.pitch = clamp(s.camera.pitch - dy * 4, -1.53, 1.53);
  } else choose(x, y);
  g.oldX = x;
  g.oldY = y;
  scene.classList.add("dragging");
  paint();
});
function endPointer(ev) {
  if (!pointers.has(ev.pointerId)) return;
  const stationary = canvasGesture && !canvasGesture.moved;
  pointers.delete(ev.pointerId);
  if (!pointers.size) {
    if (stationary && ev.type === "pointerup") choose(...relative(ev));
    canvasGesture = null;
    scene.classList.remove("dragging");
  } else {
    const [x, y] = pointers.values().next().value;
    canvasGesture = { x, y, oldX: x, oldY: y, moved: true };
  }
}
for (const event of ["pointerup", "pointercancel", "lostpointercapture"])
  scene.addEventListener(event, endPointer);
stage.addEventListener(
  "wheel",
  (ev) => {
    if (!s.ready || s.mode === "sections") return;
    ev.preventDefault();
    zoomBy(Math.exp(-clamp(ev.deltaY * (ev.deltaMode ? 20 : 1), -200, 200) * 0.0025), ...relative(ev));
  },
  { passive: false },
);
scene.addEventListener("dblclick", (ev) => {
  if (s.mode === "compare") zoomBy(1.7, ...relative(ev));
});
function expand(force) {
  const state = force ?? !document.body.classList.contains("expanded");
  document.body.classList.toggle("expanded", state);
  id("expand").setAttribute("aria-pressed", String(state));
  id("expand").setAttribute("aria-label", state ? "Restore viewer" : "Expand viewer");
  for (const item of $$(".mast,.examples,.method,.inspector,footer")) item.inert = state;
  if (state) scene.focus({ preventScroll: true });
  paint();
}
function rotateArrow(dx, dy) {
  s.camera.yaw += dx * 0.1;
  s.camera.pitch = clamp(s.camera.pitch - dy * 0.1, -1.53, 1.53);
  paint();
}
scene.addEventListener("keydown", (ev) => {
  if (!s.ready) return;
  const axis = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  const vector = axis[ev.key];
  if (!vector) return;
  ev.preventDefault();
  const [dx, dy] = vector.map((v) => v * (ev.shiftKey ? 5 : 1));
  if (s.mode === "trace") return rotateArrow(dx, dy);
  if (s.mode === "sections" && s.cut === "axial") {
    s.ax = clamp(s.ax + dx, 0, 127);
    s.ay = clamp(s.ay + dy, 0, 127);
    quickReading();
    paint();
    return;
  }
  if (s.mode === "sections") {
    changeK(s.k + dy);
    changePoint(s.x + (s.cut === "x" ? dx : 0), s.y + (s.cut === "y" ? dx : 0));
  } else changePoint(s.x + dx, s.y + dy, true);
});
function toggle(key) {
  s[key] = !s[key];
  update();
}
document.addEventListener("keydown", (ev) => {
  if (document.querySelector("dialog[open]") || ev.ctrlKey || ev.altKey || ev.metaKey) return;
  if (ev.key === "Escape" && document.body.classList.contains("expanded")) return expand(false);
  if (!s.ready || ev.target.matches("input[type=number],select,textarea")) return;
  const key = ev.key.toLowerCase();
  if (key === "[" || key === "]") changeK(s.k + (key === "]" ? 1 : -1));
  else if (key === "+" || key === "=") zoomBy(1.3);
  else if (key === "-") zoomBy(1 / 1.3);
  else if (key === "0") {
    reset();
    update();
  } else if (key === "v" && s.mode !== "trace") toggle("valid");
  else if (key === "t") toggle("color");
  else if (key === "f") expand();
  else return;
  ev.preventDefault();
});

function share() {
  const url = new URL(location.href),
    q = new URLSearchParams();
  const [x, y] = s.ex.box;
  const opts = { case: s.ex.id, method: s.method, layer: s.k, x: x + s.x, y: y + s.y };
  if (!s.color) opts.tint = 0;
  if (s.valid) opts.mask = 1;
  if (s.mode !== "compare") opts.view = s.mode;
  if (s.mode === "trace")
    Object.assign(opts, {
      yaw: format(s.camera.yaw, 5),
      pitch: format(s.camera.pitch, 5),
      magnify: format(s.camera.zoom, 5),
    });
  if (s.mode === "sections") Object.assign(opts, { cut: s.cut, ax: s.ax, ay: s.ay });
  if (s.mode === "compare") {
    opts.split = format(s.divider, 4);
    if (s.zoom !== 1)
      Object.assign(opts, { zoom: format(s.zoom, 5), panX: format(s.panX, 5), panY: format(s.panY, 5) });
  }
  for (const [k, v] of Object.entries(opts)) q.set(k, v);
  url.hash = q.toString();
  return url.href;
}
id("copyLink").addEventListener("click", async () => {
  const url = share();
  history.replaceState(null, "", url);
  try {
    await navigator.clipboard.writeText(url);
    say("View link copied");
  } catch {
    say("The view link is in your address bar.");
  }
});
window.addEventListener("hashchange", () => {
  if (!s.info) return;
  const q = new URLSearchParams(location.hash.slice(1));
  openCase(q.get("case"), q.get("method"), q);
});
for (const [key, axis] of [
  ["px", 0],
  ["py", 1],
]) {
  const el = id(key);
  el.addEventListener("change", () => {
    const val = el.valueAsNumber;
    if (!Number.isFinite(val)) return probe();
    const v = val - s.ex.box[axis];
    changePoint(axis ? s.x : v, axis ? v : s.y, true);
  });
  el.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") el.blur();
    if (ev.key === "Escape") {
      probe();
      el.blur();
    }
  });
}
layer.addEventListener("input", () => changeK(+layer.value));
id("prev").onclick = () => changeK(s.k - 1);
id("next").onclick = () => changeK(s.k + 1);
id("zoomOut").onclick = () => zoomBy(1 / 1.3);
id("zoomIn").onclick = () => zoomBy(1.3);
id("reset").onclick = () => {
  reset();
  update();
};
id("expand").onclick = () => expand();
id("returnProbe").onclick = findProbe;
id("color").onclick = () => toggle("color");
id("validity").onclick = () => toggle("valid");
id("retry").onclick = () => retry?.();
id("method").onchange = (ev) => openCase(s.ex.id, ev.target.value);
id("caseSelect").onchange = (ev) => openCase(ev.target.value, s.method);
// A touch sequence after a pinch can end without a compatibility click.
// Choose the requested view once, including for mouse and keyboard activation.
for (const button of $$("[data-view],[data-cut]")) {
  const field = button.dataset.view ? "mode" : "cut";
  const choice = button.dataset.view || button.dataset.cut;
  const activate = () => {
    if (!s.ready || s[field] === choice) return;
    s[field] = choice;
    update();
  };
  let start;
  button.addEventListener("click", activate);
  button.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch" && e.isPrimary) start = e;
  });
  button.addEventListener("pointercancel", () => {
    start = null;
  });
  button.addEventListener("pointerup", (e) => {
    if (e.pointerId !== start?.pointerId || e.pointerType !== "touch") return;
    if (
      Math.hypot(start.clientX - e.clientX, start.clientY - e.clientY) < 9 &&
      button.contains(document.elementFromPoint(e.clientX, e.clientY))
    )
      activate();
    start = null;
  });
}
for (const button of $$("[data-dialog]"))
  button.onclick = () => {
    const dialog = id(button.dataset.dialog);
    if (dialog.id === "exportBox") {
      id("exportId").textContent =
        `PHerc1447 · ${s.ex.id} · ${label[s.method]} · ${s.ex.box[2]} × ${s.ex.box[3]} px`;
      id("exportLayer").textContent = s.k;
    }
    dialog.showModal();
    dialog.scrollTop = 0;
  };
for (const button of $$("[data-close]")) button.onclick = () => button.closest("dialog").close();
for (const dlg of $$("dialog"))
  dlg.addEventListener("click", (ev) => {
    const b = dlg.getBoundingClientRect();
    if (
      ev.target === dlg &&
      (ev.clientX < b.left || ev.clientX > b.right || ev.clientY < b.top || ev.clientY > b.bottom)
    )
      dlg.close();
  });
id("downloadBtn").onclick = () => {
  try {
    downloadPair(s, document.querySelector('input[name="scope"]:checked').value === "all");
    id("exportBox").close();
    say("Paired crop prepared");
  } catch {
    say("Could not export this pair. Please retry.");
  }
};
const profile = id("profile");
function inspectProfile(ev) {
  if (!s.ready) return;
  if (s.mode === "sections" && s.cut === "axial") {
    s.cut = "x";
    update();
  }
  const r = profile.getBoundingClientRect();
  changeK((30 * (ev.clientX - r.left - 7)) / (r.width - 14));
}
profile.onpointerdown = (ev) => {
  profile.setPointerCapture(ev.pointerId);
  inspectProfile(ev);
};
profile.onpointermove = (ev) => {
  if (profile.hasPointerCapture(ev.pointerId)) inspectProfile(ev);
};
profile.onkeydown = (ev) => {
  const delta = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, Home: -30, End: 30 }[ev.key];
  if (!delta) return;
  ev.preventDefault();
  if (s.mode === "sections" && s.cut === "axial") {
    s.cut = "x";
    update();
  }
  changeK(s.k + delta);
};
new ResizeObserver(() => {
  if (s.ready) drawProfile(s);
}).observe(profile);
new ResizeObserver(paint).observe(stage);
boot();
