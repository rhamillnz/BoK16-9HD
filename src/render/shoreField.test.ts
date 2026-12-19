import { describe, expect, it } from 'vitest';
import type { RiverEdge } from './riverBanks';
import { SHORE_MAX, buildShoreField, sampleShore } from './shoreField';

const edge = (ax: number, az: number, bx: number, bz: number): RiverEdge => ({ ax, az, bx, bz, y: 0, nx: 0, nz: 1 });

describe('shore field', () => {
  it('is empty without a shore', () => {
    expect(buildShoreField([])).toBeUndefined();
  });

  it('measures the distance from a straight bank, also on coarse cells', () => {
    for (const maxCells of [2048, 16]) {
      const f = buildShoreField([edge(0, 0, 40, 0)], maxCells)!;
      // At the bank itself the kink in |z| blurs by up to half a cell on a coarse grid.
      expect(sampleShore(f, 20, 0)).toBeLessThan(maxCells > 100 ? 0.3 : f.cell / 2);
      expect(Math.abs(sampleShore(f, 20, 2.5) - 2.5)).toBeLessThan(0.3);
      expect(sampleShore(f, 20, 30)).toBe(SHORE_MAX);
    }
  });

  it('follows a diagonal bank and takes the nearest of two', () => {
    const f = buildShoreField([edge(0, 0, 30, 30), edge(0, 10, 30, 40)])!;
    // Halfway between two parallel banks about 7.07 apart.
    expect(Math.abs(sampleShore(f, 15, 20) - Math.SQRT1_2 * 5)).toBeLessThan(0.3);
  });
});
