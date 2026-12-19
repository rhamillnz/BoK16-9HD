import * as THREE from 'three/webgpu';
import {
  abs,
  cameraPosition,
  cos,
  float,
  instancedBufferAttribute,
  mix,
  mod,
  sin,
  smoothstep,
  step,
  time,
  uv,
  vec2,
  vec3,
} from 'three/tsl';
import { skyLight } from './skyUniforms';
import { dryAir } from './weatherUniforms';

/**
 * Birds (the new look): a few small flocks wheel high over every outdoor zone, dark against the sky, gliding and
 * now and then beating their wings. Each flock circles a centre that wraps round the camera, so some are always
 * somewhere overhead; one instanced sprite mesh, the wings drawn in the shader as a flapping V; gone at night.
 */

export const FLOCKS = 6;
export const BIRDS_PER_FLOCK = 7;
/** Half-width of the box the flock centres wrap round the camera in, and the height band they fly in. */
const BOX = 160;
const LOW = 12;
const HIGH = 28;
/** No flock wheels closer than this, so they stay out over the land, low on the sky. */
const NEAR = 40;

export function createBirds(flocks = FLOCKS, perFlock = BIRDS_PER_FLOCK): THREE.InstancedMesh {
  const count = flocks * perFlock;
  const seed = new Float32Array(count * 4);
  let n = 11;
  const rnd = () => ((n = (n * 16807) % 2147483647) - 1) / 2147483646;
  const flockSeeds = Array.from({ length: flocks }, () => [rnd(), rnd(), rnd()]);
  for (let i = 0; i < count; i++) {
    const f = flockSeeds[Math.floor(i / perFlock)]!;
    // Flock x, flock z, flock height/turn, and the bird's own place in the flock.
    seed.set([f[0]!, f[1]!, f[2]!, rnd()], i * 4);
  }
  const s = instancedBufferAttribute<'vec4'>(new THREE.InstancedBufferAttribute(seed, 4), 'vec4');
  const m = new THREE.SpriteNodeMaterial({ transparent: true, alphaTest: 0.5, fog: true });
  const span = float(BOX * 2);
  // The flock's centre, drifting slowly downwind and wrapped round the camera.
  const cx = mod(s.x.mul(span).add(time.mul(0.6)).sub(cameraPosition.x), span).sub(BOX);
  const cz = mod(s.y.mul(span).add(time.mul(0.4)).sub(cameraPosition.z), span).sub(BOX);
  // Each bird wheels round it, a little behind or ahead of the others, in a wide loose circle.
  const radius = s.z.mul(12).add(14).add(s.w.mul(6));
  const ang = time
    .mul(float(0.12).add(s.z.mul(0.08)))
    .add(s.w.mul(1.4))
    .add(s.x.mul(40));
  const height = s.z
    .mul(HIGH - LOW)
    .add(LOW)
    .add(sin(ang.mul(2).add(s.w.mul(9))).mul(2.5))
    .add(s.w.mul(3));
  m.positionNode = vec3(
    cameraPosition.x.add(cx).add(cos(ang).mul(radius)),
    cameraPosition.y.add(height),
    cameraPosition.z.add(cz).add(sin(ang).mul(radius)),
  );
  // Bursts of wingbeats between long glides.
  const beating = smoothstep(0.3, 0.6, sin(time.mul(0.5).add(s.w.mul(20))));
  const beat = sin(time.mul(float(9).add(s.w.mul(3))).add(s.w.mul(30)));
  const lift = mix(float(0.25), beat.mul(0.55), beating);
  m.scaleNode = vec2(float(1.2), float(0.65));
  // A V: each wing a thin bar from the body out to the tip, raised or lowered by the beat.
  const p = uv().sub(0.5).mul(2);
  const x = abs(p.x);
  const wingY = x.mul(lift).sub(x.mul(x).mul(0.25));
  const thick = float(0.16).mul(float(1).sub(x.mul(0.6)));
  const wing = step(abs(p.y.sub(wingY)), thick).mul(step(x, float(0.95)));
  const body = step(vec2(p.x.mul(2.2), p.y.add(0.05)).length(), float(0.22));
  const shape = wing.max(body);
  const away = vec2(cx, cz).length();
  const fade = float(1)
    .sub(smoothstep(BOX * 0.75, BOX, away))
    .mul(step(NEAR, away));
  m.colorNode = vec3(0.035, 0.035, 0.04);
  m.opacityNode = shape
    .mul(step(0.5, fade))
    .mul(smoothstep(0.2, 0.45, skyLight.sunVis))
    .mul(dryAir);
  const mesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1), m, count);
  mesh.name = 'birds';
  mesh.frustumCulled = false;
  return mesh;
}
