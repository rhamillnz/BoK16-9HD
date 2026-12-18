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

/** Fans start at the road edge: the strip's part inside the road is covered by the road anyway. */
const FAN_OFFSETS = ACROSS_OFFSETS.filter((o) => o >= 0);
/** Angle step of a bend fan (radians), and the smallest gap worth filling. */
const FAN_STEP = 0.26;
const FAN_MIN = 0.05;

/** One long edge of a road quad with its outward normal. */
export interface VergeEdge {
  a: THREE.Vector3;
  b: THREE.Vector3;
  nx: number;
  nz: number;
  ditch: boolean;
}

export interface BendFan {
  x: number;
  z: number;
  /** Angles (radians, atan2(z, x)) the fan sweeps from and to, and the number of steps. */
  from: number;
  to: number;
  steps: number;
  ditch: boolean;
}

/**
 * The wedges to fill outside bends: where two edges from neighbouring quads share a corner and their strips splay
 * apart, i.e. the bisector of their normals, a little way out, lies beside neither edge. On the inside of a bend the
 * strips overlap instead, and get no fan.
 */
export function bendFans(edges: readonly VergeEdge[]): BendFan[] {
  const key = (v: THREE.Vector3) => `${Math.round(v.x * 100)}|${Math.round(v.z * 100)}`;
  const at = new Map<string, VergeEdge[]>();
  for (const e of edges)
    for (const v of [e.a, e.b]) {
      const k = key(v);
      const list = at.get(k);
      if (list) list.push(e);
      else at.set(k, [e]);
    }
  const beside = (e: VergeEdge, x: number, z: number) => {
    const dx = e.b.x - e.a.x,
      dz = e.b.z - e.a.z;
    const t = ((x - e.a.x) * dx + (z - e.a.z) * dz) / (dx * dx + dz * dz);
    return t > 0 && t < 1;
  };
  const out: BendFan[] = [];
  for (const list of at.values()) {
    if (list.length !== 2) continue;
    const [e, f] = list as [VergeEdge, VergeEdge];
    const p = key(e.a) === key(f.a) || key(e.a) === key(f.b) ? e.a : e.b;
    let from = Math.atan2(e.nz, e.nx);
    let to = Math.atan2(f.nz, f.nx);
    let sweep = to - from;
    while (sweep > Math.PI) sweep -= Math.PI * 2;
    while (sweep < -Math.PI) sweep += Math.PI * 2;
    if (Math.abs(sweep) < FAN_MIN || Math.abs(sweep) > Math.PI * 0.75) continue;
    to = from + sweep;
    const mid = from + sweep / 2;
    const qx = p.x + Math.cos(mid) * 2,
      qz = p.z + Math.sin(mid) * 2;
    if (beside(e, qx, qz) || beside(f, qx, qz)) continue;
    if (sweep < 0) [from, to] = [to, from];
    out.push({
      x: p.x,
      z: p.z,
      from,
      to,
      steps: Math.max(1, Math.ceil(Math.abs(sweep) / FAN_STEP)),
      ditch: e.ditch && f.ditch,
    });
  }
  return out;
}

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
  const edges: VergeEdge[] = [];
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
      edges.push({ a, b, nx, nz, ditch });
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
  // Outside a bend the two quads' strips splay apart: fill the wedge with a fan around their shared corner.
  for (const fan of bendFans(edges)) {
    const cols = FAN_OFFSETS.length;
    const base = pos.length / 3;
    for (let k = 0; k <= fan.steps; k++) {
      const ang = fan.from + ((fan.to - fan.from) * k) / fan.steps;
      const dx = Math.cos(ang),
        dz = Math.sin(ang);
      for (const off of FAN_OFFSETS) {
        const x = fan.x + dx * off,
          z = fan.z + dz * off;
        pos.push(x, heightAt(x, z) + LIFT, z);
        dist.push(off);
        fade.push(fadeAt(x, z));
        ditches.push(fan.ditch ? 1 : 0);
      }
    }
    for (let k = 0; k < fan.steps; k++)
      for (let j = 0; j + 1 < cols; j++) {
        const i0 = base + k * cols + j,
          i1 = i0 + 1,
          i2 = i0 + cols,
          i3 = i2 + 1;
        index.push(i0, i2, i1, i1, i2, i3);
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
