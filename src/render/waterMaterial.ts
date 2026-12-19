import * as THREE from 'three/webgpu';
import {
  Fn,
  cameraPosition,
  dot,
  float,
  max,
  mix,
  mx_noise_float,
  normalize,
  saturate,
  positionWorld,
  pow,
  reflect,
  sin,
  smoothstep,
  texture,
  time,
  uv,
  vec2,
  vec3,
} from 'three/tsl';
import { bumpedNormal } from './bump';
import { type ShoreNode, shoreDist } from './shoreField';
import { skyLight } from './skyUniforms';

/** New look: silty shallows over the river bed and the foam where water laps the bank (linear). */
const SHALLOW_SILT = vec3(0.07, 0.075, 0.045);
const FOAM = vec3(0.55, 0.57, 0.55);

/** Ripple height (render units): small, the water is calm river water. */
const RIPPLE = 0.05;

/**
 * Rivers and lakes: the original river colour as the deep tint, under moving ripples that reflect
 * the current sky (stronger at grazing angles, Fresnel) and catch the sun as a glint. All
 * procedural (TSL); the sky colours come from skyUniforms.ts, so dawn, dusk and night show in it.
 */
export function createWaterMaterial(map: THREE.Texture, shore?: ShoreNode): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 0.18, metalness: 0, side: THREE.DoubleSide });
  const p = positionWorld.xz;
  // New look: distance from the bank (0 at the shore), wobbled so shallows and foam never run ruler-straight.
  const fromShore = shore
    ? shoreDist(shore)
        .add(mx_noise_float(p.mul(0.35).add(3.7)).mul(0.6))
        .add(mx_noise_float(p.mul(1.6)).mul(0.15))
    : null;
  /** 1 in the shallows by the bank, 0 in the channel. */
  const shallow = fromShore ? float(1).sub(smoothstep(0.6, 4.5, fromShore)) : float(0);

  // Two ripple layers drifting in different directions, plus a slow swell.
  const ripples = Fn(() => {
    const a = mx_noise_float(p.mul(0.9).add(vec2(time.mul(0.12), time.mul(0.05))));
    const b = mx_noise_float(
      p
        .mul(1.7)
        .sub(vec2(time.mul(0.07), time.mul(-0.1)))
        .add(13.3),
    );
    const swell = mx_noise_float(p.mul(0.2).add(vec2(time.mul(0.03), 0)));
    // Choppier along the bank, where the current meets the shore.
    return a.mul(0.5).add(b.mul(0.3)).add(swell.mul(0.6)).mul(RIPPLE).mul(shallow.mul(0.6).add(1));
  })();
  const normal = bumpedNormal(ripples);
  material.normalNode = normal;

  // Original river colour, averaged (coarse mip), darkened into deep water.
  const orig = texture(map, uv()).level(float(6)).rgb;
  const deep = mix(vec3(0.01, 0.035, 0.05), orig.mul(0.35), 0.5);
  if (fromShore) {
    // Silty, greener shallows over the river bed, and a broken line of foam where the water laps the bank.
    const silt = mix(SHALLOW_SILT, SHALLOW_SILT.mul(0.6), mx_noise_float(p.mul(0.8).add(1.3)).mul(0.5).add(0.5));
    // Past the bank's wet mud (which overlaps the water by 0.4): thin lines of foam along the bank, drifting in
    // towards it as the wavelets lap, broken into lengths by a slow noise and fading out a metre or so from shore.
    const wavelets = sin(fromShore.mul(9).add(time.mul(1.3)))
      .mul(0.5)
      .add(0.5);
    const lines = smoothstep(0.78, 0.97, wavelets);
    const breakup = smoothstep(
      0.38,
      0.68,
      mx_noise_float(p.mul(0.7).add(vec2(time.mul(0.05), 0)))
        .mul(0.5)
        .add(0.5),
    );
    const band = smoothstep(0.3, 0.5, fromShore).mul(float(1).sub(smoothstep(0.9, 1.9, fromShore)));
    const foam = band.mul(lines).mul(breakup);
    material.colorNode = mix(mix(deep, silt, shallow.mul(0.75)), FOAM, foam.mul(0.5));
    material.roughnessNode = mix(float(0.18), float(0.5), foam);
  } else {
    material.colorNode = deep;
  }

  // Sky reflection and sun glint, added as light the water gives back (the scene has no env map).
  material.emissiveNode = Fn(() => {
    const view = normalize(positionWorld.sub(cameraPosition));
    // A world-space ripple normal for the reflection (the bumped normal above is in view space).
    const tilt = vec3(
      mx_noise_float(p.mul(0.9).add(vec2(time.mul(0.12), time.mul(0.05)))).mul(0.06),
      1,
      mx_noise_float(
        p
          .mul(1.7)
          .sub(vec2(time.mul(0.07), time.mul(-0.1)))
          .add(13.3),
      ).mul(0.06),
    );
    const n = normalize(tilt);
    const r = reflect(view, n);
    const facing = max(dot(view.negate(), n), 0);
    const fresnel = float(0.02).add(float(0.98).mul(pow(float(1).sub(facing), 5)));
    const base = mix(skyLight.horizon, skyLight.zenith, smoothstep(0, 0.6, max(r.y, 0)));
    // The sunset glow lies along the horizon, towards the sun.
    const towardSun = pow(
      saturate(dot(normalize(vec3(r.x, 0.0001, r.z)), normalize(vec3(skyLight.sunDir.x, 0.0001, skyLight.sunDir.z)))),
      3,
    );
    const skyColour = base.add(
      skyLight.glow.mul(towardSun.mul(1.2).add(0.18)).mul(float(1).sub(saturate(r.y.mul(2.2)))),
    );
    const glint = pow(max(dot(r, skyLight.sunDir), 0), 220)
      .mul(skyLight.sunVis)
      .mul(6);
    // Shallows show the bed through the surface, so they mirror the sky a little less.
    return skyColour
      .mul(fresnel.mul(0.9).add(0.08))
      .mul(float(1).sub(shallow.mul(0.6)))
      .add(skyLight.sunColor.mul(glint));
  })();
  return material;
}
