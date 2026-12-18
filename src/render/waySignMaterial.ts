import * as THREE from 'three/webgpu';
import { color, float, mix, texture, uv } from 'three/tsl';
import { bumpedNormal } from './bump';
import { colourDetail, loadRockMaps, triplanar } from './pbrRock';

/**
 * Way signs (?pbr=1): the kit's sign and signpost models keep their own texture (carving, lettering), but over it
 * lies a scan of their material (weathered rock or old wood: colour detail, roughness and a fine bump in world space)
 * so they read as stone or timber instead of flat, dark plastic.
 */

export type WaySignKind = 'stone' | 'wood';

/** The kit's way markers: sign2-4 are carved stones, sign1 and signpost are wooden boards on posts. */
export function waySignKind(name: string): WaySignKind | undefined {
  if (/^sign[234]$/.test(name)) return 'stone';
  if (name === 'sign1' || name === 'signpost') return 'wood';
  return undefined;
}

/** Per kind: the scan laid over the kit texture, its tile, how strongly it shows, the lift and the bump. */
export const WAY_SIGN_LOOK: Record<
  WaySignKind,
  { maps: string; tile: number; detail: number; lift: number; bump: number }
> = {
  stone: { maps: 'cliff_rock', tile: 2.5, detail: 0.45, lift: 1.6, bump: 0.05 },
  wood: { maps: 'old_wood', tile: 1.2, detail: 0.5, lift: 1.15, bump: 0.03 },
};

const caches: Record<WaySignKind, WeakMap<THREE.Material, THREE.Material>> = {
  stone: new WeakMap(),
  wood: new WeakMap(),
};

function wayStoneMaterial(src: THREE.MeshStandardMaterial, kind: WaySignKind): THREE.MeshStandardNodeMaterial {
  const look = WAY_SIGN_LOOK[kind];
  const maps = loadRockMaps(look.maps);
  const m = new THREE.MeshStandardNodeMaterial({ name: `waysign:${kind}:${src.name}`, metalness: 0 });
  const base = src.map ? texture(src.map, uv()).rgb.mul(color(src.color)) : color(src.color);
  const detail = colourDetail(maps.basecolor, triplanar(maps.basecolor, look.tile));
  m.colorNode = base.mul(mix(float(1), detail, look.detail)).mul(look.lift);
  m.roughnessNode = triplanar(maps.roughness, look.tile).r.mul(0.25).add(0.7);
  // Lanterns and other lit parts keep their glow.
  if (src.emissiveMap || src.emissive.getHex() !== 0) {
    const glow = color(src.emissive).mul(src.emissiveIntensity);
    m.emissiveNode = src.emissiveMap ? texture(src.emissiveMap, uv()).rgb.mul(glow) : glow;
  }
  m.normalNode = bumpedNormal(triplanar(maps.height, look.tile).r.mul(look.bump));
  return m;
}

/** Swaps the materials of a way-sign scene for scan-detailed ones of its kind (shared per source material). */
export function useWaySignMaterials(scene: THREE.Object3D, kind: WaySignKind): void {
  const cache = caches[kind];
  scene.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const swap = (mat: THREE.Material) => {
      if (!(mat instanceof THREE.MeshStandardMaterial)) return mat;
      let out = cache.get(mat);
      if (!out) cache.set(mat, (out = wayStoneMaterial(mat, kind)));
      return out;
    };
    mesh.material = Array.isArray(mesh.material) ? mesh.material.map(swap) : swap(mesh.material);
  });
}
