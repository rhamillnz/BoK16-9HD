import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import {
  TREE_VARIATION,
  ZONE_FOLIAGE,
  isPlantModel,
  pbrPlantName,
  styleInstances,
  treeOverrideName,
} from './treeStyle';

const at = (x: number, z: number) => new THREE.Matrix4().makeTranslation(x, 0, z);

describe('isPlantModel', () => {
  it('matches kit plants only', () => {
    for (const n of ['tree0', 'tree9a', 'grove', 'fern', 'bush1', 'bush5']) expect(isPlantModel(n)).toBe(true);
    for (const n of ['house', 'treehouse', 'tstone1', 'scatter_rock1', 'bush']) expect(isPlantModel(n)).toBe(false);
  });
});

describe('styleInstances', () => {
  const placements = Array.from({ length: 200 }, (_, i) => at(i * 3.7, (i % 13) * 5.1));
  it('is deterministic and keeps positions', () => {
    const a = styleInstances(1, placements);
    const b = styleInstances(1, placements);
    expect(a.matrices.map((m) => m.elements.join())).toEqual(b.matrices.map((m) => m.elements.join()));
    expect(a.matrices[7]!.elements[12]).toBeCloseTo(7 * 3.7);
  });
  it('varies height within the configured spread and gives different colours', () => {
    const { matrices, colors } = styleInstances(1, placements);
    const heights = matrices.map((m) => m.elements[5]!);
    expect(Math.min(...heights)).toBeGreaterThanOrEqual(1 - TREE_VARIATION.height - 1e-6);
    expect(Math.max(...heights)).toBeLessThanOrEqual(1 + TREE_VARIATION.height + 1e-6);
    expect(new Set(heights.map((h) => h.toFixed(3))).size).toBeGreaterThan(50);
    expect(new Set(colors.map((c) => c.getHex())).size).toBeGreaterThan(50);
  });
  it('applies the zone tint', () => {
    const mean = (z: number) => {
      const cs = styleInstances(z, placements).colors;
      return cs.reduce((s, c) => s + c.b / Math.max(c.r, 1e-6), 0) / cs.length;
    };
    expect(ZONE_FOLIAGE[6]).toBeDefined();
    expect(mean(6)).toBeGreaterThan(mean(1) * 1.1);
  });
});

describe('styleInstances palette', () => {
  it('gives each instance one of the palette colours', () => {
    const placements = Array.from({ length: 200 }, (_, i) => at(i * 2.3, (i % 7) * 4.1));
    const palette = [
      [1, 0.5, 0.5],
      [0.5, 1, 0.5],
    ] as const;
    const { colors } = styleInstances(1, placements, palette);
    const reddish = colors.filter((c) => c.r > c.g).length;
    expect(reddish).toBeGreaterThan(40);
    expect(reddish).toBeLessThan(160);
  });
});

describe('treeOverrideName', () => {
  const all = () => true;
  const names = Array.from({ length: 4000 }, (_, i) => treeOverrideName('tree3', i * 977, i * 431, all));
  it('swaps a small, stable share of trees', () => {
    const pines = names.filter((n) => n === 'pine_tall').length / names.length;
    const spruces = names.filter((n) => n === 'spruce_dead').length / names.length;
    expect(pines).toBeGreaterThan(0.015);
    expect(pines).toBeLessThan(0.045);
    expect(spruces).toBeGreaterThan(0.005);
    expect(spruces).toBeLessThan(0.025);
    expect(treeOverrideName('tree3', 977, 431, all)).toBe(names[1]);
  });
  it('leaves other models and missing extras alone', () => {
    expect(treeOverrideName('tstone1', 0, 0, all)).toBe('tstone1');
    expect(treeOverrideName('grove', 0, 0, all)).toBe('grove');
    const swapped = names.findIndex((n) => n !== 'tree3');
    expect(treeOverrideName('tree3', swapped * 977, swapped * 431, () => false)).toBe('tree3');
  });
});

describe('pbrPlantName', () => {
  it('uses the TreeGen model (tg_<name>) only where the manifest has one', () => {
    const has = (n: string) => ['tg_tree1', 'tg_bush2'].includes(n);
    expect(pbrPlantName('tree1', has)).toBe('tg_tree1');
    expect(pbrPlantName('bush2', has)).toBe('tg_bush2');
    expect(pbrPlantName('tree7', has)).toBe('tree7');
    expect(pbrPlantName('fern', has)).toBe('fern');
  });
});
