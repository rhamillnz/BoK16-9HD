import * as THREE from 'three/webgpu';
import { abs, float, normalWorld, positionWorld, pow, texture, vec2, vec3 } from 'three/tsl';

/**
 * Tileable PBR material maps (rock, meadow, dirt) made with Comfy Tatami (tools/textures/comfy_tatami.py)
 * from MOSS-generated textures: no original game data, so they live in public/materials/ and are served
 * at /materials/. Experimental: only used when the page URL has ?pbr=1.
 */
export interface RockMaps {
  basecolor: THREE.Texture;
  height: THREE.Texture;
  roughness: THREE.Texture;
  ao: THREE.Texture;
}

/** Any Tatami material's maps (same set as the rock's). */
export type PbrMaps = RockMaps;

/** World units (BaK/100) covered by one repeat of the rock texture: a person is about 1.8 tall. */
export const ROCK_TILE = 12;

/** The new look (Tatami materials, ledges, TreeGen trees, road props, grade) is the default; `?pbr=0` gives the old one. */
export function pbrLookFromSearch(search: string): boolean {
  return new URLSearchParams(search).get('pbr') !== '0';
}

/** Whether this page uses the new look (never outside a browser, so tests and tools build the plain scene). */
export function pbrRockRequested(): boolean {
  return typeof location !== 'undefined' && pbrLookFromSearch(location.search);
}

export function loadRockMaps(name = 'cliff_rock'): PbrMaps {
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

/**
 * Flat ground sample in world space (x/z), from two layers so the repeat does not show: the texture at
 * `scale`, and again rotated and 3.3 times larger, faded in and out by `mixAmount` (0..1 noise).
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function groundSample(map: THREE.Texture, scale: number, mixAmount: any) {
  const p = positionWorld.xz;
  const a = texture(map, p.div(scale));
  const rotated = vec2(p.x.mul(0.8).add(p.y.mul(0.6)), p.y.mul(0.8).sub(p.x.mul(0.6)));
  const b = texture(map, rotated.div(scale * 3.3).add(0.37));
  return a.mul(float(1).sub(mixAmount)).add(b.mul(mixAmount));
}

/**
 * A texture's colour divided by its own average (its smallest mip): 1 on average, so it adds the detail of
 * the photo-like texture while the shader keeps the original palette colour and its patches.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function colourDetail(map: THREE.Texture, sample: any) {
  const average = texture(map, vec2(0.5, 0.5)).level(float(16)).rgb;
  return sample.rgb.div(average.max(vec3(0.01)));
}
