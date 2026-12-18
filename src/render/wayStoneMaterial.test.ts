import { describe, expect, it, vi } from 'vitest';
import * as THREE from 'three/webgpu';
import { isWayStone, useWayStoneMaterials } from './wayStoneMaterial';

// The scan maps load through the DOM; plain textures stand in for them here.
vi.mock('./pbrRock', async (actual) => ({
  ...(await actual<typeof import('./pbrRock')>()),
  loadRockMaps: () => ({ basecolor: new THREE.Texture(), roughness: new THREE.Texture(), height: new THREE.Texture() }),
}));

describe('isWayStone', () => {
  it('matches the sign and signpost models only', () => {
    for (const n of ['sign1', 'sign4', 'signpost']) expect(isWayStone(n)).toBe(true);
    for (const n of ['sign_board', 'design', 'tstone1', 'house']) expect(isWayStone(n)).toBe(false);
  });
});

describe('useWayStoneMaterials', () => {
  it('swaps standard materials once per source and leaves others alone', () => {
    const stone = new THREE.MeshStandardMaterial({ name: 'stone' });
    const basic = new THREE.MeshBasicMaterial();
    const g = new THREE.BoxGeometry();
    const scene = new THREE.Group();
    const a = new THREE.Mesh(g, stone);
    const b = new THREE.Mesh(g, stone);
    const c = new THREE.Mesh(g, basic);
    scene.add(a, b, c);
    useWayStoneMaterials(scene);
    expect(a.material).not.toBe(stone);
    expect((a.material as THREE.Material).name).toBe('waystone:stone');
    expect(b.material).toBe(a.material);
    expect(c.material).toBe(basic);
  });
});
