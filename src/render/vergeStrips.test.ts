import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import { bendFans, buildVergeGeometry, type VergeEdge, type VergeQuad } from './vergeStrips';

const v = (x: number, z: number) => new THREE.Vector3(x, 0, z);

/** A road 2 wide running +x to x = 10, then turning 45 degrees left (towards +z): its outside is the -z side. */
function bentRoad(): VergeQuad[] {
  const s = Math.SQRT1_2 * 10;
  return [
    { loop: [v(0, -1), v(10, -1), v(10, 1), v(0, 1)], ditch: true },
    { loop: [v(10, -1), v(10 + s, -1 + s), v(10 + s - 1.414, -1 + s + 1.414), v(10, 1)], ditch: true },
  ];
}

describe('bendFans', () => {
  it('fills the outer wedge of a bend and leaves the inner side alone', () => {
    // Two edges meeting at (0, 0): one along x with normal -z, one along z with normal +x.
    const e: VergeEdge = { a: v(-10, 0), b: v(0, 0), nx: 0, nz: -1, ditch: true };
    const f: VergeEdge = { a: v(0, 0), b: v(0, 10), nx: 1, nz: 0, ditch: false };
    const fans = bendFans([e, f]);
    expect(fans).toHaveLength(1);
    const fan = fans[0]!;
    expect([fan.x, fan.z]).toEqual([0, 0]);
    expect(fan.to - fan.from).toBeCloseTo(Math.PI / 2, 6);
    expect(fan.steps).toBeGreaterThanOrEqual(6);
    expect(fan.ditch).toBe(false);
    // Bisector (+x, -z) points away from both edges.
    const mid = (fan.from + fan.to) / 2;
    expect(Math.cos(mid)).toBeGreaterThan(0.5);
    expect(Math.sin(mid)).toBeLessThan(-0.5);
    // The inside of the same corner: normals point at each other's strips, so no fan.
    const ei: VergeEdge = { ...e, nz: 1 };
    const fi: VergeEdge = { ...f, nx: -1 };
    expect(bendFans([ei, fi])).toHaveLength(0);
  });

  it('skips straight joins and corners with more or fewer than two edges', () => {
    const e: VergeEdge = { a: v(0, 0), b: v(5, 0), nx: 0, nz: -1, ditch: true };
    const f: VergeEdge = { a: v(5, 0), b: v(10, 0), nx: 0, nz: -1, ditch: true };
    expect(bendFans([e, f])).toHaveLength(0);
    expect(bendFans([e])).toHaveLength(0);
  });
});

describe('buildVergeGeometry', () => {
  it('adds a fan on the outside of a bend, on top of the two strips', () => {
    const quads = bentRoad();
    const count = (q: VergeQuad[]) =>
      buildVergeGeometry(
        q,
        () => 0,
        () => 1,
      )!.getAttribute('position').count;
    const both = buildVergeGeometry(
      quads,
      () => 0,
      () => 1,
    )!;
    expect(both.getAttribute('position').count).toBeGreaterThan(count([quads[0]!]) + count([quads[1]!]));
    for (const name of ['vergeDist', 'vergeFade', 'vergeDitch'])
      expect(both.getAttribute(name).count).toBe(both.getAttribute('position').count);
  });
});
