import * as THREE from 'three/webgpu';
import { attribute, float, mix, mx_noise_float, positionWorld, smoothstep, vec3 } from 'three/tsl';
import { type PbrMaps, colourDetail, groundSample } from './pbrRock';

/**
 * The ground under the trees (the new look): a ragged patch of shade, leaf litter and bare soil round each trunk,
 * darkest at the foot, so trees stand in the meadow instead of on it. One draped grid per tree in a single mesh per
 * zone; each vertex carries its offset from the trunk in units of the patch radius, so the shader fades by distance.
 */

/** Patch radius (render units) for a tree at scale 1, and the grid it is drawn on. */
export const LITTER_RADIUS = 3.6;
const LITTER_CELLS = 6;
const LITTER_LIFT = 0.025;

/** Trees and groves get litter; bushes and ferns do not. */
export function hasLitter(name: string): boolean {
  return /^(tree\d|grove)/.test(name);
}

/** Trunk positions (x, z) and patch radii from placement matrices (radius grows with the placement's scale). */
export function litterSpots(placements: readonly THREE.Matrix4[]): { x: number; z: number; r: number }[] {
  return placements.map((m) => {
    const e = m.elements;
    const s = Math.hypot(e[0]!, e[1]!, e[2]!);
    return { x: e[12]!, z: e[14]!, r: LITTER_RADIUS * Math.max(0.6, Math.min(2, s)) };
  });
}

export function buildLitterGeometry(
  spots: readonly { x: number; z: number; r: number }[],
  heightAt: (x: number, z: number) => number,
): THREE.BufferGeometry | undefined {
  if (!spots.length) return undefined;
  const n = LITTER_CELLS;
  const pos = new Float32Array(spots.length * (n + 1) ** 2 * 3);
  const rel = new Float32Array(spots.length * (n + 1) ** 2 * 2);
  const index: number[] = [];
  let v = 0;
  for (const s of spots) {
    const base = v;
    for (let j = 0; j <= n; j++)
      for (let i = 0; i <= n; i++) {
        const u = (i / n) * 2 - 1,
          w = (j / n) * 2 - 1;
        const x = s.x + u * s.r,
          z = s.z + w * s.r;
        pos.set([x, heightAt(x, z) + LITTER_LIFT, z], v * 3);
        rel.set([u, w], v * 2);
        v++;
      }
    for (let j = 0; j < n; j++)
      for (let i = 0; i < n; i++) {
        const a = base + j * (n + 1) + i;
        index.push(a, a + n + 1, a + 1, a + 1, a + n + 1, a + n + 2);
      }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('litterRel', new THREE.BufferAttribute(rel, 2));
  const up = new Float32Array(pos.length);
  for (let k = 1; k < up.length; k += 3) up[k] = 1;
  g.setAttribute('normal', new THREE.BufferAttribute(up, 3));
  g.setIndex(index);
  return g;
}

/** Leaf litter and damp soil (linear). */
const LITTER = vec3(0.12, 0.085, 0.045);

export function createLitterMaterial(soil: PbrMaps): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({ metalness: 0, roughness: 0.95, transparent: true });
  const p = positionWorld.xz;
  const d = attribute<'vec2'>('litterRel', 'vec2')
    .length()
    .add(mx_noise_float(p.mul(0.9)).mul(0.22))
    .add(mx_noise_float(p.mul(2.6).add(4.1)).mul(0.08));
  const litter = float(1).sub(smoothstep(0.25, 0.95, d));
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.06).add(2.9)).mul(0.5).add(0.5));
  const detail = colourDetail(soil.basecolor, groundSample(soil.basecolor, 2.5, layers));
  // Darkest at the trunk, where the canopy shuts out most of the sky.
  const shade = float(0.7).add(smoothstep(0.05, 0.5, d).mul(0.3));
  m.colorNode = mix(LITTER.mul(1.3), LITTER, litter).mul(detail).mul(shade);
  m.opacityNode = litter.mul(0.8);
  m.depthWrite = false;
  m.polygonOffset = true;
  m.polygonOffsetFactor = -2;
  m.polygonOffsetUnits = -2;
  return m;
}
