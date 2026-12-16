import type { RoadMask } from '../world/followRoad';
import type { WorldItem } from '../formats/world';

/** Building models that make a place a town for the film's purposes. */
export const TOWN_BUILDINGS: ReadonlySet<string> = new Set(['inn', 'house', 'house1', 'blcksmth', 'temple', 'church']);

export interface Route {
  /** Road cells from the start to the first town, in BaK units (x east, y north). */
  path: { x: number; y: number }[];
  /** The first building reached along the road, and every building within `townRadius` of it. */
  first: { name: string; x: number; y: number };
  town: { name: string; x: number; y: number }[];
}

/**
 * Walks the road from the road cell nearest `start` (breadth-first over a `step`-sized grid) and returns the
 * path to the first town building it reaches. BaK units throughout.
 */
export function routeToFirstTown(
  mask: RoadMask,
  items: readonly WorldItem[],
  names: readonly string[],
  start: { x: number; y: number },
  bounds: { minX: number; maxX: number; minY: number; maxY: number },
  step = 400,
  townRadius = 12_000,
): Route | undefined {
  const W = Math.ceil((bounds.maxX - bounds.minX) / step);
  const H = Math.ceil((bounds.maxY - bounds.minY) / step);
  const road = new Uint8Array(W * H);
  for (let j = 0; j < H; j++)
    for (let i = 0; i < W; i++)
      road[j * W + i] = mask.get(bounds.minX + (i + 0.5) * step, bounds.minY + (j + 0.5) * step) ? 1 : 0;
  const cellOf = (x: number, y: number) => [Math.floor((x - bounds.minX) / step), Math.floor((y - bounds.minY) / step)];
  const centre = (c: number) => ({
    x: bounds.minX + ((c % W) + 0.5) * step,
    y: bounds.minY + (Math.floor(c / W) + 0.5) * step,
  });

  const [si, sj] = cellOf(start.x, start.y) as [number, number];
  let seed = -1;
  let bestD = Infinity;
  for (let j = 0; j < H; j++)
    for (let i = 0; i < W; i++) {
      if (!road[j * W + i]) continue;
      const d = (i - si) ** 2 + (j - sj) ** 2;
      if (d < bestD) [bestD, seed] = [d, j * W + i];
    }
  if (seed < 0) return undefined;

  const dist = new Int32Array(W * H).fill(-1);
  const prev = new Int32Array(W * H).fill(-1);
  const queue = [seed];
  dist[seed] = 0;
  for (let h = 0; h < queue.length; h++) {
    const c = queue[h]!;
    const i = c % W;
    const j = Math.floor(c / W);
    for (let dj = -1; dj <= 1; dj++)
      for (let di = -1; di <= 1; di++) {
        const ni = i + di;
        const nj = j + dj;
        if ((di === 0 && dj === 0) || ni < 0 || nj < 0 || ni >= W || nj >= H) continue;
        const n = nj * W + ni;
        if (!road[n] || dist[n]! >= 0) continue;
        dist[n] = dist[c]! + 1;
        prev[n] = c;
        queue.push(n);
      }
  }

  // The building closest to the start by road (its nearest reached road cell within 10 cells).
  let first: { name: string; x: number; y: number; cell: number; d: number } | undefined;
  const buildings: { name: string; x: number; y: number }[] = [];
  for (const it of items) {
    const name = names[it.type];
    if (!name || !TOWN_BUILDINGS.has(name)) continue;
    buildings.push({ name, x: it.x, y: it.y });
    const [ci, cj] = cellOf(it.x, it.y) as [number, number];
    for (let dj = -10; dj <= 10; dj++)
      for (let di = -10; di <= 10; di++) {
        const ni = ci + di;
        const nj = cj + dj;
        if (ni < 0 || nj < 0 || ni >= W || nj >= H) continue;
        const n = nj * W + ni;
        if (dist[n]! < 0) continue;
        if (!first || dist[n]! < first.d) first = { name, x: it.x, y: it.y, cell: n, d: dist[n]! };
      }
  }
  if (!first) return undefined;

  const path: { x: number; y: number }[] = [];
  for (let c = first.cell; c >= 0; c = prev[c]!) path.push(centre(c));
  path.reverse();
  const town = buildings.filter((b) => Math.hypot(b.x - first!.x, b.y - first!.y) <= townRadius);
  return { path, first: { name: first.name, x: first.x, y: first.y }, town };
}
