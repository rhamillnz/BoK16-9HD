import { describe, expect, it } from 'vitest';
import { CLIFF_FOOT_MAX, buildCliffFootField, footSpots, onCliffFloor, sampleCliffFoot } from './cliffFoot';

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

describe('foot spots', () => {
  it('lie in the band beside the wall, deterministically and in patches', () => {
    // A long wall along x = 0 from z = 0 to z = 200.
    const wall = new Float32Array([0, 0, 0, 0, 6, 0, 0, 0, 200, 0, 6, 0, 0, 6, 200, 0, 0, 200]);
    const f = buildCliffFootField(wall)!;
    const spots = footSpots(f, 3, 1, 2.5);
    expect(spots.length).toBeGreaterThan(20);
    for (const s of spots) expect(Math.abs(s.x)).toBeLessThan(3.6);
    expect(footSpots(f, 3, 1, 2.5)).toEqual(spots);
    // Patches leave gaps: no spots somewhere along the wall.
    const covered = new Set(spots.map((s) => Math.floor(s.z / 10)));
    expect(covered.size).toBeLessThan(20);
  });
});

describe('cliff floor', () => {
  it('is open ground beside the block, not its top', () => {
    const f = buildCliffFootField(new Float32Array([...top, ...wall]))!;
    expect(onCliffFloor(f, 13, 5)).toBe(true);
    expect(onCliffFloor(f, 5, 5)).toBe(false);
  });
});

describe('coarse cells', () => {
  it('still follow a diagonal wall to a fraction of a unit', () => {
    // A wall from (0, 0) to (100, 100) on a 48-cell grid: cells about 2.6 units wide, as on a whole zone.
    const wall = new Float32Array([0, 0, 0, 0, 8, 0, 100, 0, 100]);
    const f = buildCliffFootField(wall, 48)!;
    expect(f.cell).toBeGreaterThan(2.5);
    for (const [x, z, want] of [
      [50 + 3 / Math.SQRT2, 50 - 3 / Math.SQRT2, 3],
      [30 - 5 / Math.SQRT2, 30 + 5 / Math.SQRT2, 5],
    ] as const)
      expect(Math.abs(sampleCliffFoot(f, x, z) - want)).toBeLessThan(0.25);
    // On the wall itself the distance has a kink that bilinear sampling rounds off by up to about a quarter cell.
    expect(sampleCliffFoot(f, 70, 70)).toBeLessThan(f.cell * 0.3);
  });
});
