import { describe, expect, it } from 'vitest';
import { CRATER_LIFE, SCORCH_LIFE, bell, craterFade, ease, gate, gold, inv, sat } from './impactCrater';

describe('crater shape functions', () => {
  it('match their GLSL originals at key points', () => {
    expect(sat(-1)).toBe(0);
    expect(sat(2)).toBe(1);
    expect(inv(0, 1, -1)).toBe(1);
    expect(inv(0, 1, 2)).toBe(0);
    expect(inv(0, 1, 0.5)).toBeCloseTo(0.5, 9);
    expect(gate(0, 1, 2, 3, 1.5)).toBe(1);
    expect(gate(0, 1, 2, 3, 4)).toBe(0);
    expect(bell(0)).toBe(1);
    expect(bell(2)).toBeCloseTo(Math.exp(-4), 12);
    expect(ease(0)).toBe(0);
    expect(ease(1)).toBe(1);
    expect(ease(0.5)).toBeCloseTo(0.875, 12);
  });

  it('turns heat yellow as it climbs', () => {
    const [r1, g1] = gold(0.5);
    const [r2, g2] = gold(3);
    expect(g2 / r2).toBeGreaterThan(g1 / r1);
    expect(gold(0)).toEqual([0, 0, 0]);
  });

  it('shows the decal only from the hit until it has cooled', () => {
    expect(craterFade(-0.5)).toBe(0);
    expect(craterFade(0.5)).toBe(1);
    expect(craterFade(2)).toBeGreaterThan(0);
    expect(craterFade(2)).toBeLessThan(1);
    expect(craterFade(CRATER_LIFE)).toBe(0);
    // The scorch outlasts the glow.
    expect(SCORCH_LIFE).toBeGreaterThan(CRATER_LIFE);
  });
});
