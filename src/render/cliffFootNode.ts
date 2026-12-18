import type * as THREE from 'three/webgpu';
import { mx_noise_float, positionWorld, texture, vec2, vec3 } from 'three/tsl';
import { CLIFF_FOOT_MAX, type CliffFootField } from './cliffFoot';
import { type RockMaps, triplanar } from './pbrRock';

/** The baked cliff-foot field and its texture, ready for shaders. */
export interface CliffFootNode {
  field: CliffFootField;
  texture: THREE.DataTexture;
}

/** World units per repeat of the scree texture, on the hills' foot and the meadow's apron alike. */
export const FOOT_SCREE_TILE = 6;
/** Tint of the foot scree (a little warm, so it reads as weathered stone and soil). */
const FOOT_SCREE_TINT = vec3(0.95, 0.88, 0.78);

/** TSL: distance from the hills' foot (render units). */
export function cliffFootDist(f: CliffFootNode) {
  const { minX, minZ, cell, w, h } = f.field;
  const fieldUv = positionWorld.xz.sub(vec2(minX, minZ)).div(cell).add(0.5).div(vec2(w, h));
  return texture(f.texture, fieldUv).r.mul(CLIFF_FOOT_MAX);
}

/**
 * TSL: the scree colour shared by the hills' foot and the meadow's apron. The same texture at the same scale and in
 * the same world projection (triplanar is the plain top-down sample on flat ground), so the two meet without a seam.
 */
export function footScree(scree: RockMaps) {
  return triplanar(scree.basecolor, FOOT_SCREE_TILE).rgb.mul(FOOT_SCREE_TINT);
}

/** TSL: noise in [-1, 1] that wobbles the foot's bands (a few units across, plus a finer fringe). */
export function footWobble() {
  const p = positionWorld.xz;
  return mx_noise_float(p.mul(0.28).add(5.3))
    .mul(0.75)
    .add(mx_noise_float(p.mul(1.4).add(1.1)).mul(0.25));
}
