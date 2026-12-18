import * as THREE from 'three/webgpu';
import { Fn, abs, attribute, float, max, mix, mx_noise_float, positionWorld, smoothstep, vec3 } from 'three/tsl';
import { bumpedNormal } from './bump';
import { type PbrMaps, colourDetail, groundSample } from './pbrRock';
import { GRASS_TILE } from './terrainMaterial';
import { stripAcross } from './zoneStrip';

/**
 * Verges and ditches along the cart roads (?pbr=1): a strip draped over the ground beside each long edge of every
 * road quad, from a little inside the road's soft edge out to OUTER. The strip carries `vergeDist` (distance out
 * from the road quad's edge, render units) and `vergeFade` (0 in towns, whose streets have no ditches), and is drawn
 * as a decal before the roads, so a road always covers its neighbour's verge.
 */
export const INNER = -1.2;
export const OUTER = 4.8;
export const DITCH_CENTRE = 2.9;
export const DITCH_HALF_WIDTH = 1.3;
/** Spacing of the strip's vertices (render units), so it follows the ground. */
const ALONG_STEP = 2.5;
const ACROSS_OFFSETS = [INNER, -0.4, 0.4, 1.2, 1.7, 2.3, 2.9, 3.5, 4.1, OUTER];
/** Height above the ground: below the road decals, above the grass ground. */
const LIFT = 0.035;

export interface VergeQuad {
  /** The road quad's corners, render units. */
  loop: readonly THREE.Vector3[];
  /** Cart roads have ditches; footpaths only a verge. */
  ditch: boolean;
}

/** Indexed geometry for the verges of `quads`, draped with `heightAt`; `fadeAt` is 1 in the country, 0 in towns. */
export function buildVergeGeometry(
  quads: readonly VergeQuad[],
  heightAt: (x: number, z: number) => number,
  fadeAt: (x: number, z: number) => number,
): THREE.BufferGeometry | undefined {
  const pos: number[] = [];
  const dist: number[] = [];
  const fade: number[] = [];
  const ditches: number[] = [];
  const index: number[] = [];
  for (const { loop, ditch } of quads) {
    if (loop.length !== 4) continue;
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
      if (len < 1e-3) continue;
      let nx = -dz / len,
        nz = dx / len;
      if (nx * ((a.x + b.x) / 2 - cx) + nz * ((a.z + b.z) / 2 - cz) < 0) {
        nx = -nx;
        nz = -nz;
      }
      const segs = Math.max(1, Math.ceil(len / ALONG_STEP));
      const base = pos.length / 3;
      const cols = ACROSS_OFFSETS.length;
      for (let k = 0; k <= segs; k++) {
        const t = k / segs;
        const ex = a.x + dx * t,
          ez = a.z + dz * t;
        for (const off of ACROSS_OFFSETS) {
          const x = ex + nx * off,
            z = ez + nz * off;
          pos.push(x, heightAt(x, z) + LIFT, z);
          dist.push(off);
          fade.push(fadeAt(x, z));
          ditches.push(ditch ? 1 : 0);
        }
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
  g.setAttribute('vergeDist', new THREE.Float32BufferAttribute(dist, 1));
  g.setAttribute('vergeFade', new THREE.Float32BufferAttribute(fade, 1));
  g.setAttribute('vergeDitch', new THREE.Float32BufferAttribute(ditches, 1));
  g.setIndex(index);
  g.computeVertexNormals();
  g.computeBoundingSphere();
  return g;
}

const VERGE_GRASS = vec3(0.12, 0.115, 0.045);
const DITCH_GREEN = vec3(0.035, 0.075, 0.02);
const DITCH_MUD = vec3(0.06, 0.05, 0.035);
const DITCH_DEPTH = 0.5;

/** Rough, straw-coloured verge next to the road, then a damp, dark ditch with breaks (driveways, culverts). */
export function createVergeMaterial(meadow: PbrMaps): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({
    roughness: 1,
    metalness: 0,
    transparent: true,
    side: THREE.DoubleSide,
  });
  const p = positionWorld.xz;
  const d = attribute('vergeDist', 'float').add(mx_noise_float(p.mul(0.3)).mul(0.35));
  const fade = attribute('vergeFade', 'float');
  const verge = float(1).sub(smoothstep(1.0, 1.9, d));
  const breaks = smoothstep(0.28, 0.42, mx_noise_float(p.mul(0.04).add(12.5)).mul(0.5).add(0.5));
  // A rounded profile (1 at the bottom), broken in places for gateways and culverts.
  const across = float(1).sub(smoothstep(0, DITCH_HALF_WIDTH, abs(d.sub(DITCH_CENTRE))));
  const ditch = across.mul(breaks).mul(attribute('vergeDitch', 'float'));
  const tuft = mx_noise_float(p.mul(1.3).add(5.1)).mul(0.5).add(0.5);
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.045).add(2.1)).mul(0.5).add(0.5));
  const detail = colourDetail(meadow.basecolor, groundSample(meadow.basecolor, GRASS_TILE, layers));

  material.colorNode = Fn(() => {
    const vergeColour = VERGE_GRASS.mul(float(0.7).add(tuft.mul(0.6)));
    const wet = mix(DITCH_GREEN, DITCH_MUD, smoothstep(0.55, 0.95, ditch).mul(tuft.mul(0.5).add(0.5)));
    return mix(vergeColour, wet, smoothstep(0.05, 0.5, ditch)).mul(mix(vec3(1), detail, 0.8));
  })();
  material.opacityNode = max(verge.mul(0.5), smoothstep(0.0, 0.45, ditch).mul(0.85))
    .mul(fade)
    .mul(smoothstep(-1.2, -0.6, d));
  material.normalNode = bumpedNormal(
    ditch.mul(-DITCH_DEPTH).add(groundSample(meadow.height, GRASS_TILE, layers).r.mul(0.04)),
  );
  material.roughnessNode = mix(float(1), float(0.5), smoothstep(0.6, 1, ditch));
  material.depthWrite = false;
  return material;
}
