import * as THREE from 'three/webgpu';
import { describe, expect, it } from 'vitest';
import { createSlotMaterial } from './slotMaterial';

describe('slot material (new look)', () => {
  it('keeps the image, cut-out and two-sided, with relief and roughness from its brightness', () => {
    const m = createSlotMaterial(new THREE.Texture());
    expect(m.alphaTest).toBe(0.5);
    expect(m.side).toBe(THREE.DoubleSide);
    expect(m.colorNode).toBeTruthy();
    expect(m.normalNode).toBeTruthy();
    expect(m.roughnessNode).toBeTruthy();
  });
  it('lays a stone-floor scan over floors when given one', () => {
    const t = () => new THREE.Texture();
    const floor = { basecolor: t(), height: t(), roughness: t(), ao: t() };
    const m = createSlotMaterial(new THREE.Texture(), floor);
    expect(m.colorNode).toBeTruthy();
    expect(m.normalNode).toBeTruthy();
    expect(m.roughnessNode).toBeTruthy();
  });
  it('lays a rock scan over walls and ceilings as well when given one', () => {
    const t = () => new THREE.Texture();
    const maps = () => ({ basecolor: t(), height: t(), roughness: t(), ao: t() });
    const floorOnly = createSlotMaterial(new THREE.Texture(), maps());
    const both = createSlotMaterial(new THREE.Texture(), maps(), maps());
    expect(both.colorNode).toBeTruthy();
    expect(both.colorNode).not.toBe(floorOnly.colorNode);
  });
  it('falls back to a plain rough surface without an image', () => {
    const m = createSlotMaterial(null);
    expect(m.roughness).toBe(0.9);
    expect(m.colorNode).toBeNull();
  });
});
