import * as THREE from 'three/webgpu';
import {
  abs,
  attribute,
  cameraPosition,
  float,
  fract,
  max,
  mix,
  normalize,
  positionGeometry,
  sin,
  smoothstep,
  time,
  uniform,
  vec2,
  vec3,
} from 'three/tsl';
import type { GroundSampler } from './grassMath';
import { WIND_DIR, gustNode } from './windField';

/**
 * Ground life (?pbr=1): a few leaves tumbling down (pollen motes are supported but off: twice read as confetti), in a box around the spot the
 * camera looks at. One static mesh: the vertex shader places and moves every mote (drifting downwind, pushed by the
 * gusts of windField.ts, wrapped in world space so they stay put as the view moves), so the CPU only finds the
 * view's ground point each frame.
 */
export const POLLEN = 0;
export const LEAVES = 24;
/** Side of the box the motes live in (world units). */
export const MOTE_BOX = 34;
/** Height leaves fall from, above the ground at the view's focus. */
const LEAF_DROP = 4.5;

/**
 * Where a ray first meets the ground, marching in `step`s up to `max` (null when it never does, e.g. looking at the
 * sky). Coarse, but the motes only need a box near the view's centre.
 */
export function rayGround(
  origin: { x: number; y: number; z: number },
  dir: { x: number; y: number; z: number },
  ground: (x: number, z: number) => number | null,
  step = 2,
  maxDist = 240,
): { x: number; y: number; z: number } | null {
  for (let d = step; d <= maxDist; d += step) {
    const x = origin.x + dir.x * d;
    const y = origin.y + dir.y * d;
    const z = origin.z + dir.z * d;
    const g = ground(x, z);
    if (g !== null && y <= g) return { x, y: g, z };
  }
  return null;
}

/** Mote geometry: one diamond per mote, with a seed (x, y, z random, w = 1 for a leaf) on its four corners. */
export function moteGeometry(pollen = POLLEN, leaves = LEAVES): THREE.BufferGeometry {
  const n = pollen + leaves;
  const positions = new Float32Array(n * 4 * 3);
  const seeds = new Float32Array(n * 4 * 4);
  const index = new Uint32Array(n * 6);
  let s = 424242;
  const rnd = () => (s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296;
  const corners = [0, -1, 1, 0, -1, 0, 0, 1];
  for (let i = 0; i < n; i++) {
    const seed = [rnd(), rnd(), rnd(), i < pollen ? 0 : 1];
    for (let v = 0; v < 4; v++) {
      positions.set([corners[v * 2]!, corners[v * 2 + 1]!, 0], (i * 4 + v) * 3);
      seeds.set(seed, (i * 4 + v) * 4);
    }
    index.set([i * 4, i * 4 + 1, i * 4 + 2, i * 4 + 2, i * 4 + 1, i * 4 + 3], i * 6);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('seed', new THREE.BufferAttribute(seeds, 4));
  geometry.setIndex(new THREE.BufferAttribute(index, 1));
  return geometry;
}

export function createDriftMotes(ground: GroundSampler): THREE.Mesh {
  const focus = uniform(new THREE.Vector3());
  const seed = attribute<'vec4'>('seed', 'vec4');
  const corner = positionGeometry;
  const leaf = seed.w;
  const t = time;
  const speed = mix(float(0.5), float(1.3), leaf).div(MOTE_BOX);
  const wrap = (u: THREE.Node<'float'>, c: THREE.Node<'float'>) =>
    c.add(
      fract(u.sub(c.div(MOTE_BOX)))
        .sub(0.5)
        .mul(MOTE_BOX),
    );
  const bx = wrap(seed.x.add(t.mul(speed).mul(WIND_DIR[0])), focus.x);
  const bz = wrap(seed.z.mul(7.31).add(seed.x.mul(3.7)).add(t.mul(speed).mul(WIND_DIR[1])), focus.z);
  const gust = gustNode(bx, bz, t);
  const push = gust.mul(mix(float(0.8), float(1.6), leaf));
  const px = bx.add(push.mul(WIND_DIR[0]));
  const pz = bz.add(push.mul(WIND_DIR[1]));
  // Pollen hangs and bobs; leaves fall from LEAF_DROP to the ground and start again.
  const fall = fract(t.mul(0.11).add(seed.y));
  const pollenY = seed.y
    .mul(2.6)
    .add(0.4)
    .add(sin(t.mul(0.7).add(seed.x.mul(40))).mul(0.3));
  const leafY = float(1).sub(fall).mul(LEAF_DROP).add(0.08);
  const py = focus.y.add(mix(pollenY, leafY, leaf)).add(gust.mul(0.4));

  // Face the camera across, stand upright; leaves tumble (their width swings through zero).
  const away = normalize(vec2(px.sub(cameraPosition.x), pz.sub(cameraPosition.z)).add(vec2(0.0001, 0)));
  const right = vec2(away.y.negate(), away.x);
  const tumble = mix(float(1), sin(t.mul(4.5).add(seed.z.mul(30))), leaf);
  const size = mix(float(0.03), float(0.1), leaf);
  const w = corner.x
    .mul(size)
    .mul(tumble)
    .mul(mix(float(1), float(0.4), leaf));
  // Leaves are long and narrow; pollen a soft round speck (its diamond faded from the centre out).
  const h = corner.y.mul(size).mul(mix(float(1), float(1.4), leaf));

  const material = new THREE.MeshBasicNodeMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide });
  material.positionNode = vec3(px.add(right.x.mul(w)), py.add(h), pz.add(right.y.mul(w)));
  const pollenColour = vec3(0.95, 0.88, 0.66);
  const leafColour = mix(vec3(0.11, 0.13, 0.04), vec3(0.17, 0.1, 0.04), seed.z);
  material.colorNode = mix(pollenColour, leafColour, leaf);
  // Fade at the box's edge and as a leaf lands, so nothing pops.
  const edge = max(abs(px.sub(focus.x)), abs(pz.sub(focus.z)));
  const boxFade = float(1).sub(smoothstep(MOTE_BOX * 0.36, MOTE_BOX * 0.48, edge));
  const landFade = mix(float(1), float(1).sub(smoothstep(0.9, 1, fall)), leaf);
  const radial = vec2(corner.x, corner.y).length();
  const soft = mix(float(1).sub(smoothstep(0.1, 0.75, radial)), float(1), leaf);
  material.opacityNode = boxFade
    .mul(landFade)
    .mul(soft)
    .mul(mix(float(0.35), float(0.85), leaf));

  const mesh = new THREE.Mesh(moteGeometry(), material);
  mesh.name = 'drift-motes';
  mesh.frustumCulled = false;
  mesh.renderOrder = 9;
  const dir = new THREE.Vector3();
  mesh.onBeforeRender = (_r, _s, camera) => {
    camera.getWorldDirection(dir);
    const hit = rayGround(camera.position, dir, ground);
    if (hit) focus.value.set(hit.x, hit.y, hit.z);
  };
  return mesh;
}

/** Drift motes are opt-in (`?motes=1`): checks read them as confetti. */
export function driftMotesRequested(search = typeof location === 'undefined' ? '' : location.search): boolean {
  return new URLSearchParams(search).get('motes') === '1';
}
