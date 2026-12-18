import * as THREE from 'three/webgpu';
import { abs, normalWorld, positionWorld, pow, texture, vec3 } from 'three/tsl';

/**
 * Tileable PBR rock maps made with Comfy Tatami (tools/textures/comfy_tatami.py) from a MOSS-generated
 * texture: no original game data, so they live in public/materials/ and are served at /materials/.
 * Experimental: only used when the page URL has ?pbr=1.
 */
export interface RockMaps {
  basecolor: THREE.Texture;
  height: THREE.Texture;
  roughness: THREE.Texture;
  ao: THREE.Texture;
}

/** World units (BaK/100) covered by one repeat of the rock texture: a person is about 1.8 tall. */
export const ROCK_TILE = 12;

export function pbrRockRequested(): boolean {
  return typeof location !== 'undefined' && new URLSearchParams(location.search).get('pbr') === '1';
}

export function loadRockMaps(name = 'cliff_rock'): RockMaps {
  const loader = new THREE.TextureLoader();
  const load = (map: string, srgb: boolean) => {
    const t = loader.load(`/materials/${name}/${map}.png`);
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    t.anisotropy = 8;
    return t;
  };
  return {
    basecolor: load('basecolor', true),
    height: load('height', false),
    roughness: load('roughness', false),
    ao: load('ao', false),
  };
}

/**
 * Triplanar sample in world space: three projections blended by the surface normal, so the texture
 * sticks to hills of any shape without UVs. Side projections keep the image's rows horizontal, so
 * rock strata lie flat on cliff walls.
 */
export function triplanar(map: THREE.Texture, scale = ROCK_TILE) {
  const p = positionWorld.div(scale);
  const w0 = pow(abs(normalWorld), vec3(4));
  const w = w0.div(w0.x.add(w0.y).add(w0.z));
  const sx = texture(map, p.zy);
  const sy = texture(map, p.xz);
  const sz = texture(map, p.xy);
  return sx.mul(w.x).add(sy.mul(w.y)).add(sz.mul(w.z));
}
