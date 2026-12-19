import { describe, expect, it } from 'vitest';
import { BUTTERFLIES, createButterflies } from './butterflies';

describe('butterflies', () => {
  it('is one unculled flock of the asked size', () => {
    const mesh = createButterflies();
    expect(mesh.count).toBe(BUTTERFLIES);
    expect(mesh.frustumCulled).toBe(false);
    expect(createButterflies(5).count).toBe(5);
  });
});
