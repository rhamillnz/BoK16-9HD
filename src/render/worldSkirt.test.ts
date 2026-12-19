import { describe, expect, it } from 'vitest';
import { buildSkirtGeometry, skirtTiles, tileRect } from './worldSkirt';

describe('world skirt', () => {
  it('rings the zone tiles without covering them', () => {
    const ring = skirtTiles([[5, 5]], 1);
    expect(ring).toHaveLength(8);
    expect(ring.some(([x, y]) => x === 5 && y === 5)).toBe(false);
    // Two neighbouring tiles share their ring: 4 x 3 minus the two tiles.
    expect(
      skirtTiles(
        [
          [0, 0],
          [1, 0],
        ],
        1,
      ),
    ).toHaveLength(10);
  });

  it('maps tiles to render space with z = -BaK y', () => {
    expect(tileRect(2, 3, 10)).toEqual({ x0: 20, x1: 30, z0: -40, z1: -30 });
  });

  it('carries on the ground at the nearest zone edge height, a little lower', () => {
    // Zone tile (0, 0): render x 0..10, z -10..0. Ground rises with x inside it.
    const opts = { tileSize: 10, ring: 1, cells: 2, uvSpan: 8, sink: 0.1 };
    const g = buildSkirtGeometry([[0, 0]], (x) => x, opts)!;
    const pos = g.getAttribute('position');
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const expected = Math.min(9.5, Math.max(0.5, x)) - 0.1;
      expect(pos.getY(i)).toBeCloseTo(expected);
    }
    expect(g.getAttribute('uv').count).toBe(pos.count);
    expect(buildSkirtGeometry([], () => 0, opts)).toBeUndefined();
  });
});
