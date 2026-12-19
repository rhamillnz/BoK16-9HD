import { describe, expect, it } from 'vitest';
import { DEFAULT_SKIRT, buildSkirtGeometry, skirtGroves, skirtTiles, tileRect } from './worldSkirt';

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

  it('plants groves only on the skirt, within reach of the zone, the same every time', () => {
    const tiles: [number, number][] = [[3, 3]];
    const sites = skirtGroves(tiles, 7, DEFAULT_SKIRT, 420);
    expect(sites.length).toBeGreaterThan(50);
    const r = tileRect(3, 3, DEFAULT_SKIRT.tileSize);
    for (const s of sites) {
      const dx = Math.max(r.x0 - s.x, 0, s.x - r.x1);
      const dz = Math.max(r.z0 - s.z, 0, s.z - r.z1);
      const d = Math.hypot(dx, dz);
      expect(d).toBeGreaterThanOrEqual(6);
      expect(d).toBeLessThanOrEqual(420);
    }
    expect(skirtGroves(tiles, 7, DEFAULT_SKIRT, 420)).toEqual(sites);
  });
});
