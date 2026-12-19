import * as THREE from 'three/webgpu';
import { describe, expect, it } from 'vitest';
import { BUILDING_MODELS } from './buildingMaterial';
import { CHIMNEY_TOPS, SMOKE_PUFFS, createChimneySmoke, smokingChimneys } from './chimneySmoke';

describe('chimney smoke', () => {
  it('only names kit buildings, with tops above the ground', () => {
    for (const [name, top] of Object.entries(CHIMNEY_TOPS)) {
      expect(BUILDING_MODELS.has(name)).toBe(true);
      expect(top[1]).toBeGreaterThan(3);
    }
  });

  it('lights most chimneys, the same ones every time', () => {
    const tops = Array.from({ length: 200 }, (_, i) => new THREE.Vector3(i * 7.3, 10, i * -3.1));
    const lit = smokingChimneys(tops);
    expect(lit.length).toBeGreaterThan(120);
    expect(lit.length).toBeLessThan(180);
    expect(smokingChimneys(tops)).toEqual(lit);
  });

  it('makes one instanced mesh with a run of puffs per chimney', () => {
    const mesh = createChimneySmoke([new THREE.Vector3(1, 8, 2), new THREE.Vector3(5, 9, 3)])!;
    expect(mesh.count).toBe(2 * SMOKE_PUFFS);
    expect(mesh.frustumCulled).toBe(false);
    expect(createChimneySmoke([])).toBeUndefined();
  });
});
