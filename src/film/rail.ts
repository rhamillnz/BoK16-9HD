/**
 * Pure helpers for the flyover film's camera: a smoothed path you can sample by distance, easing curves and
 * keyed tracks. Units are whatever the caller uses (the film works in world render units).
 */

export interface P2 {
  x: number;
  z: number;
}

export const clamp01 = (v: number): number => Math.min(1, Math.max(0, v));
export const lerp = (a: number, b: number, u: number): number => a + (b - a) * u;
/** Smooth 0..1 ramp between e0 and e1 (cubic). */
export const smoothstep = (e0: number, e1: number, v: number): number => {
  const u = clamp01((v - e0) / (e1 - e0));
  return u * u * (3 - 2 * u);
};

/**
 * Value of a keyed track at `t`: keys are [t, value] in time order, eased between neighbours, held flat
 * outside the first and last key.
 */
export function track(keys: readonly (readonly [number, number])[], t: number): number {
  if (keys.length === 0) return 0;
  if (t <= keys[0]![0]) return keys[0]![1];
  for (let i = 1; i < keys.length; i++) {
    const [t1, v1] = keys[i]!;
    if (t <= t1) {
      const [t0, v0] = keys[i - 1]!;
      return lerp(v0, v1, smoothstep(t0, t1, t));
    }
  }
  return keys[keys.length - 1]![1];
}

/**
 * Fraction 0..1 of a move from t0 to t1 with a trapezoid speed profile: it speeds up over `rampIn` seconds,
 * cruises, and slows over `rampOut` seconds. Continuous position and speed.
 */
export function trapezoid(t: number, t0: number, t1: number, rampIn: number, rampOut: number): number {
  if (t <= t0) return 0;
  if (t >= t1) return 1;
  const d = t1 - t0;
  const a = Math.min(rampIn, d / 2);
  const b = Math.min(rampOut, d / 2);
  const area = d - a / 2 - b / 2; // distance at unit cruise speed
  const u = t - t0;
  let s: number;
  if (u < a) s = (u * u) / (2 * a);
  else if (u < d - b) s = a / 2 + (u - a);
  else {
    const r = d - u; // time left
    s = area - (r * r) / (2 * b);
  }
  return s / area;
}

/** Chaikin corner cutting: rounds a staircase polyline into a smooth curve, keeping both ends. */
export function chaikin(points: readonly P2[], iterations = 3): P2[] {
  let pts = points.slice();
  for (let k = 0; k < iterations; k++) {
    if (pts.length < 3) return pts;
    const out: P2[] = [pts[0]!];
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i]!;
      const b = pts[i + 1]!;
      out.push({ x: a.x * 0.75 + b.x * 0.25, z: a.z * 0.75 + b.z * 0.25 });
      out.push({ x: a.x * 0.25 + b.x * 0.75, z: a.z * 0.25 + b.z * 0.75 });
    }
    out.push(pts[pts.length - 1]!);
    pts = out;
  }
  return pts;
}

/** A polyline sampled by distance along it. */
export class Polyline {
  private readonly cum: number[] = [0];
  constructor(readonly points: readonly P2[]) {
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1]!;
      const b = points[i]!;
      this.cum.push(this.cum[i - 1]! + Math.hypot(b.x - a.x, b.z - a.z));
    }
  }

  get length(): number {
    return this.cum[this.cum.length - 1]!;
  }

  /** Point at distance `s` (clamped to the ends). */
  at(s: number): P2 {
    const pts = this.points;
    if (s <= 0) return pts[0]!;
    if (s >= this.length) return pts[pts.length - 1]!;
    let lo = 0;
    let hi = this.cum.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (this.cum[mid]! <= s) lo = mid;
      else hi = mid;
    }
    const u = (s - this.cum[lo]!) / (this.cum[hi]! - this.cum[lo]! || 1);
    const a = pts[lo]!;
    const b = pts[hi]!;
    return { x: lerp(a.x, b.x, u), z: lerp(a.z, b.z, u) };
  }
}

/** Running maximum over a window of ±`radius` samples. */
export function runningMax(values: readonly number[], radius: number): number[] {
  return values.map((_, i) => {
    let m = -Infinity;
    for (let k = Math.max(0, i - radius); k <= Math.min(values.length - 1, i + radius); k++)
      m = Math.max(m, values[k]!);
    return m;
  });
}

/** Gaussian blur of a 1-D series (sigma in samples), with the ends held. */
export function blur(values: readonly number[], sigma: number): number[] {
  const r = Math.ceil(sigma * 3);
  const w: number[] = [];
  for (let k = -r; k <= r; k++) w.push(Math.exp(-(k * k) / (2 * sigma * sigma)));
  return values.map((_, i) => {
    let sum = 0;
    let ws = 0;
    for (let k = -r; k <= r; k++) {
      const j = Math.min(values.length - 1, Math.max(0, i + k));
      sum += values[j]! * w[k + r]!;
      ws += w[k + r]!;
    }
    return sum / ws;
  });
}
