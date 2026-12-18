import * as THREE from 'three/webgpu';
import { mix, mx_noise_float, normalGeometry, positionWorld, smoothstep, vec3 } from 'three/tsl';
import { type PbrMaps, colourDetail, groundSample } from './pbrRock';
import { GRASS_TILE } from './terrainMaterial';
import { OUTER, type VergeQuad } from './vergeStrips';
import { stripAcross } from './zoneStrip';

/**
 * Sunken lanes (?pbr=1): on some country stretches of the cart roads a low grassy bank rises just beyond the ditch,
 * so the road runs between banks like an old hollow way. Where the banks stand comes from a smooth field of world
 * position (`bankAmount`), so they swell and die away along the road instead of starting at quad edges.
 */

/** Across-road offsets (render units, from the road quad's edge) and the bank's height profile at each. */
export const BANK_OFFSETS = [OUTER - 0.4, OUTER + 0.4, OUTER + 1.2, OUTER + 2, OUTER + 2.9, OUTER + 3.9, OUTER + 5];
export const BANK_PROFILE = [0, 0.3, 0.75, 1, 0.8, 0.35, 0];
/** Height of a full bank (multiplies the profile). */
export const BANK_HEIGHT = 0.6;
const ALONG_STEP = 2;
/** Road quads whose long edge is shorter than this get no bank. */
const MIN_EDGE = 4;
/** Sunk this far below the ground at its edges, so the seams never show. */
const SINK = 0.3;

/** 0..1: how much bank stands at a render-space point (only some stretches of road get one). */
export function bankAmount(x: number, z: number): number {
  const f =
    0.5 +
    0.3 * Math.sin(x * 0.031 + 1.7 * Math.sin(z * 0.023)) +
    0.2 * Math.sin(z * 0.041 - 1.3 * Math.sin(x * 0.019 + 0.6));
  const t = Math.min(1, Math.max(0, (f - 0.62) / 0.18));
  return t * t * (3 - 2 * t);
}

/** Bank geometry beside the ditched (cart-road) edges of `quads`; `fadeAt` is 1 in the country, 0 in towns. */
export function buildBankGeometry(
  quads: readonly VergeQuad[],
  heightAt: (x: number, z: number) => number,
  fadeAt: (x: number, z: number) => number,
): THREE.BufferGeometry | undefined {
  const pos: number[] = [];
  const index: number[] = [];
  const cols = BANK_OFFSETS.length;
  for (const { loop, ditch } of quads) {
    if (!ditch || loop.length !== 4) continue;
    const side = stripAcross(loop);
    const cx = (loop[0]!.x + loop[1]!.x + loop[2]!.x + loop[3]!.x) / 4;
    const cz = (loop[0]!.z + loop[1]!.z + loop[2]!.z + loop[3]!.z) / 4;
    for (const s of [0, 1]) {
      const corners = loop.filter((_, i) => side[i] === s);
      if (corners.length !== 2) continue;
      const [a, b] = corners as [THREE.Vector3, THREE.Vector3];
      const dx = b.x - a.x,
        dz = b.z - a.z;
      const len = Math.hypot(dx, dz);
      // Short pieces are junctions and bends: a bank there would jut across the other road's verge.
      if (len < MIN_EDGE) continue;
      let nx = -dz / len,
        nz = dx / len;
      if (nx * ((a.x + b.x) / 2 - cx) + nz * ((a.z + b.z) / 2 - cz) < 0) {
        nx = -nx;
        nz = -nz;
      }
      const segs = Math.max(1, Math.ceil(len / ALONG_STEP));
      const amounts: number[] = [];
      for (let k = 0; k <= segs; k++) {
        const x = a.x + (dx * k) / segs + nx * BANK_OFFSETS[3]!,
          z = a.z + (dz * k) / segs + nz * BANK_OFFSETS[3]!;
        amounts.push(bankAmount(x, z) * fadeAt(x, z));
      }
      if (Math.max(...amounts) < 0.02) continue;
      const base = pos.length / 3;
      for (let k = 0; k <= segs; k++) {
        const ex = a.x + (dx * k) / segs,
          ez = a.z + (dz * k) / segs;
        BANK_OFFSETS.forEach((off, j) => {
          const x = ex + nx * off,
            z = ez + nz * off;
          // Sunk at rest; a full bank lifts its crest SINK + BANK_HEIGHT, so thin banks never float as flat strips.
          pos.push(x, heightAt(x, z) - SINK + BANK_PROFILE[j]! * (BANK_HEIGHT + SINK) * amounts[k]!, z);
        });
      }
      for (let k = 0; k < segs; k++)
        for (let j = 0; j + 1 < cols; j++) {
          const i0 = base + k * cols + j,
            i1 = i0 + 1,
            i2 = i0 + cols,
            i3 = i2 + 1;
          index.push(i0, i2, i1, i1, i2, i3);
        }
    }
  }
  if (!index.length) return undefined;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  // The ground material reads its slot texture at a coarse mip: any uv gives its average colour.
  g.setAttribute('uv', new THREE.Float32BufferAttribute(new Float32Array((pos.length / 3) * 2), 2));
  g.setIndex(index);
  g.computeVertexNormals();
  g.computeBoundingSphere();
  return g;
}

const BANK_GRASS = vec3(0.05, 0.085, 0.025);
const BANK_EARTH = vec3(0.09, 0.065, 0.04);

/** Rough meadow grass on the bank, worn to bare earth on its steeper, road-facing slope. */
export function createBankMaterial(meadow: PbrMaps): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({ roughness: 1, metalness: 0, side: THREE.DoubleSide });
  const p = positionWorld.xz;
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.045).add(2.1)).mul(0.5).add(0.5));
  const detail = colourDetail(meadow.basecolor, groundSample(meadow.basecolor, GRASS_TILE, layers));
  const tuft = mx_noise_float(p.mul(1.3).add(5.1)).mul(0.5).add(0.5);
  const bare = smoothstep(0.93, 0.8, normalGeometry.y).mul(tuft.mul(0.6).add(0.4));
  m.colorNode = mix(BANK_GRASS.mul(tuft.mul(0.5).add(0.75)), BANK_EARTH, bare).mul(mix(vec3(1), detail, 0.8));
  return m;
}
