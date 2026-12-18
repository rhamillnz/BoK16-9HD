import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import { treeGenMaterial, useTreeGenMaterials } from './treeGenMaterial';

function leafSource(): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    name: 'leaf',
    map: new THREE.Texture(),
    normalMap: new THREE.Texture(),
    roughnessMap: new THREE.Texture(),
    metalnessMap: new THREE.Texture(),
    aoMap: new THREE.Texture(),
    metalness: 1,
    vertexColors: true,
    alphaTest: 0.43,
  });
}

describe('treeGenMaterial', () => {
  it('keeps colour and cutout but drops metal, occlusion and vertex colours', () => {
    const src = leafSource();
    for (const leaves of [false, true]) {
      const m = treeGenMaterial(src, leaves);
      expect(m.map).toBe(src.map);
      expect(m.alphaTest).toBe(0.43);
      expect(m.metalness).toBe(0);
      expect(m.metalnessMap).toBeNull();
      expect(m.aoMap).toBeNull();
      expect(m.vertexColors).toBe(false);
      expect(m.side).toBe(THREE.DoubleSide);
      expect(m.name).toBe('tg:leaf');
    }
  });

  it('gives bark its normal and roughness maps, and leaves matte cards with wind and glow', () => {
    const src = leafSource();
    const bark = treeGenMaterial(src, false);
    expect(bark.normalMap).toBe(src.normalMap);
    expect(bark.roughnessMap).toBe(src.roughnessMap);
    expect(bark.positionNode).toBeNull();
    const leaf = treeGenMaterial(src, true);
    expect(leaf.normalMap).toBeNull();
    expect(leaf.roughnessMap).toBeNull();
    expect(leaf.positionNode).not.toBeNull();
    expect(leaf.emissiveNode).not.toBeNull();
  });
});

describe('useTreeGenMaterials', () => {
  it('converts each mesh, telling leaves by their _wind attribute, and shares one copy per source material', () => {
    const src = leafSource();
    const leafGeo = new THREE.BufferGeometry();
    leafGeo.setAttribute('_wind', new THREE.BufferAttribute(new Float32Array(4), 4));
    const scene = new THREE.Group();
    const a = new THREE.Mesh(leafGeo, src);
    const b = new THREE.Mesh(leafGeo, src);
    const bark = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshStandardMaterial({ name: 'bark' }));
    scene.add(a, b, bark);
    useTreeGenMaterials(scene);
    const am = a.material as unknown as THREE.MeshStandardNodeMaterial;
    expect(am.name).toBe('tg:leaf');
    expect(am.positionNode).not.toBeNull();
    expect(b.material).toBe(am);
    expect((bark.material as unknown as THREE.MeshStandardNodeMaterial).positionNode).toBeNull();
  });
});
