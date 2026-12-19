import { describe, expect, it } from 'vitest';
import { MAX_FIREFLIES, createFireflies, thinSites } from './fireflies';

describe('fireflies', () => {
  it('thins sites evenly to the cap and keeps small sets whole', () => {
    const many = Array.from({ length: MAX_FIREFLIES * 3 }, (_, i) => i);
    const kept = thinSites(many);
    expect(kept).toHaveLength(MAX_FIREFLIES);
    expect(kept[1]! - kept[0]!).toBe(3);
    expect(thinSites([1, 2, 3])).toEqual([1, 2, 3]);
  });

  it('makes one sprite per kept site', () => {
    const mesh = createFireflies([
      { x: 0, y: 1, z: 0 },
      { x: 4, y: 1, z: 2 },
    ])!;
    expect(mesh.count).toBe(2);
    expect(mesh.frustumCulled).toBe(false);
    expect(createFireflies([])).toBeUndefined();
  });
});
