import type * as THREE from 'three/webgpu';
import { positionWorld, texture, vec2 } from 'three/tsl';
import { ROAD_FIELD_MAX_DIST, type RoadField } from './roadField';

/** The baked road field and its texture, ready for shaders. */
export interface RoadFieldNode {
  field: RoadField;
  texture: THREE.DataTexture;
}

/** TSL: distance from the cart road (render units), town weight, remoteness and town-centre weight (0..1). */
export function sampleRoadFieldNode(f: RoadFieldNode) {
  const { minX, minZ, cell, w, h } = f.field;
  // Cell i is centred on minX + i·cell, which is texel centre (i + 0.5) / w.
  const fieldUv = positionWorld.xz.sub(vec2(minX, minZ)).div(cell).add(0.5).div(vec2(w, h));
  const s = texture(f.texture, fieldUv);
  return { dist: s.r.mul(ROAD_FIELD_MAX_DIST), town: s.g, remote: s.b, core: s.a };
}
