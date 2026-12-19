import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import { YARD_MARGIN, buildYardGeometry, footprintDistance, footprintToWorld, placedFootprints } from './buildingYards';

describe('building yards', () => {
  const box = new THREE.Box3(new THREE.Vector3(0, 0, -1), new THREE.Vector3(4, 3, 1));

  it('places a model box: centre, half size and scale', () => {
    const m = new THREE.Matrix4().compose(
      new THREE.Vector3(10, 0, 20),
      new THREE.Quaternion(),
      new THREE.Vector3(2, 2, 2),
    );
    const [f] = placedFootprints(box, [m]);
    expect(f).toMatchObject({ cx: 14, cz: 20, hx: 4, hz: 2 });
    expect(f!.cos).toBeCloseTo(1);
    expect(placedFootprints(new THREE.Box3(), [m])).toEqual([]);
  });

  it('turns with the placement: a quarter turn about y puts the long side along z', () => {
    const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 2);
    const [f] = placedFootprints(box, [
      new THREE.Matrix4().compose(new THREE.Vector3(), q, new THREE.Vector3(1, 1, 1)),
    ]);
    // Local +x turns to world -z.
    expect(f!.cx).toBeCloseTo(0);
    expect(f!.cz).toBeCloseTo(-2);
    const [x, z] = footprintToWorld(f!, f!.hx, 0);
    expect(x).toBeCloseTo(0);
    expect(z).toBeCloseTo(-4);
    // Local +z turns to world +x, as in the model.
    const [x2, z2] = footprintToWorld(f!, 0, f!.hz);
    expect(x2).toBeCloseTo(1);
    expect(z2).toBeCloseTo(-2);
  });

  it('measures signed distance to the rectangle', () => {
    const f = { cx: 0, cz: 0, cos: 1, sin: 0, hx: 2, hz: 1 };
    expect(footprintDistance(f, 0, 0)).toBeCloseTo(-1);
    expect(footprintDistance(f, 3, 0)).toBeCloseTo(1);
    expect(footprintDistance(f, 5, 5)).toBeCloseTo(5);
  });

  it('drapes a grid over the footprint and its margin', () => {
    const f = { cx: 5, cz: 5, cos: 1, sin: 0, hx: 2, hz: 1 };
    const g = buildYardGeometry([f], () => 7)!;
    const pos = g.getAttribute('position');
    g.computeBoundingBox();
    expect(g.boundingBox!.min.x).toBeCloseTo(5 - 2 - YARD_MARGIN);
    expect(g.boundingBox!.max.z).toBeCloseTo(5 + 1 + YARD_MARGIN);
    expect(pos.getY(0)).toBeGreaterThan(7);
    expect(g.getAttribute('yardLocal').count).toBe(pos.count);
    expect(buildYardGeometry([], () => 0)).toBeUndefined();
  });
});
