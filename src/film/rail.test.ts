import { describe, expect, it } from 'vitest';
import { Polyline, blur, chaikin, runningMax, track, trapezoid } from './rail';

describe('trapezoid', () => {
  it('runs 0 to 1 and is monotonic', () => {
    let last = -1;
    for (let t = 0; t <= 10; t += 0.05) {
      const v = trapezoid(t, 1, 9, 2, 3);
      expect(v).toBeGreaterThanOrEqual(last - 1e-12);
      last = v;
    }
    expect(trapezoid(0, 1, 9, 2, 3)).toBe(0);
    expect(trapezoid(9, 1, 9, 2, 3)).toBe(1);
  });

  it('has continuous position across the ramps', () => {
    const e = 1e-6;
    for (const t of [3, 6])
      expect(Math.abs(trapezoid(t + e, 1, 9, 2, 3) - trapezoid(t - e, 1, 9, 2, 3))).toBeLessThan(1e-5);
  });
});

describe('track', () => {
  it('holds outside the keys and eases between them', () => {
    const keys: [number, number][] = [
      [0, 1],
      [2, 3],
    ];
    expect(track(keys, -1)).toBe(1);
    expect(track(keys, 5)).toBe(3);
    expect(track(keys, 1)).toBeCloseTo(2);
  });
});

describe('Polyline', () => {
  it('samples by distance along the line', () => {
    const p = new Polyline([
      { x: 0, z: 0 },
      { x: 10, z: 0 },
      { x: 10, z: 10 },
    ]);
    expect(p.length).toBe(20);
    expect(p.at(5)).toEqual({ x: 5, z: 0 });
    expect(p.at(15)).toEqual({ x: 10, z: 5 });
    expect(p.at(99)).toEqual({ x: 10, z: 10 });
  });

  it('chaikin keeps the ends', () => {
    const pts = chaikin(
      [
        { x: 0, z: 0 },
        { x: 10, z: 0 },
        { x: 10, z: 10 },
      ],
      3,
    );
    expect(pts[0]).toEqual({ x: 0, z: 0 });
    expect(pts.at(-1)).toEqual({ x: 10, z: 10 });
  });
});

describe('clearance helpers', () => {
  it('running max widens peaks and blur keeps a flat line flat', () => {
    expect(runningMax([0, 0, 5, 0, 0], 1)).toEqual([0, 5, 5, 5, 0]);
    for (const v of blur([2, 2, 2, 2], 1.5)) expect(v).toBeCloseTo(2);
  });
});
