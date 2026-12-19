import * as THREE from 'three/webgpu';
import { describe, expect, it } from 'vitest';
import { DUST_MOTES, createWindDust } from './windDust';

describe('wind dust', () => {
  it('is one unculled instanced mesh of the asked size', () => {
    const mesh = createWindDust(new THREE.Color(0.6, 0.3, 0.2));
    expect(mesh.count).toBe(DUST_MOTES);
    expect(mesh.frustumCulled).toBe(false);
    expect(createWindDust(new THREE.Color(), 10).count).toBe(10);
  });
});
