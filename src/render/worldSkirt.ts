import * as THREE from 'three/webgpu';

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

export function buildSkirtGeometry(
  tiles: readonly (readonly [number, number])[],
  heightAt: (x: number, z: number) => number,
  opts: SkirtOptions = DEFAULT_SKIRT,
): THREE.BufferGeometry | undefined {
  const outer = skirtTiles(tiles, opts.ring);
  if (!outer.length || !tiles.length) return undefined;
  const rects = tiles.map(([tx, ty]) => tileRect(tx, ty, opts.tileSize));
  const inset = 0.5;
  const edgeHeight = (x: number, z: number) => {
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
    return heightAt(bx, bz) - opts.sink;
  };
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
