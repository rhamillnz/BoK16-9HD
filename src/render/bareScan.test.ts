import { existsSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { Terrain } from '../formats/scx';
import { BARE_SCAN, BARREN_GROUND } from './terrainMaterial';

describe('bare ground scans', () => {
  it('gives dirt, sand and banks a scan that exists, and nothing else', () => {
    expect(Object.keys(BARE_SCAN).map(Number).sort()).toEqual([Terrain.Dirt, Terrain.Sand, Terrain.Bank].sort());
    for (const s of [...Object.values(BARE_SCAN), BARREN_GROUND]) {
      expect(existsSync(`public/materials/${s!.maps}/basecolor.png`)).toBe(true);
      expect(s!.tile).toBeGreaterThan(0);
    }
  });
});
