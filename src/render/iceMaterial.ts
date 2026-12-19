import * as THREE from 'three/webgpu';
import { Fn, float, mix, mx_noise_float, positionWorld, smoothstep, vec3 } from 'three/tsl';
import { bumpedNormal } from './bump';
import { type PbrMaps, groundSample } from './pbrRock';
import { type ShoreNode, shoreDist } from './shoreField';

/** One repeat of the lake-ice scan, in render units. */
export const ICE_TILE = 6;
/** Snow drifted over the ice (linear) and the share of the ice it covers away from the banks. */
const ICE_SNOW = vec3(0.8, 0.83, 0.88);

/**
 * A frozen river (the snowy zone, new look): the generated lake-ice scan (dark clear ice, bubbles, cracks), drifts of
 * snow in patches over it, and snow banked up along the shore. Bare ice is glossy, snow matte.
 */
export function createIceMaterial(ice: PbrMaps, shore?: ShoreNode): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({ metalness: 0, side: THREE.DoubleSide });
  const p = positionWorld.xz;
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.03).add(8.2)).mul(0.5).add(0.5));
  const drift = smoothstep(-0.15, 0.25, mx_noise_float(p.mul(0.08).add(1.9)).add(mx_noise_float(p.mul(0.5)).mul(0.25)));
  // Snow banked against the shore, ragged.
  const bank = shore
    ? float(1).sub(smoothstep(0.3, 2.2, shoreDist(shore).add(mx_noise_float(p.mul(0.6)).mul(0.6))))
    : float(0);
  const snow = drift.max(bank);
  material.colorNode = Fn(() => {
    const clear = groundSample(ice.basecolor, ICE_TILE, layers).rgb.mul(1.1);
    return mix(clear, ICE_SNOW, snow.mul(0.9));
  })();
  material.roughnessNode = mix(float(0.3), float(0.75), snow);
  material.normalNode = bumpedNormal(groundSample(ice.height, ICE_TILE, layers).r.mul(float(0.01).add(snow.mul(0.03))));
  return material;
}
