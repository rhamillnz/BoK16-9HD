import * as THREE from 'three/webgpu';
import { float, luminance, mix, texture, uv, vec3 } from 'three/tsl';
import { bumpedNormal } from './bump';

/**
 * Textured walls, floors and ceilings (the zone's "slot" images: every surface of the sewers, mines and dungeons) in
 * the new look. The image stays, a little less saturated, but its own brightness becomes a fine relief (mortar,
 * cracks and seams sink in, stone faces stand out) and its roughness, so damp stone catches the torchlight instead
 * of reading as a flat painted card.
 */

/** Relief depth in render units for a fully white texel over a black one. */
export const SLOT_RELIEF = 0.06;
/** How much of the image's saturation is kept. */
export const SLOT_SATURATION = 0.8;

export function createSlotMaterial(map: THREE.Texture | null): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({ alphaTest: 0.5, side: THREE.DoubleSide, metalness: 0 });
  if (!map) {
    m.roughness = 0.9;
    return m;
  }
  m.map = map;
  const sample = texture(map, uv());
  const lum = luminance(sample.rgb);
  m.colorNode = mix(vec3(lum), sample.rgb, SLOT_SATURATION);
  m.opacityNode = sample.a;
  m.normalNode = bumpedNormal(lum.mul(SLOT_RELIEF));
  // Dark crevices stay matt; bright, raised faces are a little smoother (worn, damp stone).
  m.roughnessNode = float(0.95).sub(lum.mul(0.3));
  return m;
}
