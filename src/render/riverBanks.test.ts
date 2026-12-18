import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import { BAND_OFFSETS, buildRiverBandGeometry, reedMatrices, reedTint, riverOutline, shoreSpots } from './riverBanks';

/** Two unit-height-0 squares side by side, [0,10]x[0,10] and [10,20]x[0,10], as triangles: a river 20 long. */
function river(): number[] {
  const sq = (x0: number) => [x0, 0, 0, x0 + 10, 0, 0, x0, 0, 10, x0 + 10, 0, 0, x0 + 10, 0, 10, x0, 0, 10];
  return [...sq(0), ...sq(10)];
}

describe('riverOutline', () => {
  it('keeps only the shore edges, with normals pointing away from the water', () => {
    const edges = riverOutline(river());
    // 4 diagonals and the shared middle edge are inside: 2 + 2 + 1 + 1 outer edges.
    expect(edges).toHaveLength(6);
    for (const e of edges) {
      const mx = (e.ax + e.bx) / 2 + e.nx;
      const mz = (e.az + e.bz) / 2 + e.nz;
      expect(mx < 0 || mx > 20 || mz < 0 || mz > 10).toBe(true);
      expect(Math.hypot(e.nx, e.nz)).toBeCloseTo(1, 9);
    }
  });
});

describe('buildRiverBandGeometry', () => {
  it('drapes a band over the bank, never below the water', () => {
    const edges = riverOutline(river());
    const g = buildRiverBandGeometry(edges, (x, z) => (x < 0 || x > 20 || z < 0 || z > 10 ? 0.5 : -3))!;
    const p = g.getAttribute('position');
    const d = g.getAttribute('shoreDist');
    expect(d.count).toBe(p.count);
    for (let i = 0; i < p.count; i++) {
      expect(p.getY(i)).toBeGreaterThanOrEqual(0);
      expect(d.getX(i)).toBeGreaterThanOrEqual(BAND_OFFSETS[0]! - 1e-6);
      expect(d.getX(i)).toBeLessThanOrEqual(BAND_OFFSETS.at(-1)!);
    }
    expect(buildRiverBandGeometry([], () => 0)).toBeUndefined();
  });
});

describe('shoreSpots', () => {
  const edges = riverOutline(river());

  it('keeps spots in the requested band across the shore, more with a higher keep', () => {
    const few = shoreSpots(edges, 0.5, 0.2, -0.3, 0.8, 4);
    const many = shoreSpots(edges, 0.5, 0.8, -0.3, 0.8, 4);
    expect(many.length).toBeGreaterThan(few.length);
    expect(shoreSpots(edges, 0.5, 1, -0.3, 0.8, 4).length).toBe(Math.floor(10 / 0.5) * 6);
    for (const s of many) {
      expect(s.off).toBeGreaterThanOrEqual(-0.3);
      expect(s.off).toBeLessThanOrEqual(0.8);
      expect(s.r).toBeGreaterThanOrEqual(0);
      expect(s.r).toBeLessThan(1);
    }
  });

  it('makes tall reeds standing on the ground, leaning out over the water', () => {
    const spots = shoreSpots(edges, 0.5, 1, 0, 0, 4).filter((s) => s.nz === -1);
    const [m] = reedMatrices(spots.slice(0, 1), () => 2);
    const pos = new THREE.Vector3();
    const q = new THREE.Quaternion();
    const scale = new THREE.Vector3();
    m!.decompose(pos, q, scale);
    expect(pos.y).toBeCloseTo(1.95, 6);
    expect(scale.y).toBeGreaterThan(2.5);
    expect(scale.x).toBeLessThan(1.1);
    // The shore's normal is -z, so the water lies +z: the reed's up axis tips towards +z.
    expect(new THREE.Vector3(0, 1, 0).applyQuaternion(q).z).toBeGreaterThan(0.05);
    expect(reedTint(0.5).g).toBeGreaterThan(reedTint(0.5).b);
  });
});
