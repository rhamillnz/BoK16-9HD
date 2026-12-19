import * as THREE from 'three/webgpu';

/**
 * Fallen logs and stumps under the trees (the new look, green zones): about one piece for every few trees, lying a
 * few units from the trunk at a random turn. The models come from tools/blender/deadwood.py (weathered wood with
 * moss on the upper side, in vertex colours).
 */

export const DEADWOOD_MODELS = ['log1', 'log2', 'stump1'] as const;
export type DeadwoodModel = (typeof DEADWOOD_MODELS)[number];

/** Share of trees that get a piece nearby, and how far from the trunk it lies (render units). */
export const DEADWOOD_SHARE = 0.25;
const NEAR = 2.2;
const FAR = 5.5;

function hash(x: number, z: number, k: number): number {
  const h = Math.sin(x * 12.9898 + z * 78.233 + k * 37.719) * 43758.5453;
  return h - Math.floor(h);
}

/**
 * Where deadwood lies: a deterministic pick of tree trunks (x, z), each giving one log or stump nearby, with the
 * ground height from `heightAt`. Logs lie flat with a random turn; stumps stand upright.
 */
export function deadwoodPlacements(
  trunks: readonly { x: number; z: number }[],
  heightAt: (x: number, z: number) => number,
): Map<DeadwoodModel, THREE.Matrix4[]> {
  const out = new Map<DeadwoodModel, THREE.Matrix4[]>();
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  for (const t of trunks) {
    if (hash(t.x, t.z, 1) >= DEADWOOD_SHARE) continue;
    const model = DEADWOOD_MODELS[Math.floor(hash(t.x, t.z, 2) * DEADWOOD_MODELS.length)]!;
    const a = hash(t.x, t.z, 3) * Math.PI * 2;
    const d = NEAR + hash(t.x, t.z, 4) * (FAR - NEAR);
    const x = t.x + Math.cos(a) * d,
      z = t.z + Math.sin(a) * d;
    const s = 1.1 + hash(t.x, t.z, 5) * 0.5;
    q.setFromAxisAngle(up, hash(t.x, t.z, 6) * Math.PI * 2);
    const m = new THREE.Matrix4().compose(new THREE.Vector3(x, heightAt(x, z), z), q, new THREE.Vector3(s, s, s));
    const list = out.get(model) ?? [];
    list.push(m);
    out.set(model, list);
  }
  return out;
}

/** One instanced mesh per part of a model (its meshes keep their own materials and offsets), shadows on. */
export function deadwoodMeshes(
  parts: readonly THREE.Mesh[],
  placements: readonly THREE.Matrix4[],
): THREE.InstancedMesh[] {
  return parts.map((part) => {
    const mesh = new THREE.InstancedMesh(part.geometry, part.material, placements.length);
    const m = new THREE.Matrix4();
    placements.forEach((p, i) => mesh.setMatrixAt(i, m.multiplyMatrices(p, part.matrixWorld)));
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.name = `deadwood:${part.name}`;
    return mesh;
  });
}
