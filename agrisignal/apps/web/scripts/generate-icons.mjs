/**
 * PWA icon generator (audit M3): rasterises the AgriSignal mark to PNG.
 *
 * Pure Node (zlib only) so it runs on Windows without native image tooling:
 *   node scripts/generate-icons.mjs
 *
 * Outputs into public/icons/:
 *   icon-192.png / icon-512.png          (purpose: any, rounded square)
 *   maskable-icon-192.png / -512.png     (purpose: maskable, full bleed + safe zone)
 *   apple-touch-icon.png                 (180x180, full bleed, opaque)
 *
 * All geometry is computed in PIXEL space (size x size) to avoid unit mix-ups.
 * The committed PNGs are regenerated only when the mark changes.
 */
import { deflateSync } from "node:zlib";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const outDir = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "public", "icons");

// --- palette (matches icon.svg) ---
const BG = [46, 107, 70]; // #2e6b46 field green
const LEAF = [233, 240, 228]; // #e9f0e4
const VEIN = [46, 107, 70]; // #2e6b46
const ARC = [169, 200, 162]; // #a9c8a2

// --- minimal PNG encoder (RGBA, filter 0) ---
const CRC_TABLE = (() => {
  const table = new Int32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c;
  }
  return table;
})();

function crc32(buf) {
  let c = -1;
  for (const byte of buf) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8);
  return (c ^ -1) >>> 0;
}

function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([len, body, crc]);
}

function encodePng(width, height, rgba) {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // colour type RGBA
  const stride = width * 4;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y++) {
    raw[y * (stride + 1)] = 0; // filter: none
    rgba.copy(raw, y * (stride + 1) + 1, y * stride, (y + 1) * stride);
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", ihdr),
    chunk("IDAT", deflateSync(raw, { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

/** Signed distance from point to a rounded rectangle (negative = inside). */
function roundedRectSdf(px, py, size, radius) {
  const half = size / 2;
  const qx = Math.abs(px - half) - (half - radius);
  const qy = Math.abs(py - half) - (half - radius);
  const outside = Math.hypot(Math.max(qx, 0), Math.max(qy, 0));
  return outside + Math.min(Math.max(qx, qy), 0) - radius;
}

/** Signed distance to a rotated ellipse (approximate, good enough at icon sizes). */
function ellipseSdf(px, py, cx, cy, rx, ry, angleRad) {
  const cos = Math.cos(-angleRad);
  const sin = Math.sin(-angleRad);
  const dx = px - cx;
  const dy = py - cy;
  const u = (dx * cos - dy * sin) / rx;
  const v = (dx * sin + dy * cos) / ry;
  const len = Math.hypot(u, v);
  const mean = (rx + ry) / 2;
  return (len - 1) * mean;
}

/** Distance from point to a line segment. */
function segmentDistance(px, py, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const lenSq = dx * dx + dy * dy;
  const t = lenSq === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / lenSq));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function draw(size, { maskable = false, opaque = false } = {}) {
  const px = Buffer.alloc(size * size * 4);
  const S = size;

  const set = (x, y, [r, g, b], alpha) => {
    if (x < 0 || y < 0 || x >= S || y >= S) return;
    const i = (y * S + x) * 4;
    if (opaque) {
      const a = alpha / 255;
      px[i] = Math.round(r * a + px[i] * (1 - a));
      px[i + 1] = Math.round(g * a + px[i + 1] * (1 - a));
      px[i + 2] = Math.round(b * a + px[i + 2] * (1 - a));
      px[i + 3] = 255;
    } else {
      px[i] = r;
      px[i + 1] = g;
      px[i + 2] = b;
      px[i + 3] = Math.max(alpha, px[i + 3]);
    }
  };

  // --- 1. background ---
  const radius = maskable || opaque ? 0 : S * 0.22;
  // artwork scale: maskable icons keep content inside the 80% safe zone
  const artScale = maskable ? 0.68 : 0.86;
  const artCx = S / 2;
  const artCy = S / 2;

  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      if (maskable || opaque) {
        set(x, y, BG, 255);
      } else if (roundedRectSdf(x + 0.5, y + 0.5, S, radius) <= 0) {
        set(x, y, BG, 255);
      }
    }
  }

  // --- 2. leaf (rotated ellipse) ---
  const leafCx = artCx;
  const leafCy = artCy - S * 0.1 * artScale;
  const leafRx = S * 0.21 * artScale;
  const leafRy = S * 0.135 * artScale;
  const leafAngle = (-38 * Math.PI) / 180;
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      if (ellipseSdf(x + 0.5, y + 0.5, leafCx, leafCy, leafRx, leafRy, leafAngle) <= 0) {
        set(x, y, LEAF, 255);
      }
    }
  }

  // --- 3. leaf vein (diagonal stroke) ---
  const veinHalf = S * 0.018 * artScale;
  const vx1 = leafCx - leafRx * 0.85;
  const vy1 = leafCy + leafRy * 0.62;
  const vx2 = leafCx + leafRx * 0.85;
  const vy2 = leafCy - leafRy * 0.62;
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      if (segmentDistance(x + 0.5, y + 0.5, vx1, vy1, vx2, vy2) <= veinHalf) {
        set(x, y, VEIN, 255);
      }
    }
  }

  // --- 4. signal arcs (four upper semicircle bumps) ---
  const arcR = S * 0.105 * artScale;
  const arcStroke = S * 0.021 * artScale;
  const baselineY = artCy + S * 0.28 * artScale;
  const firstCx = artCx - 1.5 * arcR;
  const step = 2 * arcR * 0.86;
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      for (let k = 0; k < 4; k++) {
        const cx = firstCx + k * step;
        const d = Math.hypot(x + 0.5 - cx, y + 0.5 - (baselineY - arcR));
        // upper half only (y above the bump centre)
        if (Math.abs(d - arcR) <= arcStroke && y + 0.5 <= baselineY - arcR) {
          set(x, y, ARC, 255);
        }
      }
    }
  }

  return encodePng(S, S, px);
}

mkdirSync(outDir, { recursive: true });
for (const [name, size, opts] of [
  ["icon-192.png", 192, {}],
  ["icon-512.png", 512, {}],
  ["maskable-icon-192.png", 192, { maskable: true }],
  ["maskable-icon-512.png", 512, { maskable: true }],
  ["apple-touch-icon.png", 180, { opaque: true }],
]) {
  writeFileSync(path.join(outDir, name), draw(size, opts));
  console.log(`wrote public/icons/${name} (${size}x${size})`);
}
