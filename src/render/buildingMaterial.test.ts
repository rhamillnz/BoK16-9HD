import { readdirSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { BUILDING_MODELS, buildingFamily, isWindowGlass } from './buildingMaterial';

describe('building materials', () => {
  it('sorts the kit materials into families and leaves the rest alone', () => {
    expect(
      [
        'MI_Plaster.002',
        'MI_UnevenBrick.001',
        'bricks',
        'MI_RockTrim',
        'ashlar',
        'MI_RoundTiles_fine',
        'MI_WoodTrim_Wear.001',
        'plank_dark',
        'MI_Trim_Furniture.002',
        'trough',
      ].map(buildingFamily),
    ).toEqual(['plaster', 'fieldstone', 'brick', 'fieldstone', 'ashlar', 'roof', 'wood', 'wood', 'wood', 'wood']);
    for (const n of ['MI_WindowGlass', 'MI_MetalOrnaments', 'MI_Trim_Metal', 'marble', 'iron', 'innsign1'])
      expect(buildingFamily(n)).toBeUndefined();
  });

  it('names every building model in public/models/buildings', () => {
    const files = readdirSync('public/models/buildings').map((f) => f.replace(/\.glb$/, ''));
    expect([...BUILDING_MODELS].sort()).toEqual(files.sort());
  });
  it('picks out window glass, which is not a wall family', () => {
    expect(isWindowGlass('MI_WindowGlass')).toBe(true);
    expect(isWindowGlass('MI_WindowGlass.001')).toBe(true);
    expect(isWindowGlass('MI_WoodTrim')).toBe(false);
    expect(buildingFamily('MI_WindowGlass')).toBeUndefined();
  });
});
