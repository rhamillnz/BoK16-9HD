import * as THREE from 'three/webgpu';
import { cos, float, instancedBufferAttribute, mix, pow, sin, smoothstep, time, uv, vec3 } from 'three/tsl';
import { skyLight } from './skyUniforms';
import { snowCover } from './seasonUniforms';
import { dryAir } from './weatherUniforms';

/**
 * Fireflies (the new look): after dusk, small lights drift low round the trees and along the river banks, each on
 * its own slow loop, blinking. One instanced, additive sprite mesh per zone, animated wholly on the GPU; invisible
 * by day.
 */

/** A home spot (render units, on the ground) a firefly wanders round. */
export interface FireflySite {
  x: number;
  y: number;
  z: number;
}

/** Most fireflies a zone gets; sites past this are thinned evenly. */
export const MAX_FIREFLIES = 8000;
const GLOW = new THREE.Color(0.75, 1.0, 0.3);

/** Keeps every k-th site so at most `max` remain (deterministic). */
export function thinSites<T>(sites: readonly T[], max = MAX_FIREFLIES): T[] {
  if (sites.length <= max) return [...sites];
  const step = sites.length / max;
  return Array.from({ length: max }, (_, i) => sites[Math.floor(i * step)]!);
}

export function createFireflies(sites: readonly FireflySite[]): THREE.InstancedMesh | undefined {
  const kept = thinSites(sites);
  if (!kept.length) return undefined;
  const home = new Float32Array(kept.length * 3);
  const seed = new Float32Array(kept.length);
  kept.forEach((s, i) => {
    home.set([s.x, s.y, s.z], i * 3);
    const h = Math.sin(s.x * 12.9898 + s.z * 78.233 + i * 0.37) * 43758.5453;
    seed[i] = h - Math.floor(h);
  });
  const origin = instancedBufferAttribute<'vec3'>(new THREE.InstancedBufferAttribute(home, 3), 'vec3');
  const k = instancedBufferAttribute<'float'>(new THREE.InstancedBufferAttribute(seed, 1), 'float');
  const m = new THREE.SpriteNodeMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  // A slow lazy loop a couple of units across, bobbing between knee and head height.
  const t = time.mul(k.mul(0.25).add(0.15)).add(k.mul(60));
  const wander = vec3(
    sin(t)
      .mul(1.6)
      .add(sin(t.mul(2.3)).mul(0.5)),
    sin(t.mul(1.7)).mul(0.35).add(k.mul(1.2)).add(0.5),
    cos(t.mul(0.9))
      .mul(1.6)
      .add(cos(t.mul(2.9)).mul(0.4)),
  );
  m.positionNode = origin.add(wander);
  m.scaleNode = float(0.55);
  // Blink: mostly dim, glowing up for a moment every few seconds.
  const pulse = pow(
    sin(time.mul(k.mul(0.8).add(0.6)).add(k.mul(30)))
      .mul(0.5)
      .add(0.5),
    float(4),
  );
  const night = float(1).sub(smoothstep(0.08, 0.45, skyLight.sunVis));
  const d = uv().sub(0.5).length().mul(2);
  const glow = float(1)
    .sub(smoothstep(0, 1, d))
    .pow(2.5);
  m.colorNode = vec3(GLOW.r, GLOW.g, GLOW.b).mul(mix(float(0.4), float(3.2), pulse));
  // None over snow (no insects in winter).
  m.opacityNode = glow.mul(night).mul(dryAir).mul(float(1).sub(snowCover));
  const mesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1), m, kept.length);
  mesh.name = 'fireflies';
  mesh.frustumCulled = false;
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  mesh.renderOrder = 3;
  return mesh;
}
