import * as THREE from 'three/webgpu';
import { cameraPosition, float, instancedBufferAttribute, mod, sin, smoothstep, time, uv, vec3 } from 'three/tsl';
import { skyLight } from './skyUniforms';
import { WIND_DIR } from './windField';

/**
 * Blowing dust on barren ground (the new look): fine grit streaming low over the plain downwind. The
 * motes live in a box that wraps round the camera, so a fixed number cover wherever the party walks; one instanced
 * sprite mesh, animated wholly on the GPU.
 */

export const DUST_MOTES = 1600;
/** Half-width of the box round the camera, and how fast the dust blows (render units/s). */
const BOX = 36;
const SPEED = 4.5;

/** How the motes move: blown along the ground (default) or floating slowly through still air (caves). */
export interface DustStyle {
  count?: number;
  /** Mean drift speed, render units/s. */
  speed?: number;
  /** Height band the grit spreads over above the ground. */
  lift?: number;
  /**
   * Whether some motes are soft wisps of haze instead of fine grit. Off by default: as single sprites they read as
   * round pale blobs, not haze.
   */
  wisps?: boolean;
}

/** Slow motes hanging in the still air underground. */
export const CAVE_DUST: DustStyle = { count: 900, speed: 0.25, lift: 2.6, wisps: false };

export function createWindDust(
  tint: THREE.Color,
  { count = DUST_MOTES, speed: drift = SPEED, lift = 0.9, wisps = false }: DustStyle = {},
): THREE.InstancedMesh {
  const seeds = new Float32Array(count * 4);
  let s = 1;
  const rnd = () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
  for (let i = 0; i < count; i++) seeds.set([rnd(), rnd(), rnd(), rnd()], i * 4);
  const k = instancedBufferAttribute<'vec4'>(new THREE.InstancedBufferAttribute(seeds, 4), 'vec4');
  const m = new THREE.SpriteNodeMaterial({ transparent: true, depthWrite: false });
  const span = float(BOX * 2);
  const speed = k.w.mul(0.6).add(0.7).mul(drift);
  // Each mote's place in the box, carried downwind and wrapped round the camera.
  const along = time.mul(speed);
  const local = vec3(
    mod(k.x.mul(span).add(along.mul(WIND_DIR[0])).sub(cameraPosition.x), span).sub(BOX),
    0,
    mod(k.y.mul(span).add(along.mul(WIND_DIR[1])).sub(cameraPosition.z), span).sub(BOX),
  );
  const x = cameraPosition.x.add(local.x);
  const z = cameraPosition.z.add(local.z);
  // Skimming the ground: grit near the soil, a few wisps higher, bobbing on gusts.
  const wisp = wisps ? smoothstep(0.82, 0.9, k.z) : float(0);
  const height = k.z
    .mul(lift)
    .add(wisp.mul(1.2))
    .add(sin(time.mul(1.3).add(k.x.mul(40))).mul(0.15));
  m.positionNode = vec3(x, cameraPosition.y.sub(1.6).add(height), z);
  m.scaleNode = float(0.035).add(wisp.mul(3.4)).add(k.w.mul(0.05));
  // Fade at the box edge so wrapping never pops, and thin out with distance.
  const edge = float(1).sub(smoothstep(BOX * 0.6, BOX, local.xz.length()));
  const d = uv().sub(0.5).length().mul(2);
  const puff = float(1)
    .sub(smoothstep(0, 1, d))
    .pow(wisp.mul(1.5).add(1));
  const alpha = puff.mul(edge).mul(float(0.7).sub(wisp.mul(0.6)));
  m.colorNode = vec3(tint.r, tint.g, tint.b).mul(skyLight.sunVis.mul(0.45).add(0.15));
  m.opacityNode = alpha;
  const mesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1), m, count);
  mesh.name = 'wind-dust';
  mesh.frustumCulled = false;
  mesh.renderOrder = 2;
  return mesh;
}
