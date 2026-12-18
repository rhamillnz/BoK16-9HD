import { describe, expect, it } from 'vitest';
import { ROAD_FIELD_MAX_DIST, buildRoadField, distanceTransform, sampleRoadField, townBuildings } from './roadField';

/** A straight road along x from 0 to 100, 10 wide (z -5..5), as two render-space triangles. */
const ROAD = [0, 0, -5, 100, 0, -5, 100, 0, 5, 0, 0, -5, 100, 0, 5, 0, 0, 5];

describe('distanceTransform', () => {
  it('gives exact Euclidean distances to the nearest seed', () => {
    const seed = new Uint8Array(25);
    seed[0] = 1;
    const d = distanceTransform(seed, 5, 5);
    expect(d[0]).toBe(0);
    expect(d[4]).toBeCloseTo(4);
    expect(d[4 * 5 + 3]).toBeCloseTo(5); // (3, 4)
  });
});

describe('buildRoadField', () => {
  it('is 0 on the road and grows with distance from its edge', () => {
    const f = buildRoadField(ROAD, [])!;
    expect(sampleRoadField(f, 50, 0).dist).toBe(0);
    expect(sampleRoadField(f, 50, 15).dist).toBeCloseTo(10, 0);
    expect(sampleRoadField(f, 50, -25).dist).toBeCloseTo(20, 0);
    expect(sampleRoadField(f, 50, 1000).dist).toBe(ROAD_FIELD_MAX_DIST);
  });

  it('marks towns, but not lone buildings', () => {
    const town = [
      { x: 10, z: 20 },
      { x: 20, z: 20 },
      { x: 15, z: 30 },
    ];
    const farm = { x: 90, z: 25 };
    const f = buildRoadField(ROAD, [...town, farm])!;
    expect(sampleRoadField(f, 15, 0).town).toBeGreaterThan(0.9);
    expect(sampleRoadField(f, 90, 0).town).toBeLessThan(0.1);
  });

  it('rates remoteness from towns and finds the dense town centre', () => {
    const road = [0, 0, -5, 5000, 0, -5, 5000, 0, 5, 0, 0, -5, 5000, 0, 5, 0, 0, 5];
    const town = [0, 10, 20, 30, 40].flatMap((x) => [
      { x, z: 20 },
      { x, z: 35 },
    ]);
    const f = buildRoadField(road, town)!;
    expect(sampleRoadField(f, 20, 25).core).toBeGreaterThan(0.9);
    expect(sampleRoadField(f, 20, 25).remote).toBe(0);
    expect(sampleRoadField(f, 150, 0).core).toBe(0);
    expect(sampleRoadField(f, 4900, 0).remote).toBe(1);
    expect(buildRoadField(ROAD, [])!.remote[0]).toBe(1);
  });

  it('returns nothing for a zone without roads', () => {
    expect(buildRoadField([], [])).toBeUndefined();
  });
});

describe('townBuildings', () => {
  it('keeps clustered buildings only', () => {
    const b = [
      { x: 0, z: 0 },
      { x: 5, z: 0 },
      { x: 0, z: 5 },
      { x: 500, z: 500 },
    ];
    expect(townBuildings(b)).toHaveLength(3);
  });
});
