import { describe, expect, it } from 'vitest';
import { BIRDS_PER_FLOCK, FLOCKS, createBirds } from './birds';

describe('birds', () => {
  it('is one unculled mesh with a bird per flock member', () => {
    const mesh = createBirds();
    expect(mesh.count).toBe(FLOCKS * BIRDS_PER_FLOCK);
    expect(mesh.frustumCulled).toBe(false);
    expect(createBirds(2, 3).count).toBe(6);
  });
});
