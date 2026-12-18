import { describe, expect, it, vi } from 'vitest';
import * as THREE from 'three/webgpu';
import { useWaySignMaterials, waySignKind } from './waySignMaterial';

// The scan maps load through the DOM; plain textures stand in for them here.
vi.mock('./pbrRock', async (actual) => ({
  ...(await actual<typeof import('./pbrRock')>()),
  loadRockMaps: () => ({ basecolor: new THREE.Texture(), roughness: new THREE.Texture(), height: new THREE.Texture() }),
}));

describe('waySignKind', () => {
  it('tells the stone markers from the wooden signs, and ignores other models', () => {
    for (const n of ['sign2', 'sign3', 'sign4']) expect(waySignKind(n)).toBe('stone');
    for (const n of ['sign1', 'signpost']) expect(waySignKind(n)).toBe('wood');
    for (const n of ['sign5', 'sign_board', 'design', 'tstone1', 'house']) expect(waySignKind(n)).toBeUndefined();
  });
});

describe('useWaySignMaterials', () => {
  it('swaps standard materials once per source and leaves others alone', () => {
    const stone = new THREE.MeshStandardMaterial({ name: 'stone' });
    const basic = new THREE.MeshBasicMaterial();
    const g = new THREE.BoxGeometry();
    const scene = new THREE.Group();
    const a = new THREE.Mesh(g, stone);
    const b = new THREE.Mesh(g, stone);
    const c = new THREE.Mesh(g, basic);
    scene.add(a, b, c);
    useWaySignMaterials(scene, 'stone');
    expect(a.material).not.toBe(stone);
    expect((a.material as THREE.Material).name).toBe('waysign:stone:stone');
    expect(b.material).toBe(a.material);
    expect(c.material).toBe(basic);
    // Wood gets its own material from the same source.
    const d = new THREE.Mesh(g, stone);
    useWaySignMaterials(d, 'wood');
    expect((d.material as THREE.Material).name).toBe('waysign:wood:stone');
  });

  it('keeps a glowing part glowing', () => {
    const lamp = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({ emissive: 0xffcc88 }));
    const plain = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    useWaySignMaterials(lamp, 'wood');
    useWaySignMaterials(plain, 'wood');
    expect((lamp.material as unknown as THREE.MeshStandardNodeMaterial).emissiveNode).toBeTruthy();
    expect((plain.material as unknown as THREE.MeshStandardNodeMaterial).emissiveNode).toBeFalsy();
  });
});
