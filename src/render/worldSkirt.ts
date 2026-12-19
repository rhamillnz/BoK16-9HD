import * as THREE from 'three/webgpu';
import { patchNoise } from './flora';

/**
 * Ground beyond the zone's own tiles (the new look), so a view towards the world's edge sees the land carry on into
 * the haze instead of stopping in mid-air. Every tile within `ring` tiles of the zone that the zone does not have gets
 * a small grid; each vertex takes the height of the nearest point just inside the nearest zone tile, so the skirt
 * continues the ground at its edge height. Fog has swallowed it well before its outer rim.
 */

export interface SkirtOptions {
  /** Render units per tile (TILE_SIZE / WORLD_SCALE). */
  tileSize: number;
  /** How many tiles out from the zone the skirt reaches. */
  ring: number;
  /** Grid cells per tile side. */
  cells: number;
  /** Texture repeat span (render units), as the terrain strips use. */
  uvSpan: number;
  /** Drop below the edge height, so the skirt never pokes through the zone's own ground at the seam. */
  sink: number;
}

export const DEFAULT_SKIRT: SkirtOptions = { tileSize: 640, ring: 2, cells: 6, uvSpan: 8, sink: 0.08 };

/** Render-space rectangle of a tile: x from tx, z from -ty (render z is BaK -y). */
export function tileRect(tx: number, ty: number, size: number): { x0: number; x1: number; z0: number; z1: number } {
  return { x0: tx * size, x1: (tx + 1) * size, z0: -(ty + 1) * size, z1: -ty * size };
}

/** The non-zone tiles within `ring` (chessboard distance) of a zone tile. */
export function skirtTiles(tiles: readonly (readonly [number, number])[], ring: number): [number, number][] {
  const have = new Set(tiles.map(([x, y]) => `${x},${y}`));
  const out = new Map<string, [number, number]>();
  for (const [tx, ty] of tiles)
    for (let dy = -ring; dy <= ring; dy++)
      for (let dx = -ring; dx <= ring; dx++) {
        const k = `${tx + dx},${ty + dy}`;
        if (!have.has(k) && !out.has(k)) out.set(k, [tx + dx, ty + dy]);
      }
  return [...out.values()];
}

/** Distance from (x, z) to the nearest zone tile, and the nearest point just inside it. */
function nearestInside(rects: readonly ReturnType<typeof tileRect>[], x: number, z: number, inset: number) {
  let best = Infinity;
  let bx = 0,
    bz = 0;
  for (const r of rects) {
    const cx = Math.min(r.x1 - inset, Math.max(r.x0 + inset, x));
    const cz = Math.min(r.z1 - inset, Math.max(r.z0 + inset, z));
    const d = (cx - x) ** 2 + (cz - z) ** 2;
    if (d < best) {
      best = d;
      bx = cx;
      bz = cz;
    }
  }
  return { dist: Math.sqrt(best), x: bx, z: bz };
}

/** The skirt's height at (x, z): the ground's height just inside the nearest zone tile, a little lower. */
export function skirtHeight(
  tiles: readonly (readonly [number, number])[],
  heightAt: (x: number, z: number) => number,
  opts: SkirtOptions = DEFAULT_SKIRT,
): (x: number, z: number) => number {
  const rects = tiles.map(([tx, ty]) => tileRect(tx, ty, opts.tileSize));
  return (x, z) => {
    const n = nearestInside(rects, x, z, 0.5);
    return heightAt(n.x, n.z) - opts.sink;
  };
}

/** A tree site on the skirt; `r` is a stable random number in [0, 1) for picking the model, size and turn. */
export interface GroveSite {
  x: number;
  z: number;
  r: number;
}

/**
 * Tree sites on the skirt: a jittered grid (`spacing`) kept where a slow patch noise makes groves and woods,
 * from `clear` to `reach` render units out from the zone's edge, thinning with distance.
 */
export function skirtGroves(
  tiles: readonly (readonly [number, number])[],
  seed: number,
  opts: SkirtOptions = DEFAULT_SKIRT,
  reach = 420,
  spacing = 9,
  clear = 6,
): GroveSite[] {
  const rects = tiles.map(([tx, ty]) => tileRect(tx, ty, opts.tileSize));
  const out: GroveSite[] = [];
  const hash = (a: number, b: number) => {
    const h = Math.sin(a * 127.1 + b * 311.7 + seed * 74.7) * 43758.5453;
    return h - Math.floor(h);
  };
  for (const [tx, ty] of skirtTiles(tiles, opts.ring)) {
    const t = tileRect(tx, ty, opts.tileSize);
    for (let z = t.z0; z < t.z1; z += spacing)
      for (let x = t.x0; x < t.x1; x += spacing) {
        const px = x + hash(x, z) * spacing,
          pz = z + hash(z, x) * spacing;
        const d = nearestInside(rects, px, pz, 0).dist;
        if (d < clear || d > reach) continue;
        const grove = patchNoise(px, pz, 70, seed);
        if (grove < 0.55 + (d / reach) * 0.15) continue;
        out.push({ x: px, z: pz, r: hash(px + 1.3, pz + 7.1) });
      }
  }
  return out;
}

export function buildSkirtGeometry(
  tiles: readonly (readonly [number, number])[],
  heightAt: (x: number, z: number) => number,
  opts: SkirtOptions = DEFAULT_SKIRT,
): THREE.BufferGeometry | undefined {
  const outer = skirtTiles(tiles, opts.ring);
  if (!outer.length || !tiles.length) return undefined;
  const edgeHeight = skirtHeight(tiles, heightAt, opts);
  const pos: number[] = [];
  const uv: number[] = [];
  const index: number[] = [];
  const n = opts.cells;
  for (const [tx, ty] of outer) {
    const r = tileRect(tx, ty, opts.tileSize);
    const base = pos.length / 3;
    for (let j = 0; j <= n; j++)
      for (let i = 0; i <= n; i++) {
        const x = r.x0 + ((r.x1 - r.x0) * i) / n;
        const z = r.z0 + ((r.z1 - r.z0) * j) / n;
        pos.push(x, edgeHeight(x, z), z);
        uv.push(x / opts.uvSpan, z / opts.uvSpan);
      }
    for (let j = 0; j < n; j++)
      for (let i = 0; i < n; i++) {
        const a = base + j * (n + 1) + i;
        index.push(a, a + n + 1, a + 1, a + 1, a + n + 1, a + n + 2);
      }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(index);
  g.computeVertexNormals();
  return g;
}
