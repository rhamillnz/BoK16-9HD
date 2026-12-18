import { describe, expect, it } from 'vitest';
import { GUST_SPEED, WIND_DIR, gustAt } from './windField';

describe('gustAt', () => {
  it('is in [0, 1] and has both calm and gusty ground', () => {
    let calm = 0;
    let gusty = 0;
    for (let i = 0; i < 2000; i++) {
      const g = gustAt(i * 1.37, i * -2.11, i * 0.05);
      expect(g).toBeGreaterThanOrEqual(0);
      expect(g).toBeLessThanOrEqual(1);
      if (g < 0.05) calm++;
      if (g > 0.4) gusty++;
    }
    expect(calm).toBeGreaterThan(400);
    expect(gusty).toBeGreaterThan(200);
  });

  it('travels downwind at GUST_SPEED (with its slow sideways drift nearly still)', () => {
    for (const [x, z] of [
      [3, 7],
      [-40, 12],
      [100, -55],
    ] as const) {
      const dt = 0.5;
      const ahead = gustAt(x + WIND_DIR[0] * GUST_SPEED * dt, z + WIND_DIR[1] * GUST_SPEED * dt, 10 + dt);
      expect(Math.abs(ahead - gustAt(x, z, 10))).toBeLessThan(0.05);
    }
  });

  it('keeps the wind direction a unit vector', () => {
    expect(Math.hypot(...WIND_DIR)).toBeCloseTo(1, 9);
  });
});
