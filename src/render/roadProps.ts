import { hash2 } from './grassMath';
import type { GroundMask } from './grassMath';

/**
 * Props beside the roads (?pbr=1), set out from the road-edge cells of the road mask along their outward normals:
 *  - fences and hedges in runs along the outer streets of towns (town weight high, but not the packed centre);
 *  - milestones every so often out in the country;
 *  - now and then a small wayside shrine, set back a little and facing the road.
 * Pure data, so it can be tested without a GPU; roadPropMeshes.ts draws them.
 */
export type RoadPropKind = 'fence' | 'hedge' | 'milestone' | 'shrine';

export interface RoadProp {
  kind: RoadPropKind;
  x: number;
  z: number;
  /** Rotation about +Y: local +z faces the road, local +x runs along it. */
  angle: number;
}

/** A road-edge cell (render units) with the outward normal, away from the road. */
export interface RoadEdge {
  x: number;
  z: number;
  nx: number;
  nz: number;
}

/**
 * Road-edge cells of a road mask (BaK units, `cell`-sized cells) with their outward normals: the sum of the offsets
 * to non-road cells within two cells, so the normal follows the road's line rather than single steps of the
 * raster. Cells deep in a junction (no clear side) are left out.
 */
export function roadEdges(mask: GroundMask, worldScale: number, cell = 100): RoadEdge[] {
  const out: RoadEdge[] = [];
  mask.forEachSet((x, y) => {
    let nx = 0;
    let ny = 0;
    let edge = false;
    for (let dy = -2; dy <= 2; dy++) {
      for (let dx = -2; dx <= 2; dx++) {
        if ((dx || dy) && !mask.get(x + dx * cell, y + dy * cell)) {
          nx += dx;
          ny += dy;
          if (Math.abs(dx) + Math.abs(dy) === 1) edge = true;
        }
      }
    }
    const n = Math.hypot(nx, ny);
    if (!edge || n < 2) return;
    // BaK (x east, y north) to render (x east, z south).
    out.push({ x: x / worldScale, z: -y / worldScale, nx: nx / n, nz: -ny / n });
  });
  return out;
}

export interface RoadPropOptions {
  seed: number;
  /** Distance out from the road-edge cell centre (render units) of each kind's line. */
  fenceDist: number;
  mileDist: number;
  shrineDist: number;
  /** One fence or hedge segment per block of this side; segments are FENCE_LENGTH long. */
  fenceBlock: number;
  /** Fence and hedge come in runs: each block of this side is all one or the other, or a gap. */
  runBlock: number;
  gapChance: number;
  hedgeShare: number;
  /** Fences only where the town weight is at least this, and the town core at most townCoreMax. */
  townMin: number;
  townCoreMax: number;
  /** One milestone per block of this side, where the town weight is at most mileTownMax. */
  mileBlock: number;
  mileTownMax: number;
  shrineBlock: number;
  shrineTownMax: number;
  /** Skip spots where the ground rises or falls more than this per unit (hill sides, banks). */
  maxSlope: number;
}

export const DEFAULT_ROAD_PROPS: Omit<RoadPropOptions, 'seed'> = {
  fenceDist: 1.6,
  mileDist: 1.1,
  shrineDist: 2.6,
  fenceBlock: 3,
  runBlock: 18,
  gapChance: 0.2,
  hedgeShare: 0.45,
  townMin: 0.5,
  townCoreMax: 0.3,
  mileBlock: 150,
  mileTownMax: 0.1,
  shrineBlock: 600,
  shrineTownMax: 0.25,
  maxSlope: 0.45,
};

/** Length of one fence or hedge segment (render units). */
export const FENCE_LENGTH = 3;

const SALT: Record<RoadPropKind, number> = { fence: 1, hedge: 1, milestone: 2, shrine: 3 };

/**
 * Picks props beside the road `edges`. `place` gives the town weight and town-core weight at a render-space point
 * (the road field), `onRoad` whether a point is road (props never stand on one), `height` the ground height.
 */
export function roadPropPlacements(
  edges: readonly RoadEdge[],
  place: (x: number, z: number) => { town: number; core: number },
  onRoad: (x: number, z: number) => boolean,
  height: (x: number, z: number) => number,
  opts: RoadPropOptions,
): RoadProp[] {
  // Per kind and block: the candidate with the lowest hash wins, so each block gets at most one.
  const best = new Map<string, { h: number; prop: RoadProp }>();
  edges.forEach((e, idx) => {
    const kinds: [RoadPropKind | 'run', number, number][] = [
      ['run', opts.fenceDist, opts.fenceBlock],
      ['milestone', opts.mileDist, opts.mileBlock],
      ['shrine', opts.shrineDist, opts.shrineBlock],
    ];
    for (const [k, dist, block] of kinds) {
      const x = e.x + e.nx * dist;
      const z = e.z + e.nz * dist;
      const { town, core } = place(x, z);
      let kind: RoadPropKind;
      if (k === 'run') {
        if (town < opts.townMin || core > opts.townCoreMax) continue;
        const run = hash2(Math.floor(x / opts.runBlock), Math.floor(z / opts.runBlock), opts.seed * 31 + 5);
        if (run < opts.gapChance) continue;
        kind = run < opts.gapChance + (1 - opts.gapChance) * opts.hedgeShare ? 'hedge' : 'fence';
      } else {
        kind = k;
        if (town > (k === 'milestone' ? opts.mileTownMax : opts.shrineTownMax)) continue;
      }
      // Clear of every road (junctions, the far side of a bend), and on level ground across and along the line.
      const half = kind === 'fence' || kind === 'hedge' ? FENCE_LENGTH / 2 : 0.5;
      const tx = -e.nz;
      const tz = e.nx;
      if (onRoad(x, z) || onRoad(x + tx * half, z + tz * half) || onRoad(x - tx * half, z - tz * half)) continue;
      const h0 = height(x, z);
      if (Math.abs(height(x + e.nx, z + e.nz) - h0) > opts.maxSlope) continue;
      if (
        Math.abs(height(x + tx * half, z + tz * half) - height(x - tx * half, z - tz * half)) >
        opts.maxSlope * 2 * half
      )
        continue;
      const key = `${SALT[kind]}|${Math.floor(x / block)}|${Math.floor(z / block)}`;
      const h = hash2(idx, SALT[kind], opts.seed * 7 + 3);
      const prev = best.get(key);
      // Facing the road: local +z points back along -n.
      if (!prev || h < prev.h) best.set(key, { h, prop: { kind, x, z, angle: Math.atan2(-e.nx, -e.nz) } });
    }
  });
  return [...best.values()].map((b) => b.prop);
}

/**
 * Collision outline (BaK units, x east, y north) of a prop's footprint: a box of half-sizes `hx` along the road and
 * `hz` across it, centred on the prop and turned with it. Render space is x east, z south, scaled by `worldScale`.
 */
export function orientedFootprint(
  p: RoadProp,
  hx: number,
  hz: number,
  worldScale: number,
): { points: number[]; minX: number; minY: number; maxX: number; maxY: number } {
  const ax = Math.cos(p.angle);
  const az = -Math.sin(p.angle);
  const bx = Math.sin(p.angle);
  const bz = Math.cos(p.angle);
  const points: number[] = [];
  for (const [u, v] of [
    [-1, -1],
    [1, -1],
    [1, 1],
    [-1, 1],
  ] as const) {
    const x = p.x + ax * hx * u + bx * hz * v;
    const z = p.z + az * hx * u + bz * hz * v;
    points.push(x * worldScale, -z * worldScale);
  }
  // Counter-clockwise in BaK space, like footprintPolygon's outlines.
  let area = 0;
  for (let i = 0; i < 4; i++) {
    const j = (i + 1) % 4;
    area += points[i * 2]! * points[j * 2 + 1]! - points[j * 2]! * points[i * 2 + 1]!;
  }
  if (area < 0) {
    const pairs = [0, 1, 2, 3].map((i) => [points[i * 2]!, points[i * 2 + 1]!]).reverse();
    points.splice(0, 8, ...pairs.flat());
  }
  const xs = points.filter((_, i) => i % 2 === 0);
  const ys = points.filter((_, i) => i % 2 === 1);
  return { points, minX: Math.min(...xs), minY: Math.min(...ys), maxX: Math.max(...xs), maxY: Math.max(...ys) };
}

/** Half-sizes (along, across the road) of each kind's collision box. */
export const PROP_FOOTPRINT: Record<RoadPropKind, readonly [number, number]> = {
  fence: [FENCE_LENGTH / 2, 0.12],
  hedge: [FENCE_LENGTH / 2, 0.5],
  milestone: [0.2, 0.12],
  shrine: [0.4, 0.4],
};
