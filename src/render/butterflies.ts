import * as THREE from 'three/webgpu';
import {
  abs,
  cameraPosition,
  mod,
  cos,
  float,
  instancedBufferAttribute,
  max,
  mix,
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
 * Butterflies (the new look): by day white, yellow, orange and blue butterflies flutter over the meadows round the
 * party. A fixed flock wraps round the camera, each on its own wandering loop; one instanced sprite mesh per green
 * zone: the wings are drawn in the shader and the flap squeezes the sprite's width; hidden at night and in rain.
 */

/** How many butterflies flutter round the party, and the half-width of the box they wrap round the camera in. */
export const BUTTERFLIES = 30;
const BOX = 20;
/** No butterfly comes closer to the camera than this (render units). */
const NEAR = 7;

const COLOURS = [
  [0.95, 0.93, 0.85], // cabbage white
  [0.95, 0.82, 0.25], // brimstone
  [0.9, 0.45, 0.1], // orange tip / small tortoiseshell
  [0.35, 0.5, 0.9], // blue
] as const;

export function createButterflies(count = BUTTERFLIES): THREE.InstancedMesh {
  const seed = new Float32Array(count * 3);
  const tint = new Float32Array(count * 3);
  let n = 7;
  const rnd = () => ((n = (n * 16807) % 2147483647) - 1) / 2147483646;
  for (let i = 0; i < count; i++) {
    const r = rnd();
    seed.set([r, rnd(), rnd()], i * 3);
    // Mostly whites and yellows, some orange, a few blue.
    tint.set(COLOURS[r < 0.4 ? 0 : r < 0.7 ? 1 : r < 0.9 ? 2 : 3], i * 3);
  }
  const s3 = instancedBufferAttribute<'vec3'>(new THREE.InstancedBufferAttribute(seed, 3), 'vec3');
  const k = s3.x;
  const colour = instancedBufferAttribute<'vec3'>(new THREE.InstancedBufferAttribute(tint, 3), 'vec3');
  const m = new THREE.SpriteNodeMaterial({ transparent: true, alphaTest: 0.5 });
  // A wide wandering loop with quick, jerky flutters on top.
  const t = time.mul(k.mul(0.2).add(0.18)).add(k.mul(80));
  const wander = vec3(
    sin(t)
      .mul(3.5)
      .add(sin(t.mul(3.1)).mul(0.8))
      .add(sin(time.mul(7).add(k.mul(9))).mul(0.12)),
    sin(t.mul(2.2))
      .mul(0.4)
      .add(s3.y.mul(1.6))
      .add(0.6)
      .add(abs(sin(time.mul(5.5).add(k.mul(20)))).mul(0.18)),
    cos(t.mul(0.8))
      .mul(3.5)
      .add(cos(t.mul(2.7)).mul(0.7)),
  );
  // Home spots spread through a box that wraps round the camera, so a few are always near the party.
  const span = float(BOX * 2);
  const hx = mod(s3.y.mul(span).sub(cameraPosition.x), span).sub(BOX);
  const hz = mod(s3.z.mul(span).sub(cameraPosition.z), span).sub(BOX);
  m.positionNode = vec3(cameraPosition.x.add(hx), cameraPosition.y.sub(1.6), cameraPosition.z.add(hz)).add(wander);
  const reach = vec2(hx, hz).length();
  // Fade at the box edge, and keep clear of the camera (where it actually is, loop included) so none looms large.
  const near = vec2(hx.add(wander.x), hz.add(wander.z)).length();
  const fade = float(1)
    .sub(smoothstep(BOX * 0.7, BOX, reach))
    .mul(step(NEAR, near));
  const flap = abs(sin(time.mul(k.mul(6).add(14)).add(k.mul(50))))
    .mul(0.85)
    .add(0.15);
  m.scaleNode = vec2(flap.mul(0.42), float(0.32));
  // Wings: an upper and a lower lobe each side of a thin body.
  const p = uv().sub(0.5).mul(2);
  const x = abs(p.x);
  const upper = vec2(x.sub(0.5), p.y.sub(0.2)).length();
  const lower = vec2(x.sub(0.38), p.y.add(0.38)).length();
  const wing = max(step(upper, float(0.48)), step(lower, float(0.34)));
  const body = step(x, float(0.07)).mul(step(abs(p.y), float(0.6)));
  const shape = max(wing, body);
  // Darker wing edges and body.
  const edge = smoothstep(0.3, 0.48, upper).mul(step(upper, float(0.48)));
  m.colorNode = mix(colour, colour.mul(0.25), max(edge.mul(0.7), body)).mul(0.8);
  const day = smoothstep(0.25, 0.5, skyLight.sunVis);
  m.opacityNode = shape.mul(day).mul(step(0.5, fade)).mul(dryAir);
  const mesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1), m, count);
  mesh.name = 'butterflies';
  mesh.frustumCulled = false;
  return mesh;
}
