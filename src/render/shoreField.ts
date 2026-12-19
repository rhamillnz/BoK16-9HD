import * as THREE from 'three/webgpu';
import { positionWorld, texture, vec2 } from 'three/tsl';
import type { RiverEdge } from './riverBanks';

/**
 * Distance from the river's shore, baked on a grid (the new look's water: silty shallows and foam at the bank, dark
 * deep water in the channel). Exact distance from each cell centre to the shore's segments, so bilinear sampling
 * follows straight and diagonal banks even on coarse cells. Pure data here (tested); the texture and node are GPU.
 */

/** Distances are clamped here (render units): further out is all deep water. */
export const SHORE_MAX = 6;

export interface ShoreField {
  minX: number;
  minZ: number;
  cell: number;
  w: number;
  h: number;
  dist: Float32Array;
}

export function buildShoreField(edges: readonly RiverEdge[], maxCells = 2048): ShoreField | undefined {
  if (!edges.length) return undefined;
  let minX = Infinity,
    maxX = -Infinity,
    minZ = Infinity,
    maxZ = -Infinity;
  for (const e of edges) {
    minX = Math.min(minX, e.ax, e.bx);
    maxX = Math.max(maxX, e.ax, e.bx);
    minZ = Math.min(minZ, e.az, e.bz);
    maxZ = Math.max(maxZ, e.az, e.bz);
  }
  minX -= SHORE_MAX;
  minZ -= SHORE_MAX;
  maxX += SHORE_MAX;
  maxZ += SHORE_MAX;
  const cell = Math.max(0.5, Math.max(maxX - minX, maxZ - minZ) / maxCells);
  const w = Math.ceil((maxX - minX) / cell) + 1;
  const h = Math.ceil((maxZ - minZ) / cell) + 1;
  const dist = new Float32Array(w * h).fill(SHORE_MAX);
  const reach = Math.ceil(SHORE_MAX / cell) + 1;
  for (const e of edges) {
    const dx = e.bx - e.ax,
      dz = e.bz - e.az;
    const len2 = dx * dx + dz * dz;
    const i0 = Math.max(0, Math.floor((Math.min(e.ax, e.bx) - minX) / cell) - reach),
      i1 = Math.min(w - 1, Math.ceil((Math.max(e.ax, e.bx) - minX) / cell) + reach);
    const j0 = Math.max(0, Math.floor((Math.min(e.az, e.bz) - minZ) / cell) - reach),
      j1 = Math.min(h - 1, Math.ceil((Math.max(e.az, e.bz) - minZ) / cell) + reach);
    for (let j = j0; j <= j1; j++) {
      const cz = minZ + j * cell;
      for (let i = i0; i <= i1; i++) {
        const cx = minX + i * cell;
        const t = len2 > 1e-12 ? Math.max(0, Math.min(1, ((cx - e.ax) * dx + (cz - e.az) * dz) / len2)) : 0;
        const d = Math.hypot(cx - e.ax - dx * t, cz - e.az - dz * t);
        const k = j * w + i;
        if (d < dist[k]!) dist[k] = d;
      }
    }
  }
  return { minX, minZ, cell, w, h, dist };
}

/** Bilinear distance from the shore at (x, z), as the shader reads it. */
export function sampleShore(f: ShoreField, x: number, z: number): number {
  const gx = Math.min(f.w - 1, Math.max(0, (x - f.minX) / f.cell)),
    gz = Math.min(f.h - 1, Math.max(0, (z - f.minZ) / f.cell));
  const i = Math.min(f.w - 2, Math.floor(gx)),
    j = Math.min(f.h - 2, Math.floor(gz));
  const fx = gx - i,
    fz = gz - j;
  const at = (a: number, b: number) => f.dist[b * f.w + a]!;
  const top = at(i, j) * (1 - fx) + at(i + 1, j) * fx;
  const bottom = at(i, j + 1) * (1 - fx) + at(i + 1, j + 1) * fx;
  return top * (1 - fz) + bottom * fz;
}

/** The field as a texture (R = distance / SHORE_MAX), linear and clamped. */
export function shoreTexture(f: ShoreField): THREE.DataTexture {
  const data = new Uint8Array(f.w * f.h * 4);
  for (let i = 0; i < f.w * f.h; i++) {
    data[i * 4] = Math.round((f.dist[i]! / SHORE_MAX) * 255);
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

export interface ShoreNode {
  field: ShoreField;
  texture: THREE.DataTexture;
}

/** TSL: distance from the shore (render units, up to SHORE_MAX). */
export function shoreDist(s: ShoreNode) {
  const { minX, minZ, cell, w, h } = s.field;
  const fieldUv = positionWorld.xz.sub(vec2(minX, minZ)).div(cell).add(0.5).div(vec2(w, h));
  return texture(s.texture, fieldUv).r.mul(SHORE_MAX);
}
