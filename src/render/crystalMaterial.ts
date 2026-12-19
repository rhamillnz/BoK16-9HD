import * as THREE from 'three/webgpu';
import {
  cameraPosition,
  color,
  float,
  mix,
  normalWorld,
  positionGeometry,
  positionWorld,
  pow,
  smoothstep,
} from 'three/tsl';

/**
 * Crystals (the new look): the kit's crystal props are a flat colour with a strong flat glow, so they read as
 * cut-outs. Here they become glassy: smooth enough to catch the sun in sharp highlights, their colour deepening
 * towards the base and paling at the tips, a bright rim where the faces turn away from the eye, and only a faint
 * glow left inside.
 */

export const isCrystalModel = (name: string): boolean => /^cryst\d/.test(name);

/** Roughness of the faces, the share of the kit glow kept, and the strength of the rim. */
export const CRYSTAL_ROUGHNESS = 0.12;
export const CRYSTAL_GLOW = 0.45;
export const CRYSTAL_RIM = 1.2;

const cache = new WeakMap<THREE.Material, THREE.Material>();

function crystalMaterial(src: THREE.MeshStandardMaterial, height: number): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({
    name: `crystal:${src.name}`,
    metalness: 0,
    roughness: CRYSTAL_ROUGHNESS,
    side: src.side,
  });
  // The crystal's hue: its colour and its glow together (some are coloured only by the glow).
  const hue = new THREE.Color().copy(src.color).add(src.emissive);
  const max = Math.max(hue.r, hue.g, hue.b, 1e-3);
  hue.multiplyScalar(1 / max);
  const h = color(hue);
  // Deep at the base, pale at the tips.
  const up = smoothstep(0, Math.max(height, 0.01), positionGeometry.y);
  m.colorNode = mix(h.mul(0.6), mix(h, color(1, 1, 1), 0.55), up);
  // Rim: faces seen edge-on glow with the crystal's own light.
  const view = cameraPosition.sub(positionWorld).normalize();
  const facing = normalWorld.dot(view).abs();
  const rim = pow(float(1).sub(facing), float(3)).mul(CRYSTAL_RIM);
  m.emissiveNode = h.mul(rim.add(float(CRYSTAL_GLOW).mul(up.mul(0.6).add(0.4))).mul(0.5));
  return m;
}

/** Swaps the crystal models' materials for glassy ones (shared per source material). */
export function useCrystalMaterials(scene: THREE.Object3D): void {
  scene.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const src = mesh.material as THREE.MeshStandardMaterial;
    if (!src || Array.isArray(src) || !(src as THREE.MeshStandardMaterial).isMeshStandardMaterial) return;
    let swapped = cache.get(src);
    if (!swapped) {
      mesh.geometry.computeBoundingBox();
      const box = mesh.geometry.boundingBox!;
      swapped = crystalMaterial(src, box.max.y);
      cache.set(src, swapped);
    }
    mesh.material = swapped;
  });
}
