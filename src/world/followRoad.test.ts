import { describe, expect, it } from 'vitest';
import { followRoad, onRoadCentre, roadRun, waysOn, type RoadMask } from './followRoad';

/** A road 400 units wide along the y axis (north), from y = 0 to y = 5000. */
const straight: RoadMask = { get: (x, y) => Math.abs(x) <= 200 && y >= 0 && y <= 5000 };
/** That road, splitting at y = 2000 into a branch north-east and one north-west. */
const forked: RoadMask = {
  get: (x, y) =>
    (Math.abs(x) <= 200 && y >= 0 && y <= 2000) ||
    (y > 1800 && Math.abs(x - (y - 2000)) <= 200) ||
    (y > 1800 && Math.abs(x + (y - 2000)) <= 200),
};

describe('follow road (manual p. 16)', () => {
  it('measures how far the road runs ahead', () => {
    expect(roadRun(straight, 0, 1000, 0)).toBe(2500);
    expect(roadRun(straight, 0, 4500, 0)).toBe(500);
    expect(roadRun(straight, 0, 1000, 64)).toBe(200);
  });

  it('only switches on in the middle of the road', () => {
    expect(onRoadCentre(straight, 0, 1000, 0)).toBe(true);
    expect(onRoadCentre(straight, 180, 1000, 0)).toBe(false);
    expect(onRoadCentre(straight, 900, 1000, 0)).toBe(false);
  });

  it('turns the party along the road when it faces a little off it', () => {
    const step = followRoad(straight, 0, 1000, 10);
    expect(step.kind).toBe('steer');
    const h = (step as { heading: number }).heading;
    expect(Math.min(h, 256 - h)).toBeLessThan(6);
  });

  it('follows a wide road round a right-angle bend without calling it a fork', () => {
    // 800 wide: north along x = 0 up to y = 3000, then east along y = 3000.
    const bend: RoadMask = {
      get: (x, y) => (Math.abs(x) <= 400 && y >= 0 && y <= 3400) || (Math.abs(y - 3000) <= 400 && x >= -400),
    };
    let x = 0;
    let y = 200;
    let heading = 0;
    for (let i = 0; i < 200 && x < 3000; i++) {
      const step = followRoad(bend, x, y, heading);
      expect(step.kind).toBe('steer');
      const d = (((step as { heading: number }).heading - heading + 384) % 256) - 128;
      heading = (heading + d * 0.5 + 256) % 256;
      x += -Math.sin((heading / 128) * Math.PI) * 60;
      y += Math.cos((heading / 128) * Math.PI) * 60;
      expect(bend.get(x, y)).toBe(true);
    }
    expect(x).toBeGreaterThanOrEqual(3000);
  });

  it('stops at a fork until the party picks a branch, and at the road end', () => {
    expect(waysOn(forked, 0, 1900, 0)).toHaveLength(2);
    expect(followRoad(forked, 0, 1900, 0)).toEqual({ kind: 'fork' });
    const picked = followRoad(forked, 0, 1900, 224, true);
    expect(picked.kind).toBe('steer');
    expect(followRoad(straight, 0, 4900, 0)).toEqual({ kind: 'end' });
  });
});
