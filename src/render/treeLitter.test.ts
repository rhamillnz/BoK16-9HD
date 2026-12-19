import * as THREE from 'three/webgpu';
import { describe, expect, it } from 'vitest';
import { LITTER_RADIUS, buildLitterGeometry, hasLitter, litterSpots } from './treeLitter';

describe('tree litter', () => {
  it('goes under trees and groves, not bushes or ferns', () => {
    expect(hasLitter('tree4a')).toBe(true);
    expect(hasLitter('grove')).toBe(true);
    expect(hasLitter('bush2')).toBe(false);
    expect(hasLitter('fern')).toBe(false);
  });

  it('centres a patch on each trunk, sized by the placement scale', () => {
    const m = new THREE.Matrix4().compose(
      new THREE.Vector3(10, 0, -5),
      new THREE.Quaternion(),
      new THREE.Vector3(1.5, 1.5, 1.5),
    );
    expect(litterSpots([m])).toEqual([{ x: 10, z: -5, r: LITTER_RADIUS * 1.5 }]);
  });

  it('drapes a grid just above the ground', () => {
    const g = buildLitterGeometry([{ x: 0, z: 0, r: 2 }], () => 3)!;
    g.computeBoundingBox();
    expect(g.boundingBox!.min.x).toBeCloseTo(-2);
    expect(g.boundingBox!.max.z).toBeCloseTo(2);
    expect(g.boundingBox!.min.y).toBeGreaterThan(3);
    expect(g.getAttribute('litterRel').count).toBe(g.getAttribute('position').count);
    expect(buildLitterGeometry([], () => 0)).toBeUndefined();
  });
});
