import * as THREE from 'three/webgpu';
import { patchNoise } from './flora';
import { hash2 } from './grassMath';

/**
 * Distance from the foot of the cliffs, baked into a grid like the road field: every cell holds the exact distance
 * from its centre to the nearest steep wall triangle's outline seen from above. The meadow shader lays its scree, soil and thin-grass apron by this distance, and the
 * foot rocks and plants are placed by it. Pure data plus a texture builder, so it can be unit-tested without a GPU.
 */
export interface CliffFootField {
  minX: number;
  minZ: number;
  /** Cell size (render units). */
  cell: number;
  w: number;
  h: number;
  /** Distance (render units) to the nearest cliff wall (seen from above), capped at CLIFF_FOOT_MAX. */
  dist: Float32Array;
  /** 1 where a hill lies over the cell (its top, ledges or walls), 0 on open ground. */
  covered: Uint8Array;
}

/** Distances are stored up to this (render units); the apron is a few units wide. */
export const CLIFF_FOOT_MAX = 12;

/** Hill faces steeper than this (|normal.y| below it) count as cliff walls. */
export const WALL_MAX_NY = 0.55;

/** Grid over the hills' footprint plus a margin; `maxCells` bounds the larger side. */
export function buildCliffFootField(hillTriangles: ArrayLike<number>, maxCells = 2048): CliffFootField | undefined {
  if (hillTriangles.length < 9) return undefined;
  let minX = Infinity,
    maxX = -Infinity,
    minZ = Infinity,
    maxZ = -Infinity;
  for (let i = 0; i + 2 < hillTriangles.length; i += 3) {
    minX = Math.min(minX, hillTriangles[i]!);
    maxX = Math.max(maxX, hillTriangles[i]!);
    minZ = Math.min(minZ, hillTriangles[i + 2]!);
    maxZ = Math.max(maxZ, hillTriangles[i + 2]!);
  }
  const pad = CLIFF_FOOT_MAX;
  minX -= pad;
  minZ -= pad;
  maxX += pad;
  maxZ += pad;
  // Fine cells (at most 0.5 units) unless the hills spread too far for the cap.
  const cell = Math.max(0.5, Math.max(maxX - minX, maxZ - minZ) / maxCells);
  const w = Math.ceil((maxX - minX) / cell) + 1;
  const h = Math.ceil((maxZ - minZ) / cell) + 1;
  const dist = new Float32Array(w * h).fill(CLIFF_FOOT_MAX);
  const covered = new Uint8Array(w * h);
  const reach = Math.ceil(CLIFF_FOOT_MAX / cell) + 1;
  // Exact distance from each cell centre to a wall's top-down segment, kept as the minimum: distance to a straight
  // edge is linear, so bilinear sampling between even coarse cells follows straight and diagonal walls closely.
  const segment = (px: number, pz: number, qx: number, qz: number) => {
    const dx = qx - px,
      dz = qz - pz;
    const len2 = dx * dx + dz * dz;
    const i0 = Math.max(0, Math.floor((Math.min(px, qx) - minX) / cell) - reach),
      i1 = Math.min(w - 1, Math.ceil((Math.max(px, qx) - minX) / cell) + reach);
    const j0 = Math.max(0, Math.floor((Math.min(pz, qz) - minZ) / cell) - reach),
      j1 = Math.min(h - 1, Math.ceil((Math.max(pz, qz) - minZ) / cell) + reach);
    for (let j = j0; j <= j1; j++) {
      const cz = minZ + j * cell;
      for (let i = i0; i <= i1; i++) {
        const cx = minX + i * cell;
        const t = len2 > 1e-12 ? Math.max(0, Math.min(1, ((cx - px) * dx + (cz - pz) * dz) / len2)) : 0;
        const d = Math.hypot(cx - px - dx * t, cz - pz - dz * t);
        const k = j * w + i;
        if (d < dist[k]!) dist[k] = d;
      }
    }
  };
  for (let t = 0; t + 8 < hillTriangles.length; t += 9) {
    coverTriangle(hillTriangles, t, minX, minZ, cell, w, h, covered);
    // Only walls: a grassy hill's gentle flank runs into the meadow without a foot.
    const ux = hillTriangles[t + 3]! - hillTriangles[t]!,
      uy = hillTriangles[t + 4]! - hillTriangles[t + 1]!,
      uz = hillTriangles[t + 5]! - hillTriangles[t + 2]!;
    const vx = hillTriangles[t + 6]! - hillTriangles[t]!,
      vy = hillTriangles[t + 7]! - hillTriangles[t + 1]!,
      vz = hillTriangles[t + 8]! - hillTriangles[t + 2]!;
    const ny = uz * vx - ux * vz;
    const len = Math.hypot(uy * vz - uz * vy, ny, ux * vy - uy * vx);
    if (len < 1e-9 || Math.abs(ny) / len > WALL_MAX_NY) continue;
    const ax = hillTriangles[t]!,
      az = hillTriangles[t + 2]!,
      bx = hillTriangles[t + 3]!,
      bz = hillTriangles[t + 5]!,
      cx = hillTriangles[t + 6]!,
      cz = hillTriangles[t + 8]!;
    segment(ax, az, bx, bz);
    segment(bx, bz, cx, cz);
    segment(cx, cz, ax, az);
  }
  return { minX, minZ, cell, w, h, dist, covered };
}

/** Marks the cells under a triangle (seen from above) whose centre it covers, plus its corners' cells. */
function coverTriangle(
  tri: ArrayLike<number>,
  t: number,
  minX: number,
  minZ: number,
  cell: number,
  w: number,
  h: number,
  out: Uint8Array,
): void {
  const ax = (tri[t]! - minX) / cell,
    az = (tri[t + 2]! - minZ) / cell;
  const bx = (tri[t + 3]! - minX) / cell,
    bz = (tri[t + 5]! - minZ) / cell;
  const cx = (tri[t + 6]! - minX) / cell,
    cz = (tri[t + 8]! - minZ) / cell;
  out[Math.round(az) * w + Math.round(ax)] = 1;
  out[Math.round(bz) * w + Math.round(bx)] = 1;
  out[Math.round(cz) * w + Math.round(cx)] = 1;
  const area = (bx - ax) * (cz - az) - (bz - az) * (cx - ax);
  if (Math.abs(area) < 1e-9) return;
  const x0 = Math.max(0, Math.floor(Math.min(ax, bx, cx))),
    x1 = Math.min(w - 1, Math.ceil(Math.max(ax, bx, cx)));
  const z0 = Math.max(0, Math.floor(Math.min(az, bz, cz))),
    z1 = Math.min(h - 1, Math.ceil(Math.max(az, bz, cz)));
  for (let j = z0; j <= z1; j++)
    for (let i = x0; i <= x1; i++) {
      const w0 = ((bx - i) * (cz - j) - (bz - j) * (cx - i)) / area;
      const w1 = ((cx - i) * (az - j) - (cz - j) * (ax - i)) / area;
      if (w0 >= 0 && w1 >= 0 && w0 + w1 <= 1) out[j * w + i] = 1;
    }
}

/** True on open ground (no hill over the cell): the foot below a cliff, not the top of one. */
export function onCliffFloor(f: CliffFootField, x: number, z: number): boolean {
  const i = Math.round((x - f.minX) / f.cell),
    j = Math.round((z - f.minZ) / f.cell);
  if (i < 0 || j < 0 || i >= f.w || j >= f.h) return true;
  return !f.covered[j * f.w + i];
}

/** Distance from the hills' foot at a render-space point (bilinear; outside the grid: CLIFF_FOOT_MAX). */
export function sampleCliffFoot(f: CliffFootField, x: number, z: number): number {
  const gx = (x - f.minX) / f.cell,
    gz = (z - f.minZ) / f.cell;
  const i = Math.floor(gx),
    j = Math.floor(gz);
  if (i < 0 || j < 0 || i + 1 >= f.w || j + 1 >= f.h) return CLIFF_FOOT_MAX;
  const fx = gx - i,
    fz = gz - j;
  const d = (a: number, b: number) => f.dist[(j + b) * f.w + i + a]!;
  return (d(0, 0) * (1 - fx) + d(1, 0) * fx) * (1 - fz) + (d(0, 1) * (1 - fx) + d(1, 1) * fx) * fz;
}

/** R8 texture of dist / CLIFF_FOOT_MAX. Row j is z = minZ + j·cell. */
export function cliffFootTexture(f: CliffFootField): THREE.DataTexture {
  const data = new Uint8Array(f.w * f.h * 4);
  for (let i = 0; i < f.w * f.h; i++) {
    const v = Math.round((f.dist[i]! / CLIFF_FOOT_MAX) * 255);
    data[i * 4] = v;
    data[i * 4 + 3] = 255;
  }
  const tex = new THREE.DataTexture(data, f.w, f.h, THREE.RGBAFormat);
  tex.colorSpace = THREE.NoColorSpace;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.needsUpdate = true;
  return tex;
}

export interface FootSpot {
  x: number;
  z: number;
  /** Distance from the wall. */
  d: number;
  /** Hash in [0, 1) for the spot's own choices. */
  r: number;
}

/**
 * Spots along the cliff foot on open ground (distance in (0, maxDist]), one try per field cell kept with `rate`, only inside
 * patches (slow noise above `patchCut`), so rubble lies in drifts with clean stretches of foot between them.
 */
export function footSpots(
  f: CliffFootField,
  seed: number,
  rate: number,
  maxDist: number,
  patchCut = 0.5,
  tries = 1,
): FootSpot[] {
  const out: FootSpot[] = [];
  for (let j = 0; j < f.h; j++)
    for (let i = 0; i < f.w; i++) {
      const cellDist = f.dist[j * f.w + i]!;
      // Cells a little beyond the band can still hold spots inside it.
      if (cellDist <= 0 || cellDist > maxDist + f.cell * 0.5) continue;
      for (let k = 0; k < tries; k++) {
        const key = i * 8 + k;
        if (hash2(key, j, seed) >= rate) continue;
        const x = f.minX + (i + hash2(j, key, seed + 1) - 0.5) * f.cell;
        const z = f.minZ + (j + hash2(key + 7, j, seed + 2) - 0.5) * f.cell;
        const d = sampleCliffFoot(f, x, z);
        if (d <= 0.15 || d > maxDist) continue;
        if (patchNoise(x, z, 9, seed + 3) < patchCut || !onCliffFloor(f, x, z)) continue;
        out.push({ x, z, d, r: hash2(key, j + 3, seed + 4) });
      }
    }
  return out;
}
