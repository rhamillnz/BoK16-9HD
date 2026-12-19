import * as THREE from 'three/webgpu';
import {
  float,
  fract,
  instancedBufferAttribute,
  mix,
  mx_noise_float,
  sin,
  smoothstep,
  time,
  uv,
  vec2,
  vec3,
} from 'three/tsl';
import { skyLight } from './skyUniforms';
import { WIND_DIR } from './windField';

/**
 * Chimney smoke over the towns (the new look): thin wisps of soft puffs that rise, lean downwind, swell and fade.
 * One instanced sprite mesh per zone, animated wholly on the GPU from each puff's chimney, seed and the clock.
 */

/**
 * Chimney tops of the kit town buildings, in each model's own space (y up), found from the brick geometry that stands
 * highest on the roof. Buildings without a chimney (church, temple, shack) are absent.
 */
export const CHIMNEY_TOPS: Readonly<Record<string, readonly [number, number, number]>> = {
  blcksmth: [-2.4, 6.6, -1.36],
  house: [-1.72, 7.15, -1.0],
  house1: [-1.72, 7.3, -1.35],
  illhouse: [-3.6, 7.3, 2.6],
  inn: [-3.85, 14.15, -2.0],
};

/** Puffs per chimney, seconds a puff lives, how high it climbs and how far the wind carries it (render units). */
export const SMOKE_PUFFS = 18;
const LIFE = 9;
const RISE = 7;
const DRIFT = 6;

/** Share of chimneys with a fire lit (picked by position, so a house always smokes or never does). */
export const SMOKING_SHARE = 0.75;

/** Which chimneys smoke: a stable hash of each top's position. */
export function smokingChimneys(tops: readonly THREE.Vector3[]): THREE.Vector3[] {
  return tops.filter((t) => {
    const h = Math.sin(t.x * 12.9898 + t.z * 78.233) * 43758.5453;
    return h - Math.floor(h) < SMOKING_SHARE;
  });
}

export function createChimneySmoke(tops: readonly THREE.Vector3[]): THREE.InstancedMesh | undefined {
  if (!tops.length) return undefined;
  const count = tops.length * SMOKE_PUFFS;
  const base = new Float32Array(count * 3);
  const seed = new Float32Array(count);
  tops.forEach((t, c) => {
    const offset = (Math.sin(t.x * 3.1 + t.z * 1.7) * 0.5 + 0.5) * 0.9;
    for (let i = 0; i < SMOKE_PUFFS; i++) {
      const k = c * SMOKE_PUFFS + i;
      base.set([t.x, t.y, t.z], k * 3);
      // Evenly spread through the puff's life, with a per-chimney offset so chimneys do not puff in step.
      seed[k] = fract1(i / SMOKE_PUFFS + offset);
    }
  });
  const origin = instancedBufferAttribute<'vec3'>(new THREE.InstancedBufferAttribute(base, 3), 'vec3');
  const phase = instancedBufferAttribute<'float'>(new THREE.InstancedBufferAttribute(seed, 1), 'float');
  const m = new THREE.SpriteNodeMaterial({ transparent: true, depthWrite: false });
  const life = fract(time.div(LIFE).add(phase));
  // Rises quickly at first, then slows and spreads as the wind takes it.
  const up = float(1).sub(float(1).sub(life).pow(1.6)).mul(RISE);
  const lean = life.pow(1.5).mul(DRIFT);
  const wob = sin(time.mul(0.7).add(phase.mul(40)))
    .mul(life)
    .mul(0.5);
  m.positionNode = origin.add(vec3(lean.mul(WIND_DIR[0]).add(wob), up, lean.mul(WIND_DIR[1]).sub(wob.mul(0.6))));
  m.scaleNode = mix(float(0.6), float(4.4), life.pow(0.7));
  m.rotationNode = phase.mul(6.28).add(time.mul(0.1));
  // A soft round puff, broken up by noise so it reads as smoke, not a disc.
  const d = uv().sub(0.5).length().mul(2);
  const puff = float(1).sub(smoothstep(0.35, 1, d));
  const grain = mx_noise_float(
    uv()
      .mul(3)
      .add(vec2(phase.mul(17), life.mul(2))),
  )
    .mul(0.5)
    .add(0.5);
  const fade = smoothstep(0, 0.08, life).mul(float(1).sub(smoothstep(0.45, 1, life)));
  m.opacityNode = puff.mul(grain).mul(fade).mul(0.38);
  // Pale grey by day, dim at night; a touch of the sky's horizon colour.
  m.colorNode = mix(vec3(0.05, 0.05, 0.06), mix(vec3(0.66, 0.66, 0.68), skyLight.horizon, 0.25), skyLight.sunVis);
  const mesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1), m, count);
  mesh.name = 'chimney-smoke';
  mesh.frustumCulled = false;
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  mesh.renderOrder = 2;
  return mesh;
}

function fract1(v: number): number {
  return v - Math.floor(v);
}
