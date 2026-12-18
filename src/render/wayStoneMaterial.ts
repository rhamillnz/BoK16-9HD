import * as THREE from 'three/webgpu';
import { color, float, mix, texture, uv } from 'three/tsl';
import { bumpedNormal } from './bump';
import { colourDetail, loadRockMaps, triplanar } from './pbrRock';

/**
 * Way stones (?pbr=1): the kit's sign and signpost models keep their own carved texture, but over it lies the
 * weathered rock scan (colour detail, roughness and a fine bump in world space) so they read as weathered stone
 * instead of flat, dark plastic.
 */

/** Models that are way stones or signposts. */
export function isWayStone(name: string): boolean {
  return /^sign\d*$|^signpost$/.test(name);
}

/** Lift for the kit's dark sign textures, and how strongly the stone scan shows through them. */
export const WAY_STONE_LIFT = 1.6;
export const WAY_STONE_DETAIL = 0.45;
const TILE = 2.5;
const BUMP = 0.05;

const cache = new WeakMap<THREE.Material, THREE.Material>();

function wayStoneMaterial(src: THREE.MeshStandardMaterial): THREE.MeshStandardNodeMaterial {
  const maps = loadRockMaps('cliff_rock');
  const m = new THREE.MeshStandardNodeMaterial({ name: `waystone:${src.name}`, metalness: 0 });
  const base = src.map ? texture(src.map, uv()).rgb.mul(color(src.color)) : color(src.color);
  const detail = colourDetail(maps.basecolor, triplanar(maps.basecolor, TILE));
  m.colorNode = base.mul(mix(float(1), detail, WAY_STONE_DETAIL)).mul(WAY_STONE_LIFT);
  m.roughnessNode = triplanar(maps.roughness, TILE).r.mul(0.25).add(0.7);
  m.normalNode = bumpedNormal(triplanar(maps.height, TILE).r.mul(BUMP));
  return m;
}

/** Swaps the materials of a way-stone scene for the stone-detailed ones (shared per source material). */
export function useWayStoneMaterials(scene: THREE.Object3D): void {
  scene.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const swap = (mat: THREE.Material) => {
      if (!(mat instanceof THREE.MeshStandardMaterial)) return mat;
      let out = cache.get(mat);
      if (!out) cache.set(mat, (out = wayStoneMaterial(mat)));
      return out;
    };
    mesh.material = Array.isArray(mesh.material) ? mesh.material.map(swap) : swap(mesh.material);
  });
}
