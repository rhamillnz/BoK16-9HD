import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import { BANK_HEIGHT, BANK_OFFSETS, BANK_PROFILE, bankAmount, buildBankGeometry } from './roadBanks';
import { OUTER } from './vergeStrips';

const v = (x: number, z: number) => new THREE.Vector3(x, 0, z);

describe('bankAmount', () => {
  it('is 0..1, smooth, and gives some road banks and some none', () => {
    let some = 0;
    let none = 0;
    for (let i = 0; i < 4000; i++) {
      const x = i * 3.1;
      const z = i * -1.7;
      const a = bankAmount(x, z);
      expect(a).toBeGreaterThanOrEqual(0);
      expect(a).toBeLessThanOrEqual(1);
      expect(Math.abs(bankAmount(x + 0.5, z) - a)).toBeLessThan(0.1);
      if (a > 0.5) some++;
      if (a === 0) none++;
    }
    expect(some).toBeGreaterThan(200);
    expect(none).toBeGreaterThan(1000);
  });
});

describe('buildBankGeometry', () => {
  it('raises a bank beyond the ditch of long cart-road quads, and only there', () => {
    const profile = BANK_OFFSETS.map((o, i) => [o, BANK_PROFILE[i]!]);
    expect(profile[0]![0]).toBeLessThan(OUTER);
    expect(BANK_PROFILE[0]).toBe(0);
    expect(BANK_PROFILE.at(-1)).toBe(0);
    // Find a stretch with a full bank.
    let x0 = 0;
    while (bankAmount(x0 + 5, -1 - BANK_OFFSETS[3]!) < 0.99 || bankAmount(x0 + 5, 1 + BANK_OFFSETS[3]!) < 0.99) x0 += 1;
    const quad = { loop: [v(x0, -1), v(x0 + 10, -1), v(x0 + 10, 1), v(x0, 1)], ditch: true };
    const g = buildBankGeometry(
      [quad],
      () => 2,
      () => 1,
    )!;
    const p = g.getAttribute('position');
    let top = -Infinity;
    let bottom = Infinity;
    for (let i = 0; i < p.count; i++) {
      top = Math.max(top, p.getY(i));
      bottom = Math.min(bottom, p.getY(i));
      expect(Math.abs(p.getZ(i))).toBeGreaterThan(1 + OUTER - 0.5);
    }
    expect(top).toBeCloseTo(2 + BANK_HEIGHT, 1);
    expect(bottom).toBeLessThan(2);
    expect(g.getAttribute('uv').count).toBe(p.count);
    // Footpaths, towns and short junction pieces get none.
    expect(
      buildBankGeometry(
        [{ ...quad, ditch: false }],
        () => 2,
        () => 1,
      ),
    ).toBeUndefined();
    expect(
      buildBankGeometry(
        [quad],
        () => 2,
        () => 0,
      ),
    ).toBeUndefined();
    const short = { loop: [v(x0, -1), v(x0 + 2, -1), v(x0 + 2, 1), v(x0, 1)], ditch: true };
    expect(
      buildBankGeometry(
        [short],
        () => 2,
        () => 1,
      ),
    ).toBeUndefined();
  });
});
