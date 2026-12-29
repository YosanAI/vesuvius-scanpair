import { prepare, COLORS, REGIONS, inside } from "./model.js";
import { decodeTIFF, encodeTIFF, expand } from "./tiff.js";
import { zip } from "../export.js";

const enc = new TextEncoder(),
  dec = new TextDecoder("utf-8", { fatal: true });
const hex = (b) =>
  Array.from(new Uint8Array(b), (x) => x.toString(16).padStart(2, "0")).join(
    "",
  );
export async function hash(b) {
  if (!globalThis.crypto?.subtle)
    throw Error(
      "Use HTTPS, localhost or the standalone file to check digests.",
    );
  return hex(await crypto.subtle.digest("SHA-256", b));
}
function validate(ok, msg) {
  if (!ok) throw Error(msg);
}
const required = ["meta.json", "x.tif", "y.tif", "z.tif"];
const base64 = (data) => Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
export async function bytes(path, sha) {
  let b;
  if (globalThis.scanpairOffline) {
    const packed = globalThis.scanpairOffline[path];
    validate(packed, "The offline package is incomplete.");
    b = base64(packed);
  } else {
    const controller = new AbortController(),
      timer = setTimeout(() => controller.abort(), 45000);
    try {
      const r = await fetch(path, {
        credentials: "same-origin",
        signal: controller.signal,
      });
      if (!r.ok)
        throw Error("Could not read public file (HTTP " + r.status + ").");
      b = new Uint8Array(await r.arrayBuffer());
    } finally {
      clearTimeout(timer);
    }
  }
  validate(
    (await hash(b)) === sha,
    "Checksum failed. Reload or use the offline file.",
  );
  return b;
}
export const readJSON = async (path, sha) =>
  JSON.parse(dec.decode(await bytes(path, sha)));
export async function packed(asset) {
  const buf = await bytes("transfer/" + asset.file, asset.sha256);
  const data = await expand(buf, "gzip", asset.size);
  validate((await hash(data)) === asset.raw_sha256, "Invalid sample bytes.");
  return data;
}
export async function loadModel(index, key) {
  const record = index.pairs[key];
  validate(record && /^\d{4}[AB]?$/.test(key), "Unknown reconstruction pair.");
  const src = await bytes("transfer/maps/" + key + ".json", record.sha256);
  const model = prepare(JSON.parse(dec.decode(src)), record);
  model.key = key;
  return { model, src };
}
export async function bundledMesh(index, samples, id) {
  const info = samples.surfaces[id],
    meta = index.meshes[id],
    raw = await packed(info);
  const xyz = new Float32Array(raw.buffer);
  validate(xyz.length === info.rows * info.cols * 3, "Grid shape mismatch.");
  return {
    xyz,
    rows: info.rows,
    cols: info.cols,
    scale: info.scale,
    segment: id,
    input_sha256: meta.files,
    frame_evidence: "public file hashes",
    pair: meta.pair,
  };
}
function declarations(meta) {
  const ids = new Set();
  let scaled = false,
    pitch;
  for (const item of [meta, meta.meta ?? {}]) {
    for (const ctx of [item, item.coordinates ?? {}]) {
      validate(
        ctx && typeof ctx === "object" && !Array.isArray(ctx),
        "Unexpected coordinate metadata.",
      );
      for (const name of ["volume_uuid", "volume_id", "source_volume"]) {
        if (ctx[name] != null) {
          validate(
            typeof ctx[name] === "string" && ctx[name].length > 0,
            "The volume ID must be a string.",
          );
          ids.add(ctx[name]);
        }
      }
      if ("pitch_um" in ctx) {
        validate(
          Number.isFinite(ctx.pitch_um) &&
            ctx.pitch_um > 0 &&
            (pitch === undefined || ctx.pitch_um === pitch),
          "Unexpected or conflicting voxel pitch.",
        );
        pitch = ctx.pitch_um;
      }
      if (ctx.scale_factor != null) {
        validate(
          ctx.scale_factor === 1,
          "Expected scale_factor 1. Convert to absolute level-zero XYZ first.",
        );
        scaled = true;
      }
      for (const key of ["level", "pyramid_level"])
        validate(
          !(key in ctx) || ctx[key] === 0,
          "Only level-zero coordinates are supported.",
        );
      for (const key of ["origin", "offset", "crop_origin"])
        validate(
          !(key in ctx) || JSON.stringify(ctx[key]) === "[0,0,0]",
          "Cropped coordinates must be placed in the volume frame first.",
        );
      for (const key of ["axes", "axis_order", "order"]) {
        if (key in ctx)
          validate(
            ["XYZ", "xyz", '["x","y","z"]', '["X","Y","Z"]'].includes(
              Array.isArray(ctx[key]) ? JSON.stringify(ctx[key]) : ctx[key],
            ),
            "Expected XYZ axis order.",
          );
      }
      validate(
        !("orientation" in ctx) ||
          [1, "top-left", "topleft", "XYZ", "xyz"].includes(ctx.orientation),
        "Unexpected coordinate orientation.",
      );
      for (const k of ["transform", "affine", "downsample", "crop_offset"])
        validate(
          !(k in ctx),
          "Resolve extra coordinate transformations first.",
        );
    }
  }
  validate(ids.size <= 1, "Different volume IDs in one file.");
  return { id: [...ids][0], scaled, pitch };
}

export async function inspectLocal(files, index) {
  const found = new Map(),
    roots = new Set();
  for (const file of files) {
    const n = file.name.toLowerCase();
    if (!required.includes(n) && n !== "mask.tif") continue;
    validate(
      !found.has(n) && n === file.name,
      "Use one directory and lowercase filenames.",
    );
    roots.add(
      (file.webkitRelativePath || "").split("/").slice(0, -1).join("/"),
    );
    validate(
      file.size > 0 &&
        file.size <= (n === "meta.json" ? 1_048_576 : 134_217_728),
      "Empty or oversized input. Use the CLI for large files.",
    );
    found.set(n, file);
  }
  validate(
    roots.size === 1 && required.every((n) => found.has(n)),
    "Select meta.json, x.tif, y.tif and z.tif from one folder, plus mask.tif when present.",
  );
  const contents = {},
    input_sha256 = {};
  for (const [name, file] of found) {
    contents[name] = new Uint8Array(await file.arrayBuffer());
    input_sha256[name] = await hash(contents[name]);
  }
  const meta = JSON.parse(dec.decode(contents["meta.json"]));
  validate(
    meta?.format === "tifxyz" && (!("type" in meta) || meta.type === "seg"),
    "Expected a tifxyz mesh.",
  );
  validate(
    Array.isArray(meta.scale) &&
      meta.scale.length === 2 &&
      meta.scale.every((n) => Number.isFinite(n) && n > 0),
    "Expected positive grid scale [row, column].",
  );
  const { id, scaled, pitch } = declarations(meta);
  let pin = null,
    segment = null;
  for (const [sid, entry] of Object.entries(index.meshes)) {
    const hits = required
      .slice(1)
      .filter((name) => input_sha256[name] === entry.files[name]).length;
    if (hits) {
      validate(
        !pin &&
          hits === 3 &&
          entry.files["meta.json"] === input_sha256["meta.json"],
        "Mixed or modified public files. Verify the original planes and metadata together.",
      );
      pin = index.pairs[entry.pair].source;
      segment = sid;
    }
  }
  const source = pin || id || null;
  const key = Object.keys(index.pairs).find(
    (k) => index.pairs[k].source === source,
  );
  validate(!source || key, "No exact A to C map for this source ID.");
  validate(
    !pin || !id || pin === id,
    "Source metadata conflicts with the public file hashes.",
  );
  const [x, y, z] = await Promise.all(
    required.slice(1).map((name) => decodeTIFF(contents[name])),
  );
  const { rows, cols } = x;
  validate(
    [y, z].every((v) => v.rows === rows && v.cols === cols),
    "XYZ grid dimensions differ.",
  );
  const mask = found.has("mask.tif")
    ? await decodeTIFF(contents["mask.tif"], true)
    : null;
  validate(
    !mask || !(mask.rows % rows || mask.cols % cols),
    "Mask dimensions must be whole multiples of the UV grid.",
  );
  const xyz = new Float32Array(rows * cols * 3).fill(-1);
  if ("bbox" in meta)
    validate(
      Array.isArray(meta.bbox) &&
        meta.bbox.length === 2 &&
        meta.bbox.every(
          (v) => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite),
        ),
      "Invalid XYZ bounds.",
    );
  let valid = 0;
  vertices: for (let i = 0; i < rows * cols; i++) {
    const p = [x.data[i], y.data[i], z.data[i]];
    if (p.some((v) => !Number.isFinite(v) || v < 0)) continue;
    if (mask) {
      const h = mask.rows / rows,
        w = mask.cols / cols;
      const first = Math.floor(i / cols) * h * mask.cols + (i % cols) * w;
      for (let r = 0; r < h; r++)
        for (let c = 0; c < w; c++)
          if (!mask.data[first + r * mask.cols + c]) continue vertices;
    }
    if (meta.bbox)
      validate(
        p.every(
          (v, j) => v >= meta.bbox[0][j] - 0.01 && v <= meta.bbox[1][j] + 0.01,
        ),
        "Plane values disagree with the XYZ bounds.",
      );
    xyz.set(p, i * 3);
    valid++;
  }
  validate(valid, "No valid source vertices.");
  return {
    xyz,
    rows,
    cols,
    scale: meta.scale,
    valid,
    source,
    segment,
    input_sha256,
    pair: key,
    pitch_um: pitch,
    requiresCheck: !source || (!pin && !scaled),
    frame_evidence: pin
      ? "public file hashes"
      : id && scaled
        ? "metadata"
        : "user-confirmed",
  };
}

export function confirmFrame(mesh, record, confirmed) {
  validate(
    record && (!mesh.source || mesh.source === record.source),
    "The selected source does not match the mesh.",
  );
  validate(
    mesh.pitch_um === undefined || mesh.pitch_um === record.pitch_um,
    "Different voxel pitch.",
  );
  validate(
    !mesh.requiresCheck || confirmed,
    "Verify source ID, scale, orientation and absolute XYZ before continuing.",
  );
  for (let j = 0; j < mesh.xyz.length; j += 3)
    if (inside(mesh.xyz.subarray(j, j + 3), record.source_shape)) return;
  throw Error("No vertices in this source frame.");
}

export function download(name, data, type = "application/octet-stream") {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function json(obj) {
  return enc.encode(JSON.stringify(obj, null, 2) + "\n");
}
async function outputId(fingerprint, scale, target) {
  // Same URL-namespace UUIDv5 naming rule used in scanpair.mesh.write.
  const ns = Uint8Array.from([
    0x6b, 0xa7, 0xb8, 0x11, 0x9d, 0xad, 0x11, 0xd1, 0x80, 0xb4, 0, 0xc0, 0x4f,
    0xd4, 0x30, 0xc8,
  ]);
  const float = (v) =>
    Number.isInteger(v)
      ? v.toFixed(1)
      : String(v).replace(/e([+-])(\d)$/, "e$10$2");
  const name = enc.encode(
    '["' +
      fingerprint +
      '",[' +
      scale.map(float).join(",") +
      '],"' +
      target +
      '"]',
  );
  const buf = new Uint8Array(ns.length + name.length);
  buf.set(ns);
  buf.set(name, ns.length);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-1", buf)).slice(
    0,
    16,
  );
  digest[6] = (digest[6] & 15) | 80;
  digest[8] = (digest[8] & 63) | 128;
  const id = hex(digest);
  return [
    id.slice(0, 8),
    id.slice(8, 12),
    id.slice(12, 16),
    id.slice(16, 20),
    id.slice(20),
  ].join("-");
}
async function preview(grid) {
  const el = document.createElement("canvas");
  el.width = grid.cols;
  el.height = grid.rows;
  const ctx = el.getContext("2d");
  const im = ctx.createImageData(el.width, el.height);
  const colors = COLORS.map((c) => [
    ...c
      .slice(1)
      .match(/../g)
      .map((v) => parseInt(v, 16)),
    255,
  ]);
  grid.region.forEach((v, i) => im.data.set(colors[v], 4 * i));
  ctx.putImageData(im, 0, 0);
  const blob = await new Promise((resolve) => el.toBlob(resolve, "image/png"));
  return new Uint8Array(await blob.arrayBuffer());
}

export async function buildMesh(mesh, m, grid) {
  validate(
    grid.counts.retained > 0,
    "No vertices under this mask. Change the coverage policy.",
  );
  const { rows, cols, target, mask, weights, region } = grid;
  const data = {},
    lo = [Infinity, Infinity, Infinity],
    hi = [-Infinity, -Infinity, -Infinity];
  const folder = m.scroll + "-" + m.target + ".tifxyz/";
  for (let j = 0; j < 3; j++) {
    const plane = new Float32Array(rows * cols);
    for (let i = 0; i < plane.length; i++) {
      const value = target[3 * i + j];
      plane[i] = value;
      if (mask[i]) {
        lo[j] = Math.min(lo[j], value);
        hi[j] = Math.max(hi[j], value);
      }
    }
    data[folder + "xyz"[j] + ".tif"] = encodeTIFF(plane, rows, cols);
  }
  data[folder + "mask.tif"] = encodeTIFF(mask, rows, cols);
  data[folder + "region.tif"] = encodeTIFF(region, rows, cols);
  data[folder + "wave_weight.tif"] = encodeTIFF(weights, rows, cols);
  data[folder + "preview.png"] = await preview(grid);
  const fingerprint = await hash(target),
    uuid = await outputId(fingerprint, mesh.scale, m.target);
  const coordinates = { volume_uuid: m.target, scale_factor: 1 };
  data[folder + "meta.json"] = json({
    format: "tifxyz",
    type: "seg",
    scale: mesh.scale,
    uuid,
    bbox: [lo, hi],
    coordinates,
    pitch_um: m.pitch_um,
    ...coordinates,
  });
  data[folder + "transfer.json"] = json({
    schema: "scanpair.transfer.v1",
    version: m.version,
    scroll: m.scroll,
    acquisition: m.acquisition,
    source_volume: m.source,
    target_volume: m.target,
    axis_order: "XYZ",
    level: 0,
    pitch_um: m.pitch_um,
    method:
      grid.choice === "ordinary" &&
      m.decision !== "periodic" &&
      grid.requested === "auto"
        ? "guarded"
        : grid.choice,
    applied_method: grid.choice,
    decision: m.decision,
    map_sha256: m.sha256,
    counts: grid.counts,
    support_only: grid.strict,
    region_codes: Object.fromEntries(
      REGIONS.map((label, i) => [String(i), { label, color: COLORS[i] }]),
    ),
    frame_evidence: mesh.frame_evidence,
    segment: mesh.segment,
    input_sha256: mesh.input_sha256,
    output_grid_sha256: fingerprint,
    output_uuid: uuid,
    warning:
      "Geometry only. Interior and transition refer to the new calibration, including when a different map is used. Extrapolated points need inspection. No CT signal, tissue, sheet identity or label eligibility is inferred.",
    new_wave:
      "wave_weight.tif is the applied new correction weight. Zero for other methods.",
  });
  return { name: folder.slice(0, -1) + ".zip", blob: zip(data, "") };
}

/** Read two raw 96³ CT cubes for exactly the current model, grid, mask and vertex. */
export async function readWindow(file, mesh, model) {
  const side = 96,
    volume = side ** 3,
    cap = 2 * volume + 32;
  validate(
    file && file.size > cap && file.size <= cap + 4097,
    "Expected a .spct window created with ScanPair.",
  );
  const b = new Uint8Array(await file.arrayBuffer());
  const end = b.length - 32;
  const digest = await hash(b.subarray(0, end));
  validate(
    digest === hex(b.subarray(end)),
    "Window checksum failed. Create the file again.",
  );
  const first = end - 2 * volume;
  validate(first > 1 && b.indexOf(10) === first - 1, "Invalid window header.");
  const meta = JSON.parse(dec.decode(b.subarray(0, first - 1)));
  validate(
    meta?.schema === "scanpair.window.v1" &&
      meta.side === side &&
      meta.layout === "A,C uint8 ZYX level 0" &&
      meta.pitch_um === model.pitch_um &&
      meta.source_volume === model.source &&
      meta.target_volume === model.target &&
      meta.map_sha256 === model.sha256,
    "Wrong map or reconstruction. Use this exact A and C pair.",
  );
  const pins = Object.entries(mesh.input_sha256);
  validate(
    meta.input_sha256 &&
      Object.keys(meta.input_sha256).length === pins.length &&
      pins.every(([name, sha]) => meta.input_sha256[name] === sha),
    "This CT window belongs to a different grid or mask.",
  );
  const uv = meta.uv;
  validate(
    Array.isArray(uv) &&
      uv.length === 2 &&
      uv.every(
        (x, i) =>
          Number.isInteger(x) && x >= 0 && x < [mesh.cols, mesh.rows][i],
      ),
    "Invalid UV address.",
  );
  const ix = 3 * (uv[0] + uv[1] * mesh.cols),
    source = Array.from(mesh.xyz.subarray(ix, ix + 3));
  validate(
    inside(source, model.source_shape) &&
      Array.isArray(meta.source) &&
      meta.source.length === 3 &&
      source.every((v, i) => v === meta.source[i]),
    "Source vertex mismatch.",
  );
  const origins = meta.origins;
  validate(
    Array.isArray(origins) &&
      origins.length === 2 &&
      origins.every(
        (p, i) =>
          Array.isArray(p) &&
          p.length === 3 &&
          p.every(
            (x, j) =>
              Number.isInteger(x) &&
              x >= 0 &&
              x + side <= (i ? model.target_shape : model.source_shape)[j] &&
              ((i === 1 && j === 2) ||
                x === Math.floor(source[j]) + 1 - side / 2),
          ),
      ),
    "CT crop outside its native frame.",
  );
  const ct = [
    b.subarray(first, first + volume),
    b.subarray(first + volume, end),
  ];
  for (let i = 0; i < 2; i++)
    validate(
      (await hash(ct[i])) === meta.raw_sha256?.[i] && ct[i].some(Boolean),
      "Missing or corrupt CT data.",
    );
  return {
    site: { side, uv, source, origins, id: "window-" + digest.slice(0, 16) },
    ct,
  };
}
