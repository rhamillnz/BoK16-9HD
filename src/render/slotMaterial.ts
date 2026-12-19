import * as THREE from 'three/webgpu';
import {
  float,
  luminance,
  mix,
  mx_noise_float,
  normalWorld,
  positionWorld,
  smoothstep,
  texture,
  uv,
  vec3,
} from 'three/tsl';
import { bumpedNormal } from './bump';
import { type PbrMaps, colourDetail, groundSample, triplanar } from './pbrRock';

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

/** Underground floors: size of one repeat of the stone-floor scan (render units) and how strongly it shows. */
export const FLOOR_TILE = 2.4;
export const FLOOR_DETAIL = 0.75;
const FLOOR_RELIEF = 0.05;

/** Underground walls and ceilings: size of one repeat of the rock scan and how strongly it shows. */
export const WALL_TILE = 3;
export const WALL_DETAIL = 0.6;
const WALL_RELIEF = 0.04;

/**
 * `floor` (underground zones): a damp stone-and-grit scan laid over every upward-facing surface as colour detail,
 * relief and roughness, so floors keep their own colour and pattern but stop reading as smooth plastic. `wall`: a
 * rock scan laid the same way (triplanar) over every other surface, walls and ceilings.
 */
export function createSlotMaterial(
  map: THREE.Texture | null,
  floor?: PbrMaps,
  wall?: PbrMaps,
): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({ alphaTest: 0.5, side: THREE.DoubleSide, metalness: 0 });
  if (!map) {
    m.roughness = 0.9;
    return m;
  }
  m.map = map;
  const sample = texture(map, uv());
  const lum = luminance(sample.rgb);
  const own = mix(vec3(lum), sample.rgb, SLOT_SATURATION);
  m.opacityNode = sample.a;
  // Dark crevices stay matt; bright, raised faces are a little smoother (worn, damp stone).
  const ownRough = float(0.95).sub(lum.mul(0.3));
  if (!floor) {
    m.colorNode = own;
    m.normalNode = bumpedNormal(lum.mul(SLOT_RELIEF));
    m.roughnessNode = ownRough;
    return m;
  }
  const up = smoothstep(0.6, 0.85, normalWorld.y);
  const layers = smoothstep(0.3, 0.7, mx_noise_float(positionWorld.xz.mul(0.08).add(6.2)).mul(0.5).add(0.5));
  const stone = groundSample(floor.basecolor, FLOOR_TILE, layers);
  const floorDetail = mix(vec3(1), colourDetail(floor.basecolor, stone), up.mul(FLOOR_DETAIL));
  const height = groundSample(floor.height, FLOOR_TILE, layers).r;
  let relief = lum.mul(SLOT_RELIEF).add(height.mul(FLOOR_RELIEF).mul(up));
  if (wall) {
    const side = float(1).sub(up);
    const rock = triplanar(wall.basecolor, WALL_TILE);
    m.colorNode = own.mul(floorDetail).mul(mix(vec3(1), colourDetail(wall.basecolor, rock), side.mul(WALL_DETAIL)));
    relief = relief.add(triplanar(wall.height, WALL_TILE).r.mul(WALL_RELIEF).mul(side));
  } else {
    m.colorNode = own.mul(floorDetail);
  }
  m.normalNode = bumpedNormal(relief);
  m.roughnessNode = mix(ownRough, groundSample(floor.roughness, FLOOR_TILE, layers).r.mul(0.4).add(0.55), up);
  return m;
}
