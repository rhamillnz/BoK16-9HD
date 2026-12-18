import * as THREE from 'three/webgpu';
import { attribute, float, mix, mx_noise_float, positionWorld, smoothstep, vec3 } from 'three/tsl';
import { hash2 } from './grassMath';
import { type PbrMaps, colourDetail, groundSample } from './pbrRock';

/**
 * River banks (?pbr=1): the outline of the zone's river faces, and along it a wet, dark band of mud fading into the
 * bank, clumps of reeds standing at the water's edge and a few stones. Pure geometry here (tested); the band's
 * material is the only GPU part.
 */

export interface RiverEdge {
  ax: number;
  az: number;
  bx: number;
  bz: number;
  /** Water level along the edge. */
  y: number;
  /** Outward normal (away from the water). */
  nx: number;
  nz: number;
}

/** Edges used by exactly one river triangle (render-space x,y,z triples): the shore, with normals pointing inland. */
export function riverOutline(triangles: ArrayLike<number>): RiverEdge[] {
  const key = (i: number) => `${Math.round(triangles[i]! * 50)}|${Math.round(triangles[i + 2]! * 50)}`;
  const count = new Map<string, number>();
  const edgeKey = (i: number, j: number) => {
    const a = key(i),
      b = key(j);
    return a < b ? `${a}/${b}` : `${b}/${a}`;
  };
  for (let t = 0; t + 8 < triangles.length; t += 9)
    for (const [i, j] of [
      [t, t + 3],
      [t + 3, t + 6],
      [t + 6, t],
    ] as const) {
      const k = edgeKey(i, j);
      count.set(k, (count.get(k) ?? 0) + 1);
    }
  const out: RiverEdge[] = [];
  for (let t = 0; t + 8 < triangles.length; t += 9) {
    const cx = (triangles[t]! + triangles[t + 3]! + triangles[t + 6]!) / 3;
    const cz = (triangles[t + 2]! + triangles[t + 5]! + triangles[t + 8]!) / 3;
    for (const [i, j] of [
      [t, t + 3],
      [t + 3, t + 6],
      [t + 6, t],
    ] as const) {
      if (count.get(edgeKey(i, j)) !== 1) continue;
      const ax = triangles[i]!,
        az = triangles[i + 2]!,
        bx = triangles[j]!,
        bz = triangles[j + 2]!;
      const len = Math.hypot(bx - ax, bz - az);
      if (len < 1e-3) continue;
      let nx = -(bz - az) / len,
        nz = (bx - ax) / len;
      if (nx * ((ax + bx) / 2 - cx) + nz * ((az + bz) / 2 - cz) < 0) {
        nx = -nx;
        nz = -nz;
      }
      out.push({ ax, az, bx, bz, y: (triangles[i + 1]! + triangles[j + 1]!) / 2, nx, nz });
    }
  }
  return out;
}

/** Across-shore offsets of the wet band (render units, negative over the water) and its overlap past edge ends. */
export const BAND_OFFSETS = [-0.4, 0, 0.5, 1, 1.6, 2.3, 3.1];
const BAND_OVERLAP = 0.4;
const BAND_STEP = 1.5;
const LIFT = 0.03;

/** The wet band: a strip over each shore edge, draped on `heightAt` (never below the water), carrying `shoreDist`. */
export function buildRiverBandGeometry(
  edges: readonly RiverEdge[],
  heightAt: (x: number, z: number) => number,
): THREE.BufferGeometry | undefined {
  const pos: number[] = [];
  const dist: number[] = [];
  const index: number[] = [];
  const cols = BAND_OFFSETS.length;
  for (const e of edges) {
    const len = Math.hypot(e.bx - e.ax, e.bz - e.az);
    const tx = (e.bx - e.ax) / len,
      tz = (e.bz - e.az) / len;
    const total = len + BAND_OVERLAP * 2;
    const segs = Math.max(1, Math.ceil(total / BAND_STEP));
    const base = pos.length / 3;
    for (let k = 0; k <= segs; k++) {
      const s = -BAND_OVERLAP + (total * k) / segs;
      for (const off of BAND_OFFSETS) {
        const x = e.ax + tx * s + e.nx * off,
          z = e.az + tz * s + e.nz * off;
        pos.push(x, Math.max(heightAt(x, z), e.y) + LIFT, z);
        dist.push(off);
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
  if (!index.length) return undefined;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('shoreDist', new THREE.Float32BufferAttribute(dist, 1));
  g.setIndex(index);
  g.computeVertexNormals();
  g.computeBoundingSphere();
  return g;
}

/** A spot along the shore: position (on the ground), across-shore offset and the edge's outward normal. */
export interface ShoreSpot {
  x: number;
  z: number;
  off: number;
  nx: number;
  nz: number;
  /** Stable random in [0, 1) for size and turn. */
  r: number;
}

/**
 * Spots spaced `step` along the shore, kept where a slow clump field (so reeds stand in beds, with open shore between)
 * exceeds `1 - keep`, at offsets from `offMin` to `offMax` across the shore.
 */
export function shoreSpots(
  edges: readonly RiverEdge[],
  step: number,
  keep: number,
  offMin: number,
  offMax: number,
  seed: number,
  clump = 9,
): ShoreSpot[] {
  const out: ShoreSpot[] = [];
  edges.forEach((e, ei) => {
    const len = Math.hypot(e.bx - e.ax, e.bz - e.az);
    const n = Math.max(1, Math.floor(len / step));
    for (let k = 0; k < n; k++) {
      const t = (k + 0.5) / n;
      const x0 = e.ax + (e.bx - e.ax) * t,
        z0 = e.az + (e.bz - e.az) * t;
      const bed =
        0.5 +
        0.5 * Math.sin(x0 / clump + seed * 1.3 + 2 * Math.sin(z0 / (clump * 1.7))) * Math.sin(z0 / clump - seed * 0.7);
      const h = hash2(ei * 131 + k, seed, 41);
      if (bed * 0.6 + h * 0.4 < 1 - keep) continue;
      const off = offMin + (offMax - offMin) * hash2(ei * 131 + k, seed, 42);
      out.push({ x: x0 + e.nx * off, z: z0 + e.nz * off, off, nx: e.nx, nz: e.nz, r: hash2(ei * 131 + k, seed, 43) });
    }
  });
  return out;
}

/** Reed tint (multiplies the tuft gradient): deep green to olive, darker than the ledge grass. */
export function reedTint(r: number, out = new THREE.Color()): THREE.Color {
  return out.setRGB(0.5 + 0.15 * r, 0.62 + 0.1 * r, 0.42);
}

/** Reed clumps: tall narrow tufts, leaning a little out over the water. */
export function reedMatrices(spots: readonly ShoreSpot[], heightAt: (x: number, z: number) => number): THREE.Matrix4[] {
  const up = new THREE.Vector3(0, 1, 0);
  return spots.map((s) => {
    const q = new THREE.Quaternion()
      .setFromAxisAngle(up, s.r * Math.PI * 2)
      .premultiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(-s.nz, 0, s.nx), 0.12));
    const w = 0.7 + s.r * 0.35;
    return new THREE.Matrix4().compose(
      new THREE.Vector3(s.x, heightAt(s.x, s.z) - 0.05, s.z),
      q,
      new THREE.Vector3(w, 2.6 + s.r * 1.2, w),
    );
  });
}

const MUD_WET = vec3(0.045, 0.04, 0.03);

/** Dark wet mud at the water's edge fading out into the bank, glossy where it is wettest. */
export function createRiverBandMaterial(mud: PbrMaps): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({ metalness: 0, transparent: true, side: THREE.DoubleSide });
  const p = positionWorld.xz;
  const d = attribute('shoreDist', 'float').add(mx_noise_float(p.mul(0.5)).mul(0.45));
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.05).add(7.3)).mul(0.5).add(0.5));
  const detail = colourDetail(mud.basecolor, groundSample(mud.basecolor, 3, layers));
  const wet = float(1).sub(smoothstep(0.1, 1.4, d));
  m.colorNode = mix(MUD_WET.mul(2.2), MUD_WET, wet).mul(detail);
  m.roughnessNode = mix(float(0.95), float(0.3), wet);
  m.opacityNode = float(1)
    .sub(smoothstep(1.1, 3, d))
    .mul(smoothstep(-0.4, -0.05, d))
    .mul(0.92);
  m.depthWrite = false;
  return m;
}
