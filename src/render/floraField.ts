import * as THREE from 'three/webgpu';
import {
  type FloraEdge,
  type FloraOptions,
  type FloraPlant,
  type FloraSite,
  edgeSites,
  floraPlants,
  triangleSites,
} from './flora';
import { binTriangles, viewFocus } from './ledgeTufts';
import { useTreeGenMaterials } from './treeGenMaterial';

/** Cell size, streaming radius around the view focus, and the camera distance inside which plants use LOD0. */
export const FLORA_CELL = 24;
export const FLORA_RADIUS = 75;
export const FLORA_NEAR = 20;
/** Milliseconds per frame spent building cells (at least one cell is built when any is missing). */
const BUILD_BUDGET_MS = 4;

/** The two levels of a flora model: the meshes under its `LOD0` and `LOD1` nodes. */
export interface FloraLods {
  lod0: THREE.Mesh[];
  lod1: THREE.Mesh[];
}

export function floraLods(scene: THREE.Object3D, vertexColors = true): FloraLods {
  const pick = (name: string) => {
    const root = scene.getObjectByName(name);
    const out: THREE.Mesh[] = [];
    root?.traverse((o) => {
      if ((o as THREE.Mesh).isMesh) out.push(o as THREE.Mesh);
    });
    return out;
  };
  useTreeGenMaterials(scene, vertexColors);
  scene.updateMatrixWorld(true);
  const lod0 = pick('LOD0');
  const lod1 = pick('LOD1');
  return { lod0, lod1: lod1.length ? lod1 : lod0 };
}

/**
 * The two levels of a loose stone (tools/blender/pebbles.py), keeping its own textured material but with a copy
 * tinted by `tint` (the source scene's material is shared with every other user of the model).
 */
export function stoneLods(scene: THREE.Object3D, tint: THREE.Color): FloraLods {
  scene.updateMatrixWorld(true);
  const pick = (name: string) => {
    const out: THREE.Mesh[] = [];
    scene.getObjectByName(name)?.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      const copy = mesh.clone();
      const mat = (mesh.material as THREE.MeshStandardMaterial).clone();
      // The stone texture is a dark damp grey; dry stone on open ground is paler.
      mat.color.multiply(tint).multiplyScalar(1.6);
      copy.material = mat;
      copy.matrixWorld.copy(mesh.matrixWorld);
      out.push(copy);
    });
    return out;
  };
  const lod0 = pick('LOD0');
  const lod1 = pick('LOD1');
  return { lod0, lod1: lod1.length ? lod1 : lod0 };
}

/** Tint from an image's average colour: its hue at full brightness, a third of the way back to white. */
export function groundTint(rgba: ArrayLike<number>): THREE.Color {
  let r = 0,
    g = 0,
    b = 0;
  for (let i = 0; i < rgba.length; i += 4) {
    r += rgba[i]!;
    g += rgba[i + 1]!;
    b += rgba[i + 2]!;
  }
  const top = Math.max(r, g, b, 1);
  return new THREE.Color(r / top, g / top, b / top).lerp(new THREE.Color(1, 1, 1), 0.35);
}

export interface FloraSources {
  /** Ground (meadow) triangles and hill triangles, render-space x,y,z triples. */
  meadow?: Float32Array;
  hills?: Float32Array;
  /** Road sides and the shore, outward normals. */
  verges?: readonly FloraEdge[];
  shore?: readonly FloraEdge[];
  /** Ready-made sites along the cliffs' foot. */
  foot?: readonly FloraSite[];
  heightAt: (x: number, z: number) => number;
  /** No plants here (town centres, roads). */
  skip?: (x: number, z: number) => boolean;
}

/** Hill faces at least this upward-facing count as ledges and tops. */
const LEDGE_MIN_NY = 0.78;

function binEdges(edges: readonly FloraEdge[] | undefined): Map<string, FloraEdge[]> {
  const bins = new Map<string, FloraEdge[]>();
  for (const e of edges ?? []) {
    const key = `${Math.floor((e.ax + e.bx) / 2 / FLORA_CELL)},${Math.floor((e.az + e.bz) / 2 / FLORA_CELL)}`;
    let list = bins.get(key);
    if (!list) bins.set(key, (list = []));
    list.push(e);
  }
  return bins;
}

/** Plants of one cell (pure apart from the height lookup): what the field builds when the cell comes into range. */
export function floraCellPlants(
  src: FloraSources,
  bins: {
    meadow: Map<string, number[]>;
    hills: Map<string, number[]>;
    verges: Map<string, FloraEdge[]>;
    shore: Map<string, FloraEdge[]>;
    foot: Map<string, FloraSite[]>;
  },
  key: string,
  opts: FloraOptions,
): FloraPlant[] {
  const [cx, cz] = key.split(',').map(Number) as [number, number];
  const seed = (opts.seed * 7919 + cx * 104729 + cz * 1299709) | 0;
  const sites: FloraSite[] = [];
  const m = bins.meadow.get(key);
  if (m && src.meadow) sites.push(...triangleSites(src.meadow, m, opts.density.meadow, 0.7, 'meadow', seed));
  const h = bins.hills.get(key);
  if (h && src.hills) sites.push(...triangleSites(src.hills, h, opts.density.ledge, LEDGE_MIN_NY, 'ledge', seed + 1));
  const v = bins.verges.get(key);
  // Between the road edge and the ditch, and on the bank beyond it.
  if (v) {
    sites.push(...edgeSites(v, opts.density.verge * 0.5, 0.35, 1.3, 'verge', src.heightAt, seed + 2));
    sites.push(...edgeSites(v, opts.density.verge * 0.5, 4.3, 5.8, 'verge', src.heightAt, seed + 3));
  }
  const s = bins.shore.get(key);
  if (s) sites.push(...edgeSites(s, opts.density.shore, -0.25, 1.2, 'shore', src.heightAt, seed + 4));
  const ft = bins.foot.get(key);
  if (ft) sites.push(...ft);
  const kept = src.skip ? sites.filter((p) => !src.skip!(p.x, p.z)) : sites;
  return floraPlants(kept, opts);
}

/**
 * TreeGen flora streamed around the camera's focus: each FLORA_CELL cell is built the first time it comes within
 * FLORA_RADIUS (a few per frame) and dropped beyond 1.5 times that. Per cell and model there are two instanced meshes,
 * the full plant (LOD0) shown while the cell is within FLORA_NEAR of the camera and the lighter one (LOD1) beyond.
 */
export function createFloraField(
  src: FloraSources,
  models: ReadonlyMap<string, FloraLods>,
  opts: FloraOptions,
): THREE.Group {
  const group = new THREE.Group();
  group.name = 'flora';
  const bins = {
    meadow: src.meadow ? binTriangles(src.meadow, FLORA_CELL) : new Map<string, number[]>(),
    hills: src.hills ? binTriangles(src.hills, FLORA_CELL) : new Map<string, number[]>(),
    verges: binEdges(src.verges),
    shore: binEdges(src.shore),
    foot: new Map<string, FloraSite[]>(),
  };
  for (const site of src.foot ?? []) {
    const key = `${Math.floor(site.x / FLORA_CELL)},${Math.floor(site.z / FLORA_CELL)}`;
    let list = bins.foot.get(key);
    if (!list) bins.foot.set(key, (list = []));
    list.push(site);
  }
  const keys = new Set([
    ...bins.meadow.keys(),
    ...bins.hills.keys(),
    ...bins.verges.keys(),
    ...bins.shore.keys(),
    ...bins.foot.keys(),
  ]);
  interface Cell {
    near: THREE.InstancedMesh[];
    far: THREE.InstancedMesh[];
    x: number;
    z: number;
  }
  const built = new Map<string, Cell>();
  const dir = new THREE.Vector3();
  const m4 = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  const pos = new THREE.Vector3();
  const scl = new THREE.Vector3();
  let groundY = 0;
  {
    let sum = 0;
    let n = 0;
    for (const arr of [src.meadow, src.hills])
      if (arr)
        for (let i = 1; i < arr.length; i += 27) {
          sum += arr[i]!;
          n++;
        }
    groundY = n ? sum / n : 0;
  }

  const build = (key: string): Cell => {
    const [cx, cz] = key.split(',').map(Number) as [number, number];
    const cell: Cell = { near: [], far: [], x: (cx + 0.5) * FLORA_CELL, z: (cz + 0.5) * FLORA_CELL };
    if (!keys.has(key)) return cell;
    const byModel = new Map<string, FloraPlant[]>();
    for (const p of floraCellPlants(src, bins, key, opts)) {
      if (!models.has(p.model)) continue;
      let list = byModel.get(p.model);
      if (!list) byModel.set(p.model, (list = []));
      list.push(p);
    }
    for (const [model, plants] of byModel) {
      const lods = models.get(model)!;
      for (const [meshes, into] of [
        [lods.lod0, cell.near],
        [lods.lod1, cell.far],
      ] as const) {
        for (const src of meshes) {
          const mesh = new THREE.InstancedMesh(src.geometry, src.material, plants.length);
          plants.forEach((p, i) => {
            q.setFromAxisAngle(up, p.yaw);
            pos.set(p.x, p.y - 0.03 * p.scale, p.z);
            scl.setScalar(p.scale);
            m4.compose(pos, q, scl).multiply(src.matrixWorld);
            mesh.setMatrixAt(i, m4);
          });
          mesh.computeBoundingSphere();
          mesh.castShadow = false;
          mesh.receiveShadow = true;
          mesh.name = `flora:${model}`;
          group.add(mesh);
          into.push(mesh);
        }
      }
    }
    return cell;
  };

  const update = (camera: THREE.Camera) => {
    camera.getWorldDirection(dir);
    const f = viewFocus(camera.position, dir, groundY);
    const r = Math.ceil(FLORA_RADIUS / FLORA_CELL);
    const fx = Math.floor(f.x / FLORA_CELL);
    const fz = Math.floor(f.z / FLORA_CELL);
    const t0 = performance.now();
    let builds = 0;
    const more = () => builds === 0 || performance.now() - t0 < BUILD_BUDGET_MS;
    for (let dz = -r; dz <= r && more(); dz++)
      for (let dx = -r; dx <= r && more(); dx++) {
        if (Math.hypot(dx, dz) * FLORA_CELL > FLORA_RADIUS + FLORA_CELL) continue;
        const key = `${fx + dx},${fz + dz}`;
        if (built.has(key)) continue;
        built.set(key, build(key));
        if (keys.has(key)) builds++;
      }
    const drop = FLORA_RADIUS * 1.5 + FLORA_CELL;
    const cam = camera.position;
    for (const [key, cell] of built) {
      if (Math.hypot(cell.x - f.x, cell.z - f.z) > drop) {
        for (const mesh of [...cell.near, ...cell.far]) {
          group.remove(mesh);
          mesh.dispose();
        }
        built.delete(key);
        continue;
      }
      // Nearest point of the cell to the camera decides its level.
      const nx = Math.max(cell.x - FLORA_CELL / 2, Math.min(cam.x, cell.x + FLORA_CELL / 2));
      const nz = Math.max(cell.z - FLORA_CELL / 2, Math.min(cam.z, cell.z + FLORA_CELL / 2));
      const near = Math.hypot(nx - cam.x, nz - cam.z, cam.y - groundY) < FLORA_NEAR;
      for (const mesh of cell.near) mesh.visible = near;
      for (const mesh of cell.far) mesh.visible = !near;
    }
  };

  const hookGeometry = new THREE.BufferGeometry();
  hookGeometry.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, 0, 0, 0, 0, 0, 0], 3));
  const hook = new THREE.Mesh(hookGeometry, new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }));
  hook.frustumCulled = false;
  hook.name = 'flora_hook';
  hook.onBeforeRender = (_r, _s, camera) => {
    if ((camera as THREE.PerspectiveCamera).isPerspectiveCamera) update(camera);
  };
  group.add(hook);
  return group;
}
