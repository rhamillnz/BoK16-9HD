import { describe, expect, it } from 'vitest';
import {
  DEFAULT_TUFTS,
  LEDGE_TUFT,
  RIM_TUFT,
  TUFT_CELL,
  TUFT_HEIGHT,
  binTriangles,
  ledgeTufts,
  patchField,
  tuftGeometry,
  viewFocus,
} from './ledgeTufts';

/** A horizontal square facing up, side `size` at height `y`, corner at (x0, z0). */
function square(x0: number, z0: number, size: number, y: number): number[] {
  const x1 = x0 + size;
  const z1 = z0 + size;
  return [x0, y, z0, x0, y, z1, x1, y, z0, x1, y, z0, x0, y, z1, x1, y, z1];
}
/** A vertical wall along x (0..len) at z, from y = 0 up to `height`, facing +z. */
function wall(len: number, height: number, z: number): number[] {
  return [0, 0, z, len, 0, z, 0, height, z, len, 0, z, len, height, z, 0, height, z];
}
const pos = (m: { matrix: { elements: ArrayLike<number> } }) => ({
  x: m.matrix.elements[4 * 3]!,
  y: m.matrix.elements[13]!,
  z: m.matrix.elements[14]!,
});
/** Far-off low ground, so the hill's foot is at y = 0. */
const ground = square(30, 30, 4, 0);
const opts = { ...DEFAULT_TUFTS, seed: 1 };

describe('patchField', () => {
  it('is in [0, 1], repeatable, seed-dependent and smooth', () => {
    let differs = 0;
    for (let i = 0; i < 200; i++) {
      const x = i * 3.7;
      const z = i * -2.3;
      const f = patchField(x, z, 9, 4);
      expect(f).toBeGreaterThanOrEqual(0);
      expect(f).toBeLessThanOrEqual(1);
      expect(f).toBe(patchField(x, z, 9, 4));
      if (Math.abs(f - patchField(x, z, 9, 5)) > 1e-6) differs++;
      expect(Math.abs(f - patchField(x + 0.01, z, 9, 4))).toBeLessThan(0.05);
    }
    expect(differs).toBeGreaterThan(100);
  });
});

describe('ledgeTufts', () => {
  const mesa = [...square(0, 0, 20, 10), ...ground];

  it('is repeatable for a seed', () => {
    const run = () => ledgeTufts(mesa, opts).map((p) => p.name + p.matrix.elements.join());
    expect(run()).toEqual(run());
  });

  it('puts tufts on a top well above the foot, on its surface', () => {
    const res = ledgeTufts(mesa, { ...opts, patchFloor: 1 }).filter((p) => p.name === LEDGE_TUFT);
    expect(res.length).toBeGreaterThan(100);
    for (const r of res) {
      const p = pos(r);
      expect(p.y).toBeCloseTo(10, 6);
      expect(p.x).toBeGreaterThanOrEqual(0);
      expect(p.x).toBeLessThanOrEqual(20);
      expect(p.z).toBeGreaterThanOrEqual(0);
      expect(p.z).toBeLessThanOrEqual(20);
    }
  });

  it('leaves the plains (no height above the foot) and steep faces bare', () => {
    expect(ledgeTufts(square(0, 0, 20, 0), { ...opts, patchFloor: 1 })).toHaveLength(0);
    // A slope rising 1 in 1 (normal.y about 0.71, below minNormalY).
    const slope = [0, 10, 0, 0, 30, 20, 20, 10, 0, 20, 10, 0, 0, 30, 20, 20, 30, 20];
    const res = ledgeTufts([...slope, ...ground], { ...opts, patchFloor: 1 });
    expect(res.filter((p) => p.name === LEDGE_TUFT)).toHaveLength(0);
  });

  it('hangs rim tufts along the top edge of a wall, leaning out over it', () => {
    const box = [...square(0, 0, 20, 10), ...wall(20, 10, 20), ...ground];
    const rims = ledgeTufts(box, { ...opts, rimFloor: 1 }).filter((p) => p.name === RIM_TUFT);
    expect(rims.length).toBeGreaterThan(20);
    for (const r of rims) {
      const p = pos(r);
      expect(Math.abs(p.z - 20)).toBeLessThan(0.1);
      expect(p.y).toBeCloseTo(10, 2);
      // The tuft's up axis (matrix column 1) tips out toward +z, the wall's face.
      const e = r.matrix.elements;
      const len = Math.hypot(e[4]!, e[5]!, e[6]!);
      expect(e[6]! / len).toBeGreaterThan(0.3);
    }
  });

  it('puts no rim tufts on a wall with no top behind it, nor down its sloping side edges', () => {
    const lone = [...wall(20, 10, 20), ...ground];
    expect(ledgeTufts(lone, { ...opts, rimFloor: 1 }).filter((p) => p.name === RIM_TUFT)).toHaveLength(0);
    const box = [...square(0, 0, 20, 10), ...wall(20, 10, 20), ...ground];
    for (const r of ledgeTufts(box, { ...opts, rimFloor: 1 }).filter((p) => p.name === RIM_TUFT))
      expect(pos(r).y).toBeGreaterThan(9.9);
  });

  it('respects the cap', () => {
    expect(ledgeTufts(mesa, { ...opts, patchFloor: 1, maxTufts: 25 })).toHaveLength(25);
  });

  it('only places on the given subset of triangles', () => {
    // Triangles 0-1 are the top; 2-3 the ground (which gets none anyway), so test with the top left out.
    expect(ledgeTufts(mesa, { ...opts, patchFloor: 1 }, undefined, [2, 3])).toHaveLength(0);
    expect(ledgeTufts(mesa, { ...opts, patchFloor: 1 }, undefined, [0]).length).toBeGreaterThan(20);
  });
});

describe('binTriangles', () => {
  it('puts every triangle in exactly one bin: the cell of its centroid', () => {
    const tris = [...square(-30, 5, 60, 3), ...square(100, -70, 10, 0)];
    const bins = binTriangles(tris);
    const seen: number[] = [];
    for (const [key, list] of bins) {
      const [cx, cz] = key.split(',').map(Number);
      for (const t of list) {
        seen.push(t);
        const i = t * 9;
        expect(Math.floor((tris[i]! + tris[i + 3]! + tris[i + 6]!) / 3 / TUFT_CELL)).toBe(cx);
        expect(Math.floor((tris[i + 2]! + tris[i + 5]! + tris[i + 8]!) / 3 / TUFT_CELL)).toBe(cz);
      }
    }
    expect(seen.sort((a, b) => a - b)).toEqual(Array.from({ length: tris.length / 9 }, (_, i) => i));
  });
});

describe('viewFocus', () => {
  it('follows the view ray to the ledge plane, or looks a fixed distance ahead, capped', () => {
    expect(viewFocus({ x: 0, y: 50, z: 0 }, { x: 0, y: -1, z: 0 }, 10)).toEqual({ x: 0, z: 0 });
    const s = Math.SQRT1_2;
    const f = viewFocus({ x: 0, y: 50, z: 0 }, { x: s, y: -s, z: 0 }, 10);
    expect(f.x).toBeCloseTo(40, 6);
    expect(f.z).toBeCloseTo(0, 6);
    expect(viewFocus({ x: 0, y: 50, z: 0 }, { x: 0, y: 0, z: 1 }, 10)).toEqual({ x: 0, z: 40 });
    const far = viewFocus({ x: 0, y: 500, z: 0 }, { x: 0.998, y: -0.06, z: 0 }, 10, 40, 260);
    expect(Math.hypot(far.x, far.z)).toBeLessThanOrEqual(260);
  });
});

describe('tuftGeometry', () => {
  it('is an indexed fan of blades from the ground up, taller for rim tufts', () => {
    const height = (long: boolean) => {
      const g = tuftGeometry(long);
      expect(g.index).not.toBeNull();
      const y = g.getAttribute('position');
      let max = -Infinity;
      for (let i = 0; i < y.count; i++) {
        expect(y.getY(i)).toBeGreaterThanOrEqual(0);
        max = Math.max(max, y.getY(i));
      }
      return max;
    };
    const short = height(false);
    expect(short).toBeLessThanOrEqual(TUFT_HEIGHT);
    expect(height(true)).toBeGreaterThan(short);
    expect(height(true)).toBeLessThanOrEqual(TUFT_HEIGHT * 1.5);
  });
});
