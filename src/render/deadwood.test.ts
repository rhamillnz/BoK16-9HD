import * as THREE from 'three/webgpu';
import { describe, expect, it } from 'vitest';
import { DEADWOOD_SHARE, deadwoodMeshes, deadwoodPlacements } from './deadwood';

describe('deadwood', () => {
  const trunks = Array.from({ length: 400 }, (_, i) => ({ x: (i % 20) * 7.3, z: Math.floor(i / 20) * 6.1 }));

  it('puts a piece by about a quarter of the trees, the same ones every time, on the ground', () => {
    const a = deadwoodPlacements(trunks, () => 2);
    const n = [...a.values()].reduce((s, l) => s + l.length, 0);
    expect(n).toBeGreaterThan(400 * DEADWOOD_SHARE * 0.7);
    expect(n).toBeLessThan(400 * DEADWOOD_SHARE * 1.3);
    expect([...a.keys()].sort()).toEqual(['log1', 'log2', 'stump1']);
    const again = deadwoodPlacements(trunks, () => 2);
    expect(again.get('log1')![0]!.elements).toEqual(a.get('log1')![0]!.elements);
    const p = new THREE.Vector3().setFromMatrixPosition(a.get('stump1')![0]!);
    expect(p.y).toBe(2);
  });

  it('instances every part of a model at each placement', () => {
    const part = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    part.updateMatrixWorld();
    const meshes = deadwoodMeshes([part, part], [new THREE.Matrix4(), new THREE.Matrix4()]);
    expect(meshes).toHaveLength(2);
    expect(meshes[0]!.count).toBe(2);
  });
});
