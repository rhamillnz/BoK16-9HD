import { describe, expect, it } from 'vitest';
import type { GroundMask } from './grassMath';
import {
  DEFAULT_ROAD_PROPS,
  FENCE_LENGTH,
  PROP_FOOTPRINT,
  orientedFootprint,
  roadEdges,
  roadPropPlacements,
  type RoadEdge,
} from './roadProps';

/** A mask of 100-unit cells (BaK units, centres at multiples of 100) set where `on(cx, cy)` (cell indices). */
function mask(on: (cx: number, cy: number) => boolean, range = 60): GroundMask {
  return {
    get: (x, y) => on(Math.round(x / 100), Math.round(y / 100)),
    forEachSet: (visit) => {
      for (let cy = -range; cy <= range; cy++)
        for (let cx = -range; cx <= range; cx++) if (on(cx, cy)) visit(cx * 100, cy * 100);
    },
  };
}

/** A straight road running north-south (BaK y), three cells wide, centred on x = 0. */
const road = mask((cx) => Math.abs(cx) <= 1);
const onRoad = (x: number) => Math.abs(Math.round(x)) <= 1;
const flat = () => 0;
const opts = { ...DEFAULT_ROAD_PROPS, seed: 3 };

describe('roadEdges', () => {
  it('finds both edges of a straight road with normals pointing away from it', () => {
    const edges = roadEdges(road, 100);
    expect(edges.length).toBeGreaterThan(100);
    for (const e of edges) {
      expect(Math.abs(e.x)).toBe(1);
      expect(e.nx).toBeCloseTo(Math.sign(e.x), 6);
      expect(e.nz).toBeCloseTo(0, 6);
    }
  });
});

describe('roadPropPlacements', () => {
  const edges = roadEdges(road, 100);

  it('puts fences and hedges only in town, beside the road and facing it, never on it', () => {
    const props = roadPropPlacements(
      edges,
      () => ({ town: 1, core: 0 }),
      (x) => onRoad(x),
      flat,
      opts,
    );
    const runs = props.filter((p) => p.kind === 'fence' || p.kind === 'hedge');
    expect(runs.length).toBeGreaterThan(10);
    expect(props.some((p) => p.kind === 'milestone' || p.kind === 'shrine')).toBe(false);
    for (const p of runs) {
      expect(Math.abs(p.x)).toBeCloseTo(1 + opts.fenceDist, 6);
      expect(onRoad(p.x)).toBe(false);
      // Local +z (sin a, cos a) points back toward the road.
      expect(Math.sin(p.angle) * Math.sign(p.x)).toBeCloseTo(-1, 6);
    }
    // One segment per fence block at most, so they do not pile up.
    const keys = runs.map((p) => `${Math.sign(p.x)}|${Math.floor(p.z / opts.fenceBlock)}`);
    expect(new Set(keys).size).toBe(keys.length);
  });

  it('keeps fences out of the town core and puts milestones and shrines in the country, sparsely', () => {
    expect(
      roadPropPlacements(
        edges,
        () => ({ town: 1, core: 1 }),
        (x) => onRoad(x),
        flat,
        opts,
      ).filter((p) => p.kind === 'fence' || p.kind === 'hedge'),
    ).toHaveLength(0);
    const country = roadPropPlacements(
      edges,
      () => ({ town: 0, core: 0 }),
      (x) => onRoad(x),
      flat,
      opts,
    );
    expect(country.every((p) => p.kind === 'milestone' || p.kind === 'shrine')).toBe(true);
    const miles = country.filter((p) => p.kind === 'milestone');
    expect(miles.length).toBeGreaterThan(0);
    // The road is 121 cells long: at most one per side per block it crosses.
    expect(miles.length).toBeLessThanOrEqual(2 * (Math.ceil(121 / opts.mileBlock) + 1));
  });

  it('skips slopes and spots where another road crosses', () => {
    const steep = (x: number) => x * 2;
    expect(
      roadPropPlacements(
        edges,
        () => ({ town: 1, core: 0 }),
        (x) => onRoad(x),
        steep,
        opts,
      ),
    ).toHaveLength(0);
    expect(
      roadPropPlacements(
        edges,
        () => ({ town: 1, core: 0 }),
        () => true,
        flat,
        opts,
      ),
    ).toHaveLength(0);
  });

  it('is repeatable for a seed', () => {
    const run = () =>
      roadPropPlacements(
        edges,
        () => ({ town: 0.7, core: 0 }),
        (x) => onRoad(x),
        flat,
        opts,
      );
    expect(run()).toEqual(run());
  });

  it('accepts hand-made edges', () => {
    const e: RoadEdge[] = [{ x: 0, z: 0, nx: 0, nz: 1 }];
    const [p] = roadPropPlacements(
      e,
      () => ({ town: 0, core: 0 }),
      () => false,
      flat,
      { ...opts, mileBlock: 1 },
    );
    expect(p!.kind).toBe('milestone');
    expect(p!.z).toBeCloseTo(opts.mileDist, 6);
    expect(Math.cos(p!.angle)).toBeCloseTo(-1, 6);
  });
});

describe('orientedFootprint', () => {
  it('turns with the prop, converts to BaK units and winds counter-clockwise', () => {
    const [hx, hz] = PROP_FOOTPRINT.fence;
    expect(hx).toBe(FENCE_LENGTH / 2);
    // Facing +x (angle pi/2): the fence runs along render z, i.e. BaK y.
    const f = orientedFootprint({ kind: 'fence', x: 10, z: -20, angle: Math.PI / 2 }, hx, hz, 100);
    expect(f.maxX - f.minX).toBeCloseTo(2 * hz * 100, 6);
    expect(f.maxY - f.minY).toBeCloseTo(2 * hx * 100, 6);
    expect((f.minX + f.maxX) / 2).toBeCloseTo(1000, 6);
    expect((f.minY + f.maxY) / 2).toBeCloseTo(2000, 6);
    let area = 0;
    for (let i = 0; i < 4; i++) {
      const j = (i + 1) % 4;
      area += f.points[i * 2]! * f.points[j * 2 + 1]! - f.points[j * 2]! * f.points[i * 2 + 1]!;
    }
    expect(area).toBeGreaterThan(0);
  });
});
