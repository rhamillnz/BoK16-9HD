import { hash2 } from './grassMath';

/**
 * TreeGen ground flora (the new look): ferns, bracken, wildflowers, heather, gorse, reeds and grass clumps, placed by
 * habitat. Candidate sites come from the ground (meadow), the upward faces of the hills (ledges and tops), the strips
 * beside roads (verges) and the river's shore. Each species grows in its own slow patch field, so plants stand in
 * single-species patches with open ground between them, as they do in real hills. Pure placement here; the instanced
 * meshes are in floraField.ts.
 */

/** `foot`: the meadow along a cliff's foot (ferns, bracken and taller grass hug the base). */
export type Habitat = 'meadow' | 'ledge' | 'verge' | 'shore' | 'foot';

export interface FloraSpecies {
  /** Model name in the override manifest (`tgf_*`). */
  model: string;
  /** Weight per habitat (absent: never there). */
  habitats: Partial<Record<Habitat, number>>;
  /** Uniform scale range around the model's own size. */
  scale: [number, number];
  /** Size of its patches (render units, about metres). */
  patch: number;
  /** Shrub meshes (heather, gorse) are coloured by their textures, the close-up plants per vertex. */
  shrub?: boolean;
  /** Loose stones (tools/blender/pebbles.py, own material): only on barren ground, where they stand in for plants. */
  barrenOnly?: boolean;
}

export const FLORA: readonly FloraSpecies[] = [
  { model: 'tgf_bracken', habitats: { meadow: 1.2, ledge: 0.8, foot: 1.1 }, scale: [0.8, 1.25], patch: 14 },
  { model: 'tgf_ladyfern', habitats: { ledge: 1, shore: 0.5, meadow: 0.25, foot: 1.1 }, scale: [0.75, 1.15], patch: 6 },
  { model: 'tgf_deerfern', habitats: { ledge: 1.1, verge: 0.2, foot: 0.8 }, scale: [0.8, 1.2], patch: 5 },
  { model: 'tgf_royalfern', habitats: { shore: 0.8 }, scale: [0.8, 1.1], patch: 7 },
  { model: 'tgf_heather', habitats: { ledge: 1.3, meadow: 0.5 }, scale: [1.4, 2.2], patch: 10, shrub: true },
  { model: 'tgf_gorse', habitats: { meadow: 0.35, ledge: 0.3, verge: 0.15 }, scale: [1, 1.5], patch: 9, shrub: true },
  { model: 'tgf_daisy', habitats: { meadow: 0.7, verge: 0.8 }, scale: [1.1, 1.6], patch: 5 },
  { model: 'tgf_poppy', habitats: { meadow: 0.45, verge: 0.6 }, scale: [1.1, 1.5], patch: 4 },
  { model: 'tgf_bluebell', habitats: { meadow: 0.5, ledge: 0.3 }, scale: [1.2, 1.7], patch: 4 },
  { model: 'tgf_yarrow', habitats: { meadow: 0.5, verge: 0.9 }, scale: [1.1, 1.6], patch: 5 },
  { model: 'tgf_aster', habitats: { ledge: 0.7 }, scale: [1.5, 2.2], patch: 3 },
  {
    model: 'tgf_hairgrass',
    habitats: { meadow: 0.6, verge: 0.8, ledge: 0.6, shore: 0.6, foot: 1.2 },
    scale: [1, 1.4],
    patch: 6,
  },
  { model: 'tgf_reed', habitats: { shore: 1.6 }, scale: [0.75, 1.2], patch: 6 },
  // Barren worlds: patches of loose stones, the odd knee-high rock among them.
  ...[1, 2, 3, 4].map((i): FloraSpecies => ({
    model: `pebble${i}`,
    habitats: { meadow: 1.4, foot: 1, verge: 0.5 },
    scale: [0.7, 1.8],
    patch: 6,
    barrenOnly: true,
  })),
  ...[1, 2].map((i): FloraSpecies => ({
    model: `stone_rock${i}`,
    habitats: { meadow: 0.3, foot: 0.6 },
    scale: [0.7, 1.4],
    patch: 12,
    barrenOnly: true,
  })),
];

/** Candidate sites per square unit (meadow, ledge) and how much of a habitat the patches cover. */
export interface FloraOptions {
  seed: number;
  density: Record<Habitat, number>;
  /** A site gets a plant where its best species' patch value beats 1 - cover. */
  cover: Record<Habitat, number>;
}

export const DEFAULT_FLORA: Omit<FloraOptions, 'seed'> = {
  density: { meadow: 0.3, ledge: 0.7, verge: 2.4, shore: 1.1, foot: 1 },
  cover: { meadow: 0.5, ledge: 0.72, verge: 0.65, shore: 0.6, foot: 0.8 },
};

/** Flowering species: left out where the ground is not green (red, grey or sandy worlds). */
export const FLOWER_MODELS: ReadonlySet<string> = new Set([
  'tgf_daisy',
  'tgf_poppy',
  'tgf_bluebell',
  'tgf_yarrow',
  'tgf_aster',
]);

/** Below this share of green in the ground's average colour, a zone counts as barren (matches the ground shader). */
export const GREEN_SHARE_MIN = 0.38;

/** Green's share (g / (r + g + b)) of an RGBA image's average colour. */
export function greenShare(rgba: ArrayLike<number>): number {
  let r = 0,
    g = 0,
    b = 0;
  for (let i = 0; i < rgba.length; i += 4) {
    r += rgba[i]!;
    g += rgba[i + 1]!;
    b += rgba[i + 2]!;
  }
  return g / Math.max(1, r + g + b);
}

/** Ground under snow: on average blue is the strongest channel (zone 6's blue-grey strip; red worlds are red). */
export function isSnowGround(rgba: ArrayLike<number>): boolean {
  let r = 0,
    g = 0,
    b = 0;
  for (let i = 0; i < rgba.length; i += 4) {
    r += rgba[i]!;
    g += rgba[i + 1]!;
    b += rgba[i + 2]!;
  }
  return b > r && b >= g;
}

/** Flora for barren ground: sparse ferns and heath on the open plain, the banks and ledges kept. */
export function barrenFlora(o: Omit<FloraOptions, 'seed'>): Omit<FloraOptions, 'seed'> {
  return {
    density: {
      ...o.density,
      // More sites than the plants alone would get: most go to loose stones (barrenOnly), ferns stay sparse.
      meadow: o.density.meadow * 0.9,
      verge: o.density.verge * 0.5,
      ledge: o.density.ledge * 0.7,
    },
    cover: o.cover,
  };
}

/** Smooth value noise in [0, 1] on a grid of `cell`, seeded. */
export function patchNoise(x: number, z: number, cell: number, seed: number): number {
  const gx = x / cell,
    gz = z / cell;
  const ix = Math.floor(gx),
    iz = Math.floor(gz);
  const fx = gx - ix,
    fz = gz - iz;
  const sx = fx * fx * (3 - 2 * fx),
    sz = fz * fz * (3 - 2 * fz);
  const v = (i: number, j: number) => hash2(ix + i, iz + j, seed);
  return (v(0, 0) * (1 - sx) + v(1, 0) * sx) * (1 - sz) + (v(0, 1) * (1 - sx) + v(1, 1) * sx) * sz;
}

/** The species growing at (x, z) in `habitat`, or undefined for open ground. */
export function floraSpeciesAt(
  x: number,
  z: number,
  habitat: Habitat,
  opts: Pick<FloraOptions, 'seed' | 'cover'>,
): FloraSpecies | undefined {
  let best: FloraSpecies | undefined;
  let score = 0;
  FLORA.forEach((s, i) => {
    const w = s.habitats[habitat];
    if (!w) return;
    // Sharpened so patches have cores and edges; weighted by how much the species likes this habitat.
    const n = Math.pow(patchNoise(x, z, s.patch, opts.seed * 31 + i * 7 + 1), 2.2) * w;
    if (n > score) {
      score = n;
      best = s;
    }
  });
  return score > 1 - opts.cover[habitat] ? best : undefined;
}

export interface FloraSite {
  x: number;
  y: number;
  z: number;
  habitat: Habitat;
}

export interface FloraPlant {
  model: string;
  x: number;
  y: number;
  z: number;
  scale: number;
  yaw: number;
}

/** Plants for a list of sites (each site keyed by its position for its random size and turn). */
export function floraPlants(sites: readonly FloraSite[], opts: Pick<FloraOptions, 'seed' | 'cover'>): FloraPlant[] {
  const out: FloraPlant[] = [];
  for (const s of sites) {
    const sp = floraSpeciesAt(s.x, s.z, s.habitat, opts);
    if (!sp) continue;
    const kx = Math.floor(s.x * 37),
      kz = Math.floor(s.z * 37);
    const r = hash2(kx, kz, opts.seed + 11);
    out.push({
      model: sp.model,
      x: s.x,
      y: s.y,
      z: s.z,
      scale: sp.scale[0] + (sp.scale[1] - sp.scale[0]) * r,
      yaw: hash2(kz, kx, opts.seed + 13) * Math.PI * 2,
    });
  }
  return out;
}

/**
 * Random sites on triangles (render-space x,y,z triples, listed by index in `tris`), `density` per square unit,
 * keeping those whose face normal.y is at least `minNy`. Seeded, so a cell always gets the same sites.
 */
export function triangleSites(
  triangles: ArrayLike<number>,
  tris: readonly number[],
  density: number,
  minNy: number,
  habitat: Habitat,
  seed: number,
): FloraSite[] {
  const out: FloraSite[] = [];
  let k = 0;
  for (const t of tris) {
    const i = t * 9;
    const ax = triangles[i]!,
      ay = triangles[i + 1]!,
      az = triangles[i + 2]!;
    const ux = triangles[i + 3]! - ax,
      uy = triangles[i + 4]! - ay,
      uz = triangles[i + 5]! - az;
    const vx = triangles[i + 6]! - ax,
      vy = triangles[i + 7]! - ay,
      vz = triangles[i + 8]! - az;
    const nx = uy * vz - uz * vy,
      ny = uz * vx - ux * vz,
      nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz);
    if (len < 1e-9 || Math.abs(ny) / len < minNy) continue;
    // Expected count is area * density; the fraction is resolved by a hash.
    const want = (len / 2) * density;
    let n = Math.floor(want);
    if (hash2(t, seed, 3) < want - n) n++;
    for (let j = 0; j < n; j++, k++) {
      let a = hash2(t * 31 + j, seed, 5),
        b = hash2(t * 31 + j, seed, 6);
      if (a + b > 1) {
        a = 1 - a;
        b = 1 - b;
      }
      out.push({ x: ax + ux * a + vx * b, y: ay + uy * a + vy * b, z: az + uz * a + vz * b, habitat });
    }
  }
  return out;
}

/** A straight piece of edge (road side or shore) with its outward normal (away from the road or water). */
export interface FloraEdge {
  ax: number;
  az: number;
  bx: number;
  bz: number;
  nx: number;
  nz: number;
}

/** Sites every 1/density units along edges, at hashed offsets in [offMin, offMax] outwards. */
export function edgeSites(
  edges: readonly FloraEdge[],
  density: number,
  offMin: number,
  offMax: number,
  habitat: Habitat,
  heightAt: (x: number, z: number) => number,
  seed: number,
): FloraSite[] {
  const out: FloraSite[] = [];
  edges.forEach((e, ei) => {
    const len = Math.hypot(e.bx - e.ax, e.bz - e.az);
    const n = Math.floor(len * density);
    for (let k = 0; k < n; k++) {
      const t = (k + hash2(ei, k, seed)) / Math.max(1, n);
      const off = offMin + (offMax - offMin) * hash2(k, ei, seed + 1);
      const x = e.ax + (e.bx - e.ax) * t + e.nx * off;
      const z = e.az + (e.bz - e.az) * t + e.nz * off;
      out.push({ x, y: heightAt(x, z), z, habitat });
    }
  });
  return out;
}

/** The two long sides of a road quad (4 corners, render space), each with its outward normal. */
export function quadSides(loop: readonly { x: number; z: number }[]): FloraEdge[] {
  if (loop.length !== 4) return [];
  const cx = (loop[0]!.x + loop[1]!.x + loop[2]!.x + loop[3]!.x) / 4;
  const cz = (loop[0]!.z + loop[1]!.z + loop[2]!.z + loop[3]!.z) / 4;
  const sides = [0, 1, 2, 3].map((i) => {
    const a = loop[i]!,
      b = loop[(i + 1) % 4]!;
    return { a, b, len: Math.hypot(b.x - a.x, b.z - a.z) };
  });
  // The long pair: sides 0 and 2, or 1 and 3.
  const pair = sides[0]!.len + sides[2]!.len >= sides[1]!.len + sides[3]!.len ? [0, 2] : [1, 3];
  return pair.map((i) => {
    const { a, b, len } = sides[i]!;
    let nx = -(b.z - a.z) / (len || 1),
      nz = (b.x - a.x) / (len || 1);
    if (nx * ((a.x + b.x) / 2 - cx) + nz * ((a.z + b.z) / 2 - cz) < 0) {
      nx = -nx;
      nz = -nz;
    }
    return { ax: a.x, az: a.z, bx: b.x, bz: b.z, nx, nz };
  });
}
