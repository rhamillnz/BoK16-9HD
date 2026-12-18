import { describe, expect, it } from 'vitest';
import { driftMotesRequested, moteGeometry, rayGround } from './driftMotes';

describe('rayGround', () => {
  it('finds where a downward ray meets the ground, within a step', () => {
    const ground = (x: number) => (x > 20 ? 5 : 0);
    const s = Math.SQRT1_2;
    const hit = rayGround({ x: 0, y: 30, z: 0 }, { x: s, y: -s, z: 0 }, ground, 1)!;
    expect(hit.y).toBe(5);
    expect(hit.x).toBeGreaterThan(24);
    expect(hit.x).toBeLessThan(26.5);
  });

  it('gives null for rays that never reach the ground or leave the sampled area', () => {
    expect(rayGround({ x: 0, y: 30, z: 0 }, { x: 1, y: 0, z: 0 }, () => 0)).toBeNull();
    expect(rayGround({ x: 0, y: 30, z: 0 }, { x: 0, y: -1, z: 0 }, () => null)).toBeNull();
  });
});

describe('moteGeometry', () => {
  it('has one diamond per mote, pollen first, then leaves', () => {
    const POLLEN = 5;
    const g = moteGeometry(POLLEN, 3);
    const n = POLLEN + 3;
    expect(g.getAttribute('position').count).toBe(n * 4);
    expect(g.index!.count).toBe(n * 6);
    const seed = g.getAttribute('seed');
    expect(seed.getW(0)).toBe(0);
    expect(seed.getW(POLLEN * 4 - 1)).toBe(0);
    expect(seed.getW(POLLEN * 4)).toBe(1);
    for (let i = 0; i < seed.count; i++) {
      expect(seed.getX(i)).toBeGreaterThanOrEqual(0);
      expect(seed.getX(i)).toBeLessThan(1);
    }
  });
});

describe('driftMotesRequested', () => {
  it('is on only with ?motes=1', () => {
    expect(driftMotesRequested('?pbr=1')).toBe(false);
    expect(driftMotesRequested('?pbr=1&motes=1')).toBe(true);
  });
});
