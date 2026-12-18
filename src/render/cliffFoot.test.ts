import { describe, expect, it } from 'vitest';
import { CLIFF_FOOT_MAX, buildCliffFootField, sampleCliffFoot } from './cliffFoot';

// A 10x10 flat-topped block from (0,0) to (10,10) at height 5 (two top triangles) plus one wall triangle (edge-on).
const top = [0, 5, 0, 0, 5, 10, 10, 5, 0, 10, 5, 0, 0, 5, 10, 10, 5, 10];
const wall = [10, 0, 0, 10, 5, 0, 10, 0, 10];

describe('cliff foot field', () => {
  const f = buildCliffFootField(new Float32Array([...top, ...wall]))!;

  it('is zero at the wall, and the flat top does not count', () => {
    expect(sampleCliffFoot(f, 10, 5)).toBeLessThan(0.3);
    expect(sampleCliffFoot(f, 5, 5)).toBeCloseTo(5, 0);
  });

  it('measures the distance out from the foot', () => {
    expect(sampleCliffFoot(f, 13, 5)).toBeCloseTo(3, 0);
    // Diagonal from the wall's ends (10, 0) and (10, 10).
    expect(sampleCliffFoot(f, 13, -4)).toBeCloseTo(5, 0);
    expect(sampleCliffFoot(f, 13, 14)).toBeCloseTo(5, 0);
  });

  it('caps far away and outside the grid', () => {
    expect(sampleCliffFoot(f, 1000, 1000)).toBe(CLIFF_FOOT_MAX);
    expect(sampleCliffFoot(f, 5, 21.5)).toBeLessThanOrEqual(CLIFF_FOOT_MAX);
  });

  it('needs triangles', () => {
    expect(buildCliffFootField(new Float32Array(3))).toBeUndefined();
    // Flat ground only: no walls, all far.
    expect(sampleCliffFoot(buildCliffFootField(new Float32Array(top))!, 5, 5)).toBe(12);
  });
});
