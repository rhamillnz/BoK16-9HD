import { describe, expect, it } from 'vitest';
import {
  DEFAULT_FLORA,
  FLORA,
  isSnowGround,
  edgeSites,
  floraPlants,
  floraSpeciesAt,
  patchNoise,
  quadSides,
  triangleSites,
} from './flora';

const opts = { ...DEFAULT_FLORA, seed: 1 };

describe('flora placement', () => {
  it('patch noise stays in [0, 1] and is smooth', () => {
    for (let i = 0; i < 200; i++) {
      const v = patchNoise(i * 0.37, i * 0.71, 5, 3);
      expect(v).toBeGreaterThanOrEqual(0);
      expect(v).toBeLessThanOrEqual(1);
      expect(Math.abs(patchNoise(i * 0.37 + 0.01, i * 0.71, 5, 3) - v)).toBeLessThan(0.02);
    }
  });

  it('only picks species that grow in the habitat, and leaves open ground', () => {
    let open = 0;
    for (let i = 0; i < 2000; i++) {
      const s = floraSpeciesAt((i % 50) * 1.3, Math.floor(i / 50) * 1.3, 'shore', opts);
      if (!s) open++;
      else expect(s.habitats.shore).toBeGreaterThan(0);
    }
    expect(open).toBeGreaterThan(0);
    expect(open).toBeLessThan(2000);
    for (let i = 0; i < 500; i++) expect(floraSpeciesAt(i * 0.9, i * 1.7, 'meadow', opts)?.model).not.toBe('tgf_reed');
  });

  it('every species has a positive scale range and some habitat', () => {
    for (const s of FLORA) {
      expect(s.scale[0]).toBeGreaterThan(0);
      expect(s.scale[1]).toBeGreaterThanOrEqual(s.scale[0]);
      expect(Object.values(s.habitats).some((w) => w > 0)).toBe(true);
    }
  });

  it('scatters sites on upward triangles only, about area * density of them', () => {
    // A flat 10x10 square (two triangles) and a wall.
    const tris = new Float32Array([
      0, 0, 0, 0, 0, 10, 10, 0, 0, 10, 0, 0, 0, 0, 10, 10, 0, 10, 0, 0, 0, 0, 5, 0, 10, 0, 0,
    ]);
    const sites = triangleSites(tris, [0, 1, 2], 2, 0.7, 'meadow', 4);
    expect(sites.length).toBeGreaterThanOrEqual(198);
    expect(sites.length).toBeLessThanOrEqual(202);
    for (const s of sites) {
      expect(s.y).toBe(0);
      expect(s.x).toBeGreaterThanOrEqual(0);
      expect(s.x).toBeLessThanOrEqual(10);
    }
    expect(triangleSites(tris, [0, 1, 2], 2, 0.7, 'meadow', 4)).toEqual(sites);
  });

  it('puts edge sites on the outer side at the ground height', () => {
    const sites = edgeSites([{ ax: 0, az: 0, bx: 10, bz: 0, nx: 0, nz: 1 }], 2, 1, 2, 'verge', (x) => x * 0.1, 7);
    expect(sites).toHaveLength(20);
    for (const s of sites) {
      expect(s.z).toBeGreaterThanOrEqual(1);
      expect(s.z).toBeLessThanOrEqual(2);
      expect(s.y).toBeCloseTo(s.x * 0.1);
    }
  });

  it('finds the long sides of a road quad with normals pointing away from it', () => {
    const sides = quadSides([
      { x: 0, z: 0 },
      { x: 20, z: 0 },
      { x: 20, z: 4 },
      { x: 0, z: 4 },
    ]);
    expect(sides).toHaveLength(2);
    expect(sides.map((s) => s.nz).sort()).toEqual([-1, 1]);
    for (const s of sides) expect(s.nz * ((s.az + s.bz) / 2 - 2)).toBeGreaterThan(0);
  });

  it('gives plants a scale in range and a deterministic turn', () => {
    const sites = edgeSites([{ ax: 0, az: 0, bx: 40, bz: 0, nx: 0, nz: 1 }], 3, 0, 1, 'shore', () => 0, 2);
    const plants = floraPlants(sites, opts);
    expect(plants.length).toBeGreaterThan(0);
    for (const p of plants) {
      const sp = FLORA.find((s) => s.model === p.model)!;
      expect(p.scale).toBeGreaterThanOrEqual(sp.scale[0]);
      expect(p.scale).toBeLessThanOrEqual(sp.scale[1]);
    }
    expect(floraPlants(sites, opts)).toEqual(plants);
  });
});

describe('barren ground', () => {
  it('measures the share of green in an image', async () => {
    const { greenShare, GREEN_SHARE_MIN } = await import('./flora');
    const px = (r: number, g: number, b: number) => [r, g, b, 255];
    expect(greenShare([...px(40, 90, 30), ...px(50, 100, 30)])).toBeGreaterThan(GREEN_SHARE_MIN);
    expect(greenShare([...px(140, 60, 40), ...px(120, 50, 30)])).toBeLessThan(GREEN_SHARE_MIN);
    expect(greenShare([...px(100, 100, 100)])).toBeLessThan(GREEN_SHARE_MIN);
  });
  it('thins the open plain and verges but keeps banks and the cliff foot', async () => {
    const { barrenFlora, DEFAULT_FLORA } = await import('./flora');
    const b = barrenFlora(DEFAULT_FLORA);
    expect(b.density.meadow).toBeLessThan(DEFAULT_FLORA.density.meadow);
    expect(b.density.verge).toBeLessThan(DEFAULT_FLORA.density.verge);
    expect(b.density.shore).toBe(DEFAULT_FLORA.density.shore);
    expect(b.density.foot).toBe(DEFAULT_FLORA.density.foot);
  });
});

describe('barren stones', () => {
  it('only stones are barren-only, and they are never flowers', async () => {
    const { FLORA, FLOWER_MODELS } = await import('./flora');
    const stones = FLORA.filter((f) => f.barrenOnly);
    expect(stones.length).toBeGreaterThan(0);
    for (const s of stones) {
      expect(s.model).toMatch(/^(pebble|stone_rock)\d$/);
      expect(FLOWER_MODELS.has(s.model)).toBe(false);
    }
  });

  it('tints stones towards the ground colour', async () => {
    const { groundTint } = await import('./floraField');
    const red = groundTint([200, 80, 40, 255, 180, 70, 30, 255]);
    expect(red.r).toBeCloseTo(1);
    expect(red.g).toBeLessThan(0.8);
    expect(red.b).toBeLessThan(red.g);
    const grey = groundTint([90, 90, 90, 255]);
    expect(grey.g).toBeCloseTo(1);
  });
});

describe('isSnowGround', () => {
  it('is true for blue-grey ground and false for green or red ground', () => {
    expect(isSnowGround([120, 130, 160, 255, 110, 120, 150, 255])).toBe(true);
    expect(isSnowGround([60, 120, 50, 255])).toBe(false);
    expect(isSnowGround([150, 70, 50, 255])).toBe(false);
  });
});
