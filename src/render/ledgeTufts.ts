import * as THREE from 'three/webgpu';
import {
  Fn,
  float,
  hash,
  instanceIndex,
  mix,
  positionGeometry,
  positionLocal,
  sin,
  time,
  transformNormalToView,
  vec3,
  vertexStage,
} from 'three/tsl';
import { snowCover } from './seasonUniforms';
import { hash2 } from './grassMath';
import { type ScatterPlacement, footGrid, rng } from './scatter';

/**
 * Grass tufts on cliff ledges and tops (?pbr=1): clumps in patches on upward faces of the hills, and longer tufts
 * along the rims that lean out and hang over the edge. Placement is pure (tested); the mesh is one blade clump,
 * instanced, with a TSL wind sway.
 */

/** Placement names: tufts on ledges and tops, and the hanging tufts along the rims. */
export const LEDGE_TUFT = 'ledge_tuft';
export const RIM_TUFT = 'rim_tuft';

export interface TuftOptions {
  seed: number;
  /** Tufts per square unit at a patch centre (patches thin them out between). */
  density: number;
  /** Upward faces only: normal.y at least this. */
  minNormalY: number;
  /** Size (units) of the patch noise, and the share of tufts kept where the patch field is zero. */
  patchSize: number;
  patchFloor: number;
  /** Ledges at least this far above the hill's foot (the plains have their own grass). */
  minAboveFoot: number;
  /** Rims: an edge of a steep face (normal.y at most `rimFaceMaxNormalY`) whose two ends both belong to an upward
   * face (normal.y at least `rimTopMinNormalY`); tufts every `rimSpacing` units along it. */
  rimFaceMaxNormalY: number;
  rimTopMinNormalY: number;
  rimSpacing: number;
  /** Share of rim tufts kept outside patches (rims are mostly overgrown). */
  rimFloor: number;
  /** Uniform scale range for ledge tufts and rim tufts; rim tufts lean out by `rimLean` radians. */
  scale: [number, number];
  rimScale: [number, number];
  rimLean: [number, number];
  /** Cap on one call's placements (one streamed cell). */
  maxTufts: number;
}

export const DEFAULT_TUFTS: Omit<TuftOptions, 'seed'> = {
  density: 1.6,
  minNormalY: 0.84,
  patchSize: 9,
  patchFloor: 0.08,
  minAboveFoot: 0.6,
  rimFaceMaxNormalY: 0.55,
  rimTopMinNormalY: 0.75,
  rimSpacing: 0.35,
  rimFloor: 0.55,
  scale: [1.1, 2.1],
  rimScale: [1.4, 2.4],
  rimLean: [0.6, 1.25],
  maxTufts: 20000,
};

/** Smooth value noise in [0, 1] (bilinear over hashed lattice points, smoothstep-faded). */
export function patchField(x: number, z: number, size: number, seed: number): number {
  const fx = x / size;
  const fz = z / size;
  const ix = Math.floor(fx);
  const iz = Math.floor(fz);
  const tx = fx - ix;
  const tz = fz - iz;
  const sx = tx * tx * (3 - 2 * tx);
  const sz = tz * tz * (3 - 2 * tz);
  const h = (i: number, j: number) => hash2(ix + i, iz + j, seed);
  const top = h(0, 0) + (h(1, 0) - h(0, 0)) * sx;
  const bottom = h(0, 1) + (h(1, 1) - h(0, 1)) * sx;
  return top + (bottom - top) * sz;
}

/** Keep chance from the patch field: none below 0.45, all above 0.7, `floor` at least. */
function patchKeep(f: number, floor: number): number {
  const t = Math.min(1, Math.max(0, (f - 0.45) / 0.25));
  return floor + (1 - floor) * t * t * (3 - 2 * t);
}

/** What placement needs from the whole hill mesh: each hill's foot, and the vertices of upward faces (rims). */
export interface TuftContext {
  foot: (x: number, z: number, y: number) => number;
  topVertices: ReadonlySet<string>;
}

export function tuftContext(triangles: ArrayLike<number>, opts: Pick<TuftOptions, 'rimTopMinNormalY'>): TuftContext {
  const topVertices = new Set<string>();
  const n = new THREE.Vector3();
  const e1 = new THREE.Vector3();
  const e2 = new THREE.Vector3();
  for (let i = 0; i + 9 <= triangles.length; i += 9) {
    e1.set(
      triangles[i + 3]! - triangles[i]!,
      triangles[i + 4]! - triangles[i + 1]!,
      triangles[i + 5]! - triangles[i + 2]!,
    );
    e2.set(
      triangles[i + 6]! - triangles[i]!,
      triangles[i + 7]! - triangles[i + 1]!,
      triangles[i + 8]! - triangles[i + 2]!,
    );
    n.crossVectors(e1, e2);
    const len = n.length();
    if (len < 2e-6 || n.y / len < opts.rimTopMinNormalY) continue;
    for (let k = 0; k < 9; k += 3)
      topVertices.add(vertexKey(triangles[i + k]!, triangles[i + k + 1]!, triangles[i + k + 2]!));
  }
  // Coarse grid, as for pines: a big top may be tens of units from its hill's lowest vertex.
  return { foot: footGrid(triangles, 32), topVertices };
}

const vertexKey = (x: number, y: number, z: number) =>
  `${Math.round(x * 20)},${Math.round(y * 20)},${Math.round(z * 20)}`;

/**
 * Tuft placements over counter-clockwise triangles (render space, 9 numbers each, as in scatterOnTriangles):
 * `LEDGE_TUFT` on upward faces in patches, `RIM_TUFT` along the top edges of steep faces, leaning outward.
 */
export function ledgeTufts(
  triangles: ArrayLike<number>,
  opts: TuftOptions,
  ctx: TuftContext = tuftContext(triangles, opts),
  subset?: readonly number[],
): ScatterPlacement[] {
  const rand = rng(opts.seed);
  const { foot, topVertices } = ctx;
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const c = new THREE.Vector3();
  const n = new THREE.Vector3();
  const e = new THREE.Vector3();
  const p = new THREE.Vector3();
  const up = new THREE.Vector3(0, 1, 0);
  const q = new THREE.Quaternion();
  const tilt = new THREE.Quaternion();
  const s3 = new THREE.Vector3();
  const load = (t: number) => {
    const i = t * 9;
    a.set(triangles[i]!, triangles[i + 1]!, triangles[i + 2]!);
    b.set(triangles[i + 3]!, triangles[i + 4]!, triangles[i + 5]!);
    c.set(triangles[i + 6]!, triangles[i + 7]!, triangles[i + 8]!);
    n.subVectors(b, a).cross(e.subVectors(c, a));
    const len = n.length();
    n.divideScalar(len || 1);
    return len / 2;
  };

  const out: ScatterPlacement[] = [];
  const push = (name: string, scale: number, lean?: { dir: THREE.Vector3; angle: number }) => {
    if (out.length >= opts.maxTufts) return;
    q.setFromAxisAngle(up, rand() * Math.PI * 2);
    if (lean) {
      // Tilt about the horizontal axis along the rim, so the tuft falls outward over the edge.
      const axis = new THREE.Vector3().crossVectors(up, lean.dir).normalize();
      tilt.setFromAxisAngle(axis, lean.angle);
      q.premultiply(tilt);
    }
    out.push({ name, matrix: new THREE.Matrix4().compose(p.clone(), q, s3.setScalar(scale)) });
  };

  const count = Math.floor(triangles.length / 9);
  const list = subset ?? Array.from({ length: count }, (_, i) => i);
  for (const t of list) {
    const area = load(t);
    if (area < 1e-6) continue;
    const cy = (a.y + b.y + c.y) / 3;
    const cx = (a.x + b.x + c.x) / 3;
    const cz = (a.z + b.z + c.z) / 3;

    if (n.y >= opts.minNormalY && cy - foot(cx, cz, cy) >= opts.minAboveFoot) {
      const expected = area * opts.density;
      const k = Math.floor(expected) + (rand() < expected - Math.floor(expected) ? 1 : 0);
      for (let i = 0; i < k; i++) {
        let u = rand();
        let v = rand();
        if (u + v > 1) {
          u = 1 - u;
          v = 1 - v;
        }
        p.copy(a).addScaledVector(e.subVectors(b, a), u).addScaledVector(e.subVectors(c, a), v);
        if (rand() > patchKeep(patchField(p.x, p.z, opts.patchSize, opts.seed), opts.patchFloor)) continue;
        const [lo, hi] = opts.scale;
        push(LEDGE_TUFT, lo + rand() * (hi - lo));
      }
    }

    if (n.y <= opts.rimFaceMaxNormalY && n.y > -0.2) {
      const out2 = new THREE.Vector3(n.x, 0, n.z);
      if (out2.lengthSq() < 1e-6) continue;
      out2.normalize();
      const verts = [a.clone(), b.clone(), c.clone()];
      for (let k = 0; k < 3; k++) {
        const v0 = verts[k]!;
        const v1 = verts[(k + 1) % 3]!;
        if (!topVertices.has(vertexKey(v0.x, v0.y, v0.z)) || !topVertices.has(vertexKey(v1.x, v1.y, v1.z))) continue;
        // A rim runs level along the top of the face: the edge is near-horizontal and the third corner lies below it.
        const v2 = verts[(k + 2) % 3]!;
        if (Math.abs(v0.y - v1.y) > 0.35 * Math.hypot(v0.x - v1.x, v0.z - v1.z)) continue;
        if (v2.y > Math.min(v0.y, v1.y) - 0.3) continue;
        if (Math.min(v0.y, v1.y) - foot(v0.x, v0.z, Math.min(v0.y, v1.y)) < opts.minAboveFoot) continue;
        const len = v0.distanceTo(v1);
        const steps = Math.floor(len / opts.rimSpacing);
        for (let s = 0; s < steps; s++) {
          const f = (s + rand()) / Math.max(1, steps);
          p.lerpVectors(v0, v1, f).addScaledVector(out2, -0.05);
          if (rand() > patchKeep(patchField(p.x, p.z, opts.patchSize, opts.seed), opts.rimFloor)) continue;
          const [lo, hi] = opts.rimScale;
          const [l0, l1] = opts.rimLean;
          push(RIM_TUFT, lo + rand() * (hi - lo), { dir: out2, angle: l0 + rand() * (l1 - l0) });
        }
      }
    }
  }
  return out;
}

/** Blades per tuft, and their height (units) at scale 1: a knee-high clump (a person is about 1.8). */
const BLADES = 14;
export const TUFT_HEIGHT = 0.45;

/** One tuft: a fan of tapered, curving blades (3 triangles each), root at the origin; `long` for rim tufts. */
export function tuftGeometry(long = false): THREE.BufferGeometry {
  const pos: number[] = [];
  const idx: number[] = [];
  const h0 = TUFT_HEIGHT * (long ? 1.5 : 1);
  for (let k = 0; k < BLADES; k++) {
    const a = (k / BLADES) * Math.PI * 2 + k * 1.3;
    const r = 0.03 + 0.07 * (((k * 37) % 11) / 10);
    const cx = Math.cos(a) * r;
    const cz = Math.sin(a) * r;
    const lean = (0.25 + 0.2 * ((k * 7) % 3)) * h0;
    const h = h0 * (0.6 + 0.4 * (((k * 53) % 7) / 6));
    const w = 0.035 + 0.015 * (k % 2);
    const dx = Math.cos(a + Math.PI / 2);
    const dz = Math.sin(a + Math.PI / 2);
    const lx = Math.cos(a) * lean;
    const lz = Math.sin(a) * lean;
    const base = pos.length / 3;
    // The blade arcs outward and droops a little at the tip.
    const v = (t: number, side: number, width: number) =>
      pos.push(cx + dx * side * width + lx * t * t, h * (t - 0.25 * t * t * t), cz + dz * side * width + lz * t * t);
    v(0, -1, w);
    v(0, 1, w);
    v(0.55, -1, w * 0.75);
    v(0.55, 1, w * 0.75);
    v(1, 0, 0);
    idx.push(base, base + 1, base + 2, base + 1, base + 3, base + 2, base + 2, base + 3, base + 4);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  g.computeBoundingSphere();
  return g;
}

/** Linear colours: dark damp roots, green middles and straw-tinged tips. */
const ROOT = vec3(0.025, 0.035, 0.012);
const MID = vec3(0.11, 0.15, 0.04);
const TIP = vec3(0.34, 0.34, 0.13);
/** Unlit share of the colour, like the hills' bounce light, so tufts in shade stay green. */
const TUFT_BOUNCE = 0.35;

/** Shared tuft material: height gradient, per-instance hue drift, gentle wind with gusts (TSL). */
let material: THREE.MeshStandardNodeMaterial | undefined;
/** Dead winter grass (linear), for the snowy zone. */
const WINTER_TUFT = vec3(0.3, 0.24, 0.14);

export function tuftMaterial(): THREE.MeshStandardNodeMaterial {
  if (material) return material;
  const m = new THREE.MeshStandardNodeMaterial({ side: THREE.DoubleSide, roughness: 0.9, metalness: 0 });
  // The raw model height (positionLocal is already instanced by the time positionNode runs).
  const t = positionGeometry.y.div(TUFT_HEIGHT * 1.5).clamp(0, 1);
  // The fragment stage gets it as an explicit varying (reading the position attribute there draws nothing).
  const tFrag = vertexStage(t);
  // Per-instance random in [0, 1) for the sway phase (vertex stage only: hue and brightness come from instanceColor).
  const seed = hash(instanceIndex);
  m.positionNode = Fn(() => {
    const phase = seed.mul(6.28);
    const gust = sin(time.mul(0.45).add(phase.mul(0.3)))
      .mul(0.5)
      .add(0.5)
      .pow(3);
    const sway = sin(time.mul(1.7).add(phase)).mul(0.04).add(gust.mul(0.06));
    const bend = t.mul(t);
    return positionLocal.add(vec3(sway.mul(bend), float(0), sway.mul(bend).mul(0.6)));
  })();
  // Lit as if facing up, so thin blades do not flicker dark and light as they turn.
  m.normalNode = transformNormalToView(vec3(0, 1, 0));
  const colour = mix(mix(ROOT, MID, tFrag.mul(2).clamp(0, 1)), TIP, tFrag.sub(0.5).mul(2).clamp(0, 1).mul(0.6));
  // In the snowy zone the tufts are dead winter grass poking through the snow.
  const tuft = mix(colour, WINTER_TUFT.mul(tFrag.mul(0.5).add(0.6)), snowCover);
  m.colorNode = tuft;
  m.emissiveNode = tuft.mul(TUFT_BOUNCE);
  material = m;
  return m;
}

/** An instanced tuft mesh for one chunk of placements. */
const geometries = new Map<boolean, THREE.BufferGeometry>();
export function tuftMesh(name: string, matrices: readonly THREE.Matrix4[]): THREE.InstancedMesh {
  const long = name === RIM_TUFT;
  let geometry = geometries.get(long);
  if (!geometry) geometries.set(long, (geometry = tuftGeometry(long)));
  const mesh = new THREE.InstancedMesh(geometry, tuftMaterial(), matrices.length);
  const colour = new THREE.Color();
  matrices.forEach((m, i) => {
    mesh.setMatrixAt(i, m);
    // Hue and brightness drift per tuft (stable: hashed from its position): some lusher, some dry and straw-tinged.
    const h = hash2(Math.floor(m.elements[12]! * 97), Math.floor(m.elements[14]! * 89), 5);
    const k = 0.8 + 0.4 * hash2(Math.floor(m.elements[14]! * 61), Math.floor(m.elements[12]! * 53), 9);
    colour.setRGB((1 + 0.35 * h) * k, (1 + 0.05 * h) * k, (1 - 0.2 * h) * k);
    mesh.setColorAt(i, colour);
  });
  mesh.name = name;
  mesh.castShadow = false;
  mesh.receiveShadow = true;
  mesh.computeBoundingSphere();
  return mesh;
}

/** Side (units) of a streamed tuft cell, how far from the view's focus cells are built, and builds per frame. */
export const TUFT_CELL = 24;
export const TUFT_RADIUS = 80;
/** Milliseconds per frame spent building cells (at least one cell is built when any is missing). */
const BUILD_BUDGET_MS = 4;

/** Triangle indices per TUFT_CELL cell (by centroid), keyed "cx,cz". */
export function binTriangles(triangles: ArrayLike<number>, cell = TUFT_CELL): Map<string, number[]> {
  const bins = new Map<string, number[]>();
  for (let t = 0; t * 9 + 9 <= triangles.length; t++) {
    const i = t * 9;
    const cx = Math.floor((triangles[i]! + triangles[i + 3]! + triangles[i + 6]!) / 3 / cell);
    const cz = Math.floor((triangles[i + 2]! + triangles[i + 5]! + triangles[i + 8]!) / 3 / cell);
    const key = `${cx},${cz}`;
    let list = bins.get(key);
    if (!list) bins.set(key, (list = []));
    list.push(t);
  }
  return bins;
}

/**
 * Where the view rests on the ground: the camera ray meets the plane y = `ground`, or (looking level or up) a point
 * `fallback` units ahead. Tufts stream around this point, so a high iso camera still gets them where it looks.
 */
export function viewFocus(
  pos: { x: number; y: number; z: number },
  dir: { x: number; y: number; z: number },
  ground: number,
  fallback = 40,
  max = 260,
): { x: number; z: number } {
  const t = dir.y < -0.05 ? Math.min(max, Math.max(0, (pos.y - ground) / -dir.y)) : fallback;
  return { x: pos.x + dir.x * t, z: pos.z + dir.z * t };
}

/**
 * Ledge tufts streamed around the camera's focus: each TUFT_CELL cell is built from its own triangles (with the
 * whole mesh's context, so rims and feet are right) the first time it comes within TUFT_RADIUS, a few per frame,
 * and dropped again beyond 1.5 times that. Placement per cell is seeded by the cell, so it never changes.
 */
export function createTuftField(triangles: Float32Array, opts: TuftOptions): THREE.Group {
  const group = new THREE.Group();
  group.name = 'ledge_tufts';
  const ctx = tuftContext(triangles, opts);
  const bins = binTriangles(triangles);
  const built = new Map<string, THREE.InstancedMesh[]>();
  const dir = new THREE.Vector3();
  let groundY = 0;
  {
    // Typical ledge height, for the focus plane: the mean height of the upward faces' vertices.
    let sum = 0;
    let k = 0;
    for (const key of ctx.topVertices) {
      sum += Number(key.split(',')[1]) / 20;
      k++;
    }
    groundY = k ? sum / k : 0;
  }

  const update = (camera: THREE.Camera) => {
    camera.getWorldDirection(dir);
    const f = viewFocus(camera.position, dir, groundY);
    const r = Math.ceil(TUFT_RADIUS / TUFT_CELL);
    const fx = Math.floor(f.x / TUFT_CELL);
    const fz = Math.floor(f.z / TUFT_CELL);
    const t0 = performance.now();
    let builds = 0;
    const more = () => builds === 0 || performance.now() - t0 < BUILD_BUDGET_MS;
    for (let dz = -r; dz <= r && more(); dz++) {
      for (let dx = -r; dx <= r && more(); dx++) {
        if (Math.hypot(dx, dz) * TUFT_CELL > TUFT_RADIUS + TUFT_CELL) continue;
        const key = `${fx + dx},${fz + dz}`;
        if (built.has(key)) continue;
        const tris = bins.get(key);
        const meshes: THREE.InstancedMesh[] = [];
        if (tris) {
          const seed = (opts.seed * 7919 + (fx + dx) * 104729 + (fz + dz) * 1299709) | 0;
          const placed = ledgeTufts(triangles, { ...opts, seed }, ctx, tris);
          for (const name of [LEDGE_TUFT, RIM_TUFT]) {
            const matrices = placed.filter((p) => p.name === name).map((p) => p.matrix);
            if (!matrices.length) continue;
            const mesh = tuftMesh(name, matrices);
            group.add(mesh);
            meshes.push(mesh);
          }
          builds++;
        }
        built.set(key, meshes);
      }
    }
    const drop = TUFT_RADIUS * 1.5 + TUFT_CELL;
    for (const [key, meshes] of built) {
      const [cx, cz] = key.split(',').map(Number) as [number, number];
      if (Math.hypot((cx + 0.5) * TUFT_CELL - f.x, (cz + 0.5) * TUFT_CELL - f.z) <= drop) continue;
      for (const m of meshes) {
        group.remove(m);
        m.dispose();
      }
      built.delete(key);
    }
  };

  // A tiny always-drawn hook mesh: its onBeforeRender streams the cells, like the plains grass.
  const hookGeometry = new THREE.BufferGeometry();
  hookGeometry.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, 0, 0, 0, 0, 0, 0], 3));
  const hook = new THREE.Mesh(hookGeometry, new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }));
  hook.frustumCulled = false;
  hook.name = 'ledge_tufts_hook';
  // Only the view camera streams: shadow passes render with their own (orthographic) cameras.
  hook.onBeforeRender = (_r, _s, camera) => {
    if ((camera as THREE.PerspectiveCamera).isPerspectiveCamera) update(camera);
  };
  group.add(hook);
  return group;
}
