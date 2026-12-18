import * as THREE from 'three/webgpu';
import {
  Fn,
  abs,
  atan,
  clamp,
  cos,
  exp,
  float,
  length,
  mx_fractal_noise_float,
  pow,
  sin,
  smoothstep,
  time,
  uniform,
  uv,
  vec3,
  vec4,
} from 'three/tsl';

/**
 * A molten impact crater (?pbr=1 test of a spell effect in TSL): a ground decal where cracks race out from the point
 * of a heavy blow and glow gold, a bright ring runs ahead of them, then everything cools and fades. A port of the
 * crater decal from Nightglass Afterstrike's "Fault Engine" (MIT, (c) Kevin Ngo; GLSL in
 * source/fx/glsl/crater.frag.glsl): same shape functions, rewritten as TSL nodes with three's fractal noise.
 */

/** Seconds from the hit until the decal has faded out completely. */
export const CRATER_LIFE = 2.48;
/** Seconds until the scorch under the cracks has faded too. */
export const SCORCH_LIFE = 3.2;
/** Decal side in the effect's own units; `size` scales it to the world. */
const SPAN = 15.6;

/** CPU mirrors of the shader's shape functions (tested; the nodes below follow them). */
export const sat = (x: number) => Math.min(1, Math.max(0, x));
const smooth = (a: number, b: number, x: number) => {
  const t = sat((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};
/** 1 below a, 0 above b, smooth between. */
export const inv = (a: number, b: number, x: number) => 1 - smooth(a, b, x);
/** Opens between a and b, closes between c and d. */
export const gate = (a: number, b: number, c: number, d: number, t: number) => smooth(a, b, t) * inv(c, d, t);
export const bell = (x: number) => Math.exp(-x * x);
export const ease = (x: number) => 1 - Math.pow(1 - sat(x), 3);
/** Heat to colour: deep orange, turning yellow-white as it climbs. */
export const gold = (e: number): [number, number, number] => [
  e + e * e * 0.21,
  0.126 * e + 0.73 * e * e * 0.21,
  0.009 * e + 0.32 * e * e * 0.21,
];

/** The decal's overall opacity envelope at `h` seconds after the hit (no noise: the ring and edge terms only). */
export function craterFade(h: number): number {
  return smooth(-0.016, 0.073, h) * inv(1.68, CRATER_LIFE, h);
}

const invN = (a: number | THREE.Node<'float'>, b: number | THREE.Node<'float'>, x: THREE.Node<'float'>) =>
  float(1).sub(smoothstep(a, b, x));
const bellN = (x: THREE.Node<'float'>) => exp(x.mul(x).negate());
const easeN = (x: THREE.Node<'float'>) => float(1).sub(pow(float(1).sub(clamp(x, 0, 1)), 3));
const goldN = (e: THREE.Node<'float'>) =>
  vec3(1, 0.126, 0.009)
    .mul(e)
    .add(vec3(1, 0.73, 0.32).mul(e.mul(e).mul(0.21)));

export interface ImpactCrater {
  mesh: THREE.Mesh;
  /** Starts the effect now (scene time, the same clock as TSL `time`). */
  strike(at: number): void;
}

/** A crater decal `size` world units across, lying flat; place `mesh` on the ground and call strike(). */
export function createImpactCrater(size = 8, gain = 1.6): ImpactCrater {
  const hit = uniform(-100);
  const m = new THREE.MeshBasicNodeMaterial({ transparent: true, depthWrite: false });
  m.polygonOffset = true;
  m.polygonOffsetFactor = -4;
  m.colorNode = Fn(() => {
    const p = uv().sub(0.5).mul(SPAN);
    const r = length(p);
    const h = time.sub(hit);
    const n = mx_fractal_noise_float(vec3(p.mul(3.1 / 4), float(0.5)), 3)
      .mul(0.5)
      .add(0.5);
    const grit = mx_fractal_noise_float(vec3(p.mul(11 / 4).add(n), float(2.5)), 3)
      .mul(0.5)
      .add(0.5);
    const edge = n.sub(0.51).mul(0.73).add(3.71);
    const ring = bellN(r.sub(3.04).add(n.sub(0.5).mul(0.29)).mul(8.6));
    const leading = smoothstep(-2.6, -2.49, h).mul(invN(-0.21, 0.04, h));
    const impact = smoothstep(-0.016, 0.073, h);
    const front = easeN(h.add(0.016).mul(2.4)).mul(7.68);
    const speed = float(1).sub(smoothstep(front, front.add(0.62), r));
    const ang = atan(p.y, p.x);
    const bend = sin(ang.mul(4))
      .mul(0.71)
      .add(cos(ang.mul(6)).mul(0.62));
    const dist = abs(sin(ang.mul(7).add(bend).add(n.mul(3.2)).add(grit.mul(1.4)).add(r.mul(0.35))));
    const cracks = bellN(dist.mul(16)).add(bellN(dist.mul(3.57)).mul(0.12));
    const inside = abs(n.sub(0.45));
    const heat = cracks
      .mul(2.36)
      .add(
        bellN(inside.mul(32))
          .add(0.31)
          .mul(grit)
          .mul(invN(0.56, 2.41, r)),
      )
      .mul(impact)
      .mul(invN(0.34, 2.33, h))
      .mul(speed)
      .mul(grit.mul(1.22).add(0.67));
    const c = goldN(heat)
      .add(goldN(ring.mul(leading).mul(grit.add(0.21))).mul(0.92))
      .mul(gain);
    const alpha = impact
      .mul(speed)
      .mul(invN(edge, edge.add(0.39), r))
      .mul(invN(1.68, CRATER_LIFE, h));
    const a = clamp(leading.mul(ring.add(invN(1.1, 3.41, r).mul(0.64))).add(alpha), 0, 1);
    // A scorched, broken bowl under the cracks (BaK addition): the ground goes dark where the blow landed, and the
    // scorch lingers a little after the glow has cooled.
    const scorch = impact
      .mul(invN(edge.sub(0.9), edge.add(0.5), r.add(grit.sub(0.5).mul(1.6))))
      .mul(invN(1.9, SCORCH_LIFE, h))
      .mul(0.85);
    const base = vec3(0.035, 0.026, 0.02).mul(grit.mul(0.8).add(0.6));
    const glowAmt = clamp(heat.add(ring.mul(leading)), 0, 1);
    const cover = clamp(scorch.add(a.mul(glowAmt)), 0, 1);
    return vec4(base.mul(float(1).sub(glowAmt)).add(c), cover);
  })();
  const geometry = new THREE.PlaneGeometry(size, size);
  geometry.rotateX(-Math.PI / 2);
  const mesh = new THREE.Mesh(geometry, m);
  mesh.name = 'impact-crater';
  mesh.renderOrder = 2;
  return {
    mesh,
    strike(at) {
      hit.value = at;
    },
  };
}
