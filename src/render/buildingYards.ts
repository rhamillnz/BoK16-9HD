import * as THREE from 'three/webgpu';
import { attribute, float, length, max, min, mix, mx_noise_float, positionWorld, smoothstep, vec3 } from 'three/tsl';
import { type PbrMaps, colourDetail, groundSample } from './pbrRock';

/**
 * Trodden yards round the town buildings (the new look): bare earth at the walls where feet, carts and dripping eaves
 * wear the grass away, breaking up into patches a couple of units out, with a little contact shadow at the foot.
 * One draped grid mesh per zone; each vertex carries its building's local coordinates and half size, so the shader
 * measures the exact distance to the footprint rectangle.
 */

/** A building's footprint in render units: centre, yaw (cos, sin) and half extents along its own axes. */
export interface Footprint {
  cx: number;
  cz: number;
  cos: number;
  sin: number;
  hx: number;
  hz: number;
}

/** How far past the walls the yard mesh reaches (render units); the worn earth fades out well inside it. */
export const YARD_MARGIN = 4.2;
const YARD_STEP = 0.8;
const YARD_LIFT = 0.03;

/**
 * Footprints of a placed model: its bounding box (in the model's own frame, as `Box3.setFromObject` gives it) under
 * each placement matrix, flattened onto the ground. Placements may turn about the vertical and scale.
 */
export function placedFootprints(box: THREE.Box3, placements: readonly THREE.Matrix4[]): Footprint[] {
  if (box.isEmpty()) return [];
  const centre = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const c = new THREE.Vector3();
  const ax = new THREE.Vector3();
  const az = new THREE.Vector3();
  return placements.map((m) => {
    c.copy(centre).applyMatrix4(m);
    ax.set(1, 0, 0).transformDirection(m);
    az.set(0, 0, 1).transformDirection(m);
    const e = m.elements;
    const sx = Math.hypot(e[0]!, e[1]!, e[2]!),
      sz = Math.hypot(e[8]!, e[9]!, e[10]!);
    const len = Math.hypot(ax.x, ax.z) || 1;
    return { cx: c.x, cz: c.z, cos: ax.x / len, sin: ax.z / len, hx: (size.x * sx) / 2, hz: (size.z * sz) / 2 };
  });
}

/** Render position of a point given in a footprint's local frame. */
export function footprintToWorld(f: Footprint, u: number, v: number): [number, number] {
  return [f.cx + u * f.cos - v * f.sin, f.cz + u * f.sin + v * f.cos];
}

/** Signed distance from a footprint's rectangle (negative inside), in its local frame. */
export function footprintDistance(f: Footprint, u: number, v: number): number {
  const qx = Math.abs(u) - f.hx,
    qz = Math.abs(v) - f.hz;
  return Math.hypot(Math.max(qx, 0), Math.max(qz, 0)) + Math.min(Math.max(qx, qz), 0);
}

export function buildYardGeometry(
  prints: readonly Footprint[],
  heightAt: (x: number, z: number) => number,
): THREE.BufferGeometry | undefined {
  if (!prints.length) return undefined;
  const pos: number[] = [];
  const local: number[] = [];
  const half: number[] = [];
  const index: number[] = [];
  for (const f of prints) {
    const ex = f.hx + YARD_MARGIN,
      ez = f.hz + YARD_MARGIN;
    const nx = Math.max(2, Math.ceil((2 * ex) / YARD_STEP)),
      nz = Math.max(2, Math.ceil((2 * ez) / YARD_STEP));
    const base = pos.length / 3;
    for (let j = 0; j <= nz; j++) {
      for (let i = 0; i <= nx; i++) {
        const u = -ex + (2 * ex * i) / nx,
          v = -ez + (2 * ez * j) / nz;
        const [x, z] = footprintToWorld(f, u, v);
        pos.push(x, heightAt(x, z) + YARD_LIFT, z);
        local.push(u, v);
        half.push(f.hx, f.hz);
      }
    }
    for (let j = 0; j < nz; j++) {
      for (let i = 0; i < nx; i++) {
        const a = base + j * (nx + 1) + i;
        index.push(a, a + nx + 1, a + 1, a + 1, a + nx + 1, a + nx + 2);
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('yardLocal', new THREE.Float32BufferAttribute(local, 2));
  g.setAttribute('yardHalf', new THREE.Float32BufferAttribute(half, 2));
  const up = new Float32Array(pos.length);
  for (let k = 1; k < up.length; k += 3) up[k] = 1;
  g.setAttribute('normal', new THREE.BufferAttribute(up, 3));
  g.setIndex(index);
  return g;
}

/** Trodden earth (linear): a dusty brown a little darker than the cart roads. */
const YARD_SOIL = vec3(0.13, 0.11, 0.085);

export function createYardMaterial(dirt: PbrMaps): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({ metalness: 0, roughness: 0.95, transparent: true });
  const p = positionWorld.xz;
  const q = attribute<'vec2'>('yardLocal', 'vec2').abs().sub(attribute<'vec2'>('yardHalf', 'vec2'));
  const raw = length(max(q, 0)).add(min(max(q.x, q.y), 0));
  // Ragged, not a ruled offset of the walls: a slow swell plus finer wobble.
  const d = raw.add(mx_noise_float(p.mul(0.25).add(3.3)).mul(1.0)).add(mx_noise_float(p.mul(0.9)).mul(0.35));
  const bare = float(1).sub(smoothstep(0.1, 1.2, d));
  const patchy = float(1)
    .sub(smoothstep(0.8, 2.6, d))
    .mul(smoothstep(0.45, 0.7, mx_noise_float(p.mul(0.7).add(11.1)).mul(0.5).add(0.5)));
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.05).add(5.1)).mul(0.5).add(0.5));
  const detail = colourDetail(dirt.basecolor, groundSample(dirt.basecolor, 3, layers));
  // Contact shadow: the wall shuts out part of the sky right at its foot.
  const shade = float(0.72).add(smoothstep(0, 1.2, raw).mul(0.28));
  m.colorNode = mix(YARD_SOIL.mul(1.15), YARD_SOIL, bare).mul(detail).mul(shade);
  m.opacityNode = max(bare.mul(0.9), patchy.mul(0.75));
  m.depthWrite = false;
  m.polygonOffset = true;
  m.polygonOffsetFactor = -2;
  m.polygonOffsetUnits = -2;
  return m;
}
