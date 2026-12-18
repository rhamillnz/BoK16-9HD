import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import { fenceGeometry, hedgeGeometry, milestoneGeometry, roadPropMeshes, shrineGeometry } from './roadPropMeshes';
import { FENCE_LENGTH, type RoadProp } from './roadProps';

const bounds = (g: THREE.BufferGeometry) => {
  g.computeBoundingBox();
  return g.boundingBox!;
};

describe('road prop geometry', () => {
  it('stands on the ground, a little sunk, at sensible sizes', () => {
    const fence = bounds(fenceGeometry());
    expect(fence.max.x - fence.min.x).toBeCloseTo(FENCE_LENGTH + 0.05, 6);
    expect(fence.min.y).toBeLessThan(0);
    expect(fence.max.y).toBeGreaterThan(0.9);
    const hedge = bounds(hedgeGeometry());
    expect(hedge.min.y).toBeCloseTo(-0.1, 6);
    expect(hedge.max.y).toBeGreaterThan(1.1);
    expect(hedge.max.x - hedge.min.x).toBeGreaterThan(FENCE_LENGTH);
    const mile = bounds(milestoneGeometry());
    expect(mile.max.y).toBeLessThan(0.8);
    expect(mile.min.y).toBeLessThan(0);
    const shrine = shrineGeometry();
    expect(bounds(shrine.wood).max.y).toBeGreaterThan(bounds(shrine.stone).max.y);
  });
});

describe('roadPropMeshes', () => {
  it('makes one instanced mesh per kind and material, placing each prop on the ground', () => {
    const props: RoadProp[] = [
      { kind: 'fence', x: 1, z: 2, angle: 0 },
      { kind: 'fence', x: 5, z: 2, angle: 0 },
      { kind: 'shrine', x: -3, z: 0, angle: 1 },
    ];
    const mat = new THREE.MeshStandardMaterial();
    const meshes = roadPropMeshes(props, () => 7, { wood: mat, stone: mat, hedge: mat });
    expect(meshes.map((m) => [m.name, m.count])).toEqual([
      ['roadprop:fence', 2],
      ['roadprop:shrine', 1],
      ['roadprop:shrine', 1],
    ]);
    const m = new THREE.Matrix4();
    meshes[0]!.getMatrixAt(1, m);
    expect(m.elements[12]).toBeCloseTo(5, 6);
    expect(m.elements[13]).toBeCloseTo(6.96, 6);
  });
});
