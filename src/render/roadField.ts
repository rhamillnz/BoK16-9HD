import * as THREE from 'three/webgpu';

/**
 * A zone-wide map of where the roads and towns are, baked once when the zone is built and sampled by the
 * road and grass shaders (render units: x east, z south):
 *  - `dist`: distance from the nearest cart-road strip (0 on the road), for verges and ditches;
 *  - `town`: 1 in and around a town, fading to 0 in the country, for paving roads near towns;
 *  - `remote`: 0 near a town, rising to 1 far out in the wilds (REMOTE_FAR), for wilder roads far from towns;
 *  - `core`: 1 where town buildings stand thick (a town centre), 0 on its outer streets and outside it.
 * Pure data (plus a texture builder) so it can be unit-tested without a GPU.
 */
export interface RoadField {
  minX: number;
  minZ: number;
  /** Cell size (render units). */
  cell: number;
  w: number;
  h: number;
  dist: Float32Array;
  town: Float32Array;
  remote: Float32Array;
  core: Float32Array;
}

/** Distances beyond this (render units) are stored as this; the texture spans 0..MAX_DIST. */
export const ROAD_FIELD_MAX_DIST = 32;
/** A building is part of a town when at least this many other town buildings stand within TOWN_RADIUS. */
export const TOWN_MIN_NEIGHBOURS = 2;
export const TOWN_RADIUS = 45;
/** Town weight is 1 within TOWN_NEAR of a town building and 0 beyond TOWN_FAR (render units). */
export const TOWN_NEAR = 22;
export const TOWN_FAR = 60;
/** Remoteness is 0 out to TOWN_FAR from a town building and 1 from REMOTE_FAR (render units). */
export const REMOTE_FAR = 4000;
/** A town building adds up to 1 to the centre density within CORE_RADIUS; core is 1 at CORE_FULL. */
export const CORE_RADIUS = 60;
export const CORE_FULL = 3;

const smoothstep = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

/** 1D squared-distance transform (Felzenszwalb & Huttenlocher), in place over `f` with `n` samples. */
function edt1d(f: Float64Array, n: number, d: Float64Array, v: Int32Array, z: Float64Array): void {
  let k = 0;
  v[0] = 0;
  z[0] = -Infinity;
  z[1] = Infinity;
  for (let q = 1; q < n; q++) {
    let s = (f[q]! + q * q - (f[v[k]!]! + v[k]! * v[k]!)) / (2 * q - 2 * v[k]!);
    while (s <= z[k]!) {
      k--;
      s = (f[q]! + q * q - (f[v[k]!]! + v[k]! * v[k]!)) / (2 * q - 2 * v[k]!);
    }
    k++;
    v[k] = q;
    z[k] = s;
    z[k + 1] = Infinity;
  }
  k = 0;
  for (let q = 0; q < n; q++) {
    while (z[k + 1]! < q) k++;
    d[q] = (q - v[k]!) * (q - v[k]!) + f[v[k]!]!;
  }
}

/** Exact Euclidean distance (in cells) from every cell to the nearest seed cell. */
export function distanceTransform(seed: Uint8Array, w: number, h: number): Float32Array {
  const INF = 1e20;
  const grid = new Float64Array(w * h);
  for (let i = 0; i < w * h; i++) grid[i] = seed[i] ? 0 : INF;
  const n = Math.max(w, h);
  const f = new Float64Array(n);
  const d = new Float64Array(n);
  const v = new Int32Array(n);
  const z = new Float64Array(n + 1);
  for (let x = 0; x < w; x++) {
    for (let y = 0; y < h; y++) f[y] = grid[y * w + x]!;
    edt1d(f, h, d, v, z);
    for (let y = 0; y < h; y++) grid[y * w + x] = d[y]!;
  }
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) f[x] = grid[y * w + x]!;
    edt1d(f, w, d, v, z);
    for (let x = 0; x < w; x++) grid[y * w + x] = d[x]!;
  }
  const out = new Float32Array(w * h);
  for (let i = 0; i < w * h; i++) out[i] = Math.sqrt(grid[i]!);
  return out;
}

/** Town buildings that stand with enough neighbours to count as a town (lone farmhouses do not). */
export function townBuildings(buildings: readonly { x: number; z: number }[]): { x: number; z: number }[] {
  return buildings.filter(
    (b) =>
      buildings.filter((o) => o !== b && Math.hypot(o.x - b.x, o.z - b.z) <= TOWN_RADIUS).length >= TOWN_MIN_NEIGHBOURS,
  );
}

/**
 * Bakes the field from the cart-road triangles (render-space x,y,z triples) and the town buildings.
 * The grid covers the roads plus a margin, with cells no larger than `maxCells` across.
 */
export function buildRoadField(
  roadTriangles: readonly number[],
  buildings: readonly { x: number; z: number }[],
  maxCells = 1024,
): RoadField | undefined {
  if (roadTriangles.length < 9) return undefined;
  let minX = Infinity,
    maxX = -Infinity,
    minZ = Infinity,
    maxZ = -Infinity;
  for (let i = 0; i < roadTriangles.length; i += 3) {
    minX = Math.min(minX, roadTriangles[i]!);
    maxX = Math.max(maxX, roadTriangles[i]!);
    minZ = Math.min(minZ, roadTriangles[i + 2]!);
    maxZ = Math.max(maxZ, roadTriangles[i + 2]!);
  }
  const pad = ROAD_FIELD_MAX_DIST;
  minX -= pad;
  minZ -= pad;
  maxX += pad;
  maxZ += pad;
  const cell = Math.max(1, Math.max(maxX - minX, maxZ - minZ) / maxCells);
  const w = Math.ceil((maxX - minX) / cell) + 1;
  const h = Math.ceil((maxZ - minZ) / cell) + 1;

  // Rasterise the road: a cell is road when its centre lies in a road triangle.
  const road = new Uint8Array(w * h);
  for (let t = 0; t + 8 < roadTriangles.length; t += 9) {
    const ax = roadTriangles[t]!,
      az = roadTriangles[t + 2]!;
    const bx = roadTriangles[t + 3]!,
      bz = roadTriangles[t + 5]!;
    const cx = roadTriangles[t + 6]!,
      cz = roadTriangles[t + 8]!;
    const area = (bx - ax) * (cz - az) - (bz - az) * (cx - ax);
    if (Math.abs(area) < 1e-9) continue;
    const i0 = Math.max(0, Math.floor((Math.min(ax, bx, cx) - minX) / cell));
    const i1 = Math.min(w - 1, Math.ceil((Math.max(ax, bx, cx) - minX) / cell));
    const j0 = Math.max(0, Math.floor((Math.min(az, bz, cz) - minZ) / cell));
    const j1 = Math.min(h - 1, Math.ceil((Math.max(az, bz, cz) - minZ) / cell));
    for (let j = j0; j <= j1; j++)
      for (let i = i0; i <= i1; i++) {
        const px = minX + i * cell,
          pz = minZ + j * cell;
        const w0 = ((bx - px) * (cz - pz) - (bz - pz) * (cx - px)) / area;
        const w1 = ((cx - px) * (az - pz) - (cz - pz) * (ax - px)) / area;
        const w2 = 1 - w0 - w1;
        if (w0 >= 0 && w1 >= 0 && w2 >= 0) road[j * w + i] = 1;
      }
  }
  const dist = distanceTransform(road, w, h);
  for (let i = 0; i < dist.length; i++) dist[i] = Math.min(ROAD_FIELD_MAX_DIST, dist[i]! * cell);

  const towns = townBuildings(buildings);
  const town = new Float32Array(w * h);
  const remote = new Float32Array(w * h).fill(1);
  const core = new Float32Array(w * h);
  if (towns.length) {
    const seed = new Uint8Array(w * h);
    for (const b of towns) {
      const i = Math.round((b.x - minX) / cell),
        j = Math.round((b.z - minZ) / cell);
      if (i >= 0 && j >= 0 && i < w && j < h) seed[j * w + i] = 1;
    }
    const td = distanceTransform(seed, w, h);
    for (let i = 0; i < town.length; i++) {
      town[i] = 1 - smoothstep(TOWN_NEAR, TOWN_FAR, td[i]! * cell);
      remote[i] = smoothstep(TOWN_FAR, REMOTE_FAR, td[i]! * cell);
    }
    // Centre density: each town building adds a soft bump; dense clusters are the town centre.
    const density = new Float32Array(w * h);
    const rc = Math.ceil(CORE_RADIUS / cell);
    for (const b of towns) {
      const bi = Math.round((b.x - minX) / cell),
        bj = Math.round((b.z - minZ) / cell);
      for (let j = Math.max(0, bj - rc); j <= Math.min(h - 1, bj + rc); j++)
        for (let i = Math.max(0, bi - rc); i <= Math.min(w - 1, bi + rc); i++) {
          const d = Math.hypot(minX + i * cell - b.x, minZ + j * cell - b.z);
          density[j * w + i]! += 1 - smoothstep(CORE_RADIUS * 0.5, CORE_RADIUS, d);
        }
    }
    for (let i = 0; i < core.length; i++) core[i] = smoothstep(CORE_FULL - 1.5, CORE_FULL, density[i]!);
  }
  return { minX, minZ, cell, w, h, dist, town, remote, core };
}

/** Field value at a render-space point (nearest cell; outside the grid: far from roads and towns). */
export function sampleRoadField(
  f: RoadField,
  x: number,
  z: number,
): { dist: number; town: number; remote: number; core: number } {
  const i = Math.round((x - f.minX) / f.cell),
    j = Math.round((z - f.minZ) / f.cell);
  if (i < 0 || j < 0 || i >= f.w || j >= f.h) return { dist: ROAD_FIELD_MAX_DIST, town: 0, remote: 1, core: 0 };
  const k = j * f.w + i;
  return { dist: f.dist[k]!, town: f.town[k]!, remote: f.remote[k]!, core: f.core[k]! };
}

/** RGBA8 texture: R = dist / ROAD_FIELD_MAX_DIST, G = town, B = remote, A = core. Row j is z = minZ + j·cell. */
export function roadFieldTexture(f: RoadField): THREE.DataTexture {
  const data = new Uint8Array(f.w * f.h * 4);
  for (let i = 0; i < f.w * f.h; i++) {
    data[i * 4] = Math.round((f.dist[i]! / ROAD_FIELD_MAX_DIST) * 255);
    data[i * 4 + 1] = Math.round(f.town[i]! * 255);
    data[i * 4 + 2] = Math.round(f.remote[i]! * 255);
    data[i * 4 + 3] = Math.round(f.core[i]! * 255);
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
