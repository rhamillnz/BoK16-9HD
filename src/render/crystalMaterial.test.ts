import * as THREE from 'three/webgpu';
import { describe, expect, it } from 'vitest';
import { CRYSTAL_ROUGHNESS, isCrystalModel, useCrystalMaterials } from './crystalMaterial';

describe('crystal material (new look)', () => {
  it('knows the crystal models', () => {
    expect(isCrystalModel('cryst3a')).toBe(true);
    expect(isCrystalModel('cryst6')).toBe(true);
    expect(isCrystalModel('crystalball')).toBe(false);
    expect(isCrystalModel('rockpile')).toBe(false);
  });

  it('swaps in one glassy material per source, keeping it two-sided', () => {
    const src = new THREE.MeshStandardMaterial({ color: 0x3060ff, emissive: 0x102040, side: THREE.DoubleSide });
    const geo = new THREE.ConeGeometry(0.3, 2, 6).translate(0, 1, 0);
    const scene = new THREE.Group();
    scene.add(new THREE.Mesh(geo, src), new THREE.Mesh(geo, src));
    useCrystalMaterials(scene);
    const [a, b] = scene.children as THREE.Mesh[];
    const m = a!.material as THREE.MeshStandardNodeMaterial;
    expect(m).toBe(b!.material);
    expect(m.roughness).toBe(CRYSTAL_ROUGHNESS);
    expect(m.side).toBe(THREE.DoubleSide);
    expect(m.emissiveNode).toBeTruthy();
  });
});
