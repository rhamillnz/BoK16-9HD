import type * as THREE from 'three/webgpu';
import { float, sin, smoothstep } from 'three/tsl';

/**
 * One wind for everything that moves with it under ?pbr=1 (grass, leaves, drifting motes): a steady breeze
 * along WIND_DIR plus gust fronts, wavy bands that travel downwind across the zone. `gustAt` is the CPU twin of
 * `gustNode`, for tests and for anything placed on the CPU.
 */
export const WIND_DIR = [0.8, 0.6] as const;
/** Speed of the gust fronts (world units per second) and their spacing. */
export const GUST_SPEED = 4;
export const GUST_SPACING = 42;
/** How far the fronts bend sideways, and over what length across the wind. */
const BEND = 1.4;
const BEND_LENGTH = 26;

const TAU = Math.PI * 2;

function smooth(e0: number, e1: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0)));
  return t * t * (3 - 2 * t);
}

/** Gust strength 0..1 at world (x, z) and time t. */
export function gustAt(x: number, z: number, t: number): number {
  const along = x * WIND_DIR[0] + z * WIND_DIR[1];
  const across = -x * WIND_DIR[1] + z * WIND_DIR[0];
  const wave = Math.sin(((along - t * GUST_SPEED) / GUST_SPACING) * TAU + BEND * Math.sin(across / BEND_LENGTH));
  const patch = 0.6 + 0.4 * Math.sin(across / (BEND_LENGTH * 0.45) + t * 0.15);
  return smooth(0.35, 1, wave) * patch;
}

/** {@link gustAt} as a TSL node of world x, z and time t. */
export function gustNode(x: THREE.Node<'float'>, z: THREE.Node<'float'>, t: THREE.Node<'float'>): THREE.Node<'float'> {
  const along = x.mul(WIND_DIR[0]).add(z.mul(WIND_DIR[1]));
  const across = x.mul(-WIND_DIR[1]).add(z.mul(WIND_DIR[0]));
  const wave = sin(
    along
      .sub(t.mul(GUST_SPEED))
      .div(GUST_SPACING)
      .mul(TAU)
      .add(sin(across.div(BEND_LENGTH)).mul(BEND)),
  );
  const patch = float(0.6).add(sin(across.div(BEND_LENGTH * 0.45).add(t.mul(0.15))).mul(0.4));
  return smoothstep(0.35, 1, wave).mul(patch);
}
