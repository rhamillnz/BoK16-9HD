/**
 * Road surface recipes (?pbr=1): what a stretch of road is made of and how worn it is. Each strip blends from its
 * country recipe (highway for cart roads, path for footpaths) to the village recipe as it nears a town.
 * By default each kind is a mix by place (see roadMixes.ts); ?village=1..4&highway=1..4&path=1..4 force one.
 *
 * All amounts are 0..1 unless noted.
 */
export interface RoadRecipe {
  name: string;
  /** Share of the surface that is cobbles / gravel (in patches); the rest is packed dirt. */
  cobble: number;
  gravel: number;
  /** Cobbles lost from the paving, leaving dirt holes. */
  missing: number;
  /** Mud patches (and mud in the ruts). */
  mud: number;
  /** Standing water in the ruts. */
  puddles: number;
  /** Grass creeping over the surface (the road strip turns see-through to the meadow). */
  grass: number;
  /** Depth of the wheel ruts (cart roads) or the worn centre line (paths); can exceed 1. */
  ruts: number;
  /** Grass and weeds on the crown between the ruts. */
  crown: number;
  /** Only the wheel tracks are bare (a two-track lane). */
  trackOnly: number;
  /** Visible width as a share of the strip. */
  width: number;
  /** Raggedness of the edges, and how much the track meanders within the strip. */
  ragged: number;
  /** Kerb stones and a cambered surface (paved roads). */
  kerb: number;
}

const base: Omit<RoadRecipe, 'name'> = {
  cobble: 0,
  gravel: 0,
  missing: 0,
  mud: 0,
  puddles: 0,
  grass: 0,
  ruts: 1,
  crown: 0.5,
  trackOnly: 0,
  width: 1,
  ragged: 0.5,
  kerb: 0,
};

/** Streets in and near villages. */
export const VILLAGE: readonly RoadRecipe[] = [
  {
    ...base,
    name: 'Old cobbles',
    cobble: 1,
    missing: 0.3,
    mud: 0.4,
    puddles: 0.35,
    grass: 0.2,
    ruts: 0.35,
    crown: 0,
    kerb: 1,
  },
  {
    ...base,
    name: 'Mud and stones',
    cobble: 0.45,
    missing: 0.4,
    mud: 0.65,
    puddles: 0.55,
    grass: 0.12,
    ruts: 0.9,
    crown: 0.2,
  },
  { ...base, name: 'Gravel street', gravel: 1, mud: 0.4, puddles: 0.4, grass: 0.15, ruts: 0.7, crown: 0.25 },
  { ...base, name: 'Packed earth lane', mud: 0.3, puddles: 0.25, grass: 0.25, ruts: 1, crown: 0.6 },
];

/** Cart roads out in the country. */
export const HIGHWAY: readonly RoadRecipe[] = [
  { ...base, name: 'Gravel road', gravel: 0.8, puddles: 0.15, grass: 0.12, ruts: 0.7, crown: 0.45 },
  { ...base, name: 'Overgrown old highway', cobble: 0.55, missing: 0.55, grass: 0.5, ruts: 0.25, crown: 0.3, kerb: 1 },
  { ...base, name: 'Rutted cart track', mud: 0.4, puddles: 0.5, grass: 0.2, ruts: 1.4, crown: 0.85 },
  { ...base, name: 'Grassy two-track', grass: 0.35, ruts: 0.7, crown: 0, trackOnly: 1 },
];

/** Footpaths. */
export const PATH: readonly RoadRecipe[] = [
  { ...base, name: 'Dirt footpath', ruts: 0.7, crown: 0, width: 0.85, ragged: 0.6 },
  { ...base, name: 'Grassy trail', grass: 0.55, ruts: 1, crown: 0, width: 0.55, ragged: 1 },
  {
    ...base,
    name: 'Stony path',
    gravel: 0.5,
    cobble: 0.2,
    missing: 0.6,
    ruts: 0.5,
    crown: 0,
    width: 0.75,
    ragged: 0.8,
  },
  { ...base, name: 'Sheep track', grass: 0.25, ruts: 0.8, crown: 0, width: 0.28, ragged: 1.4 },
];

/** The recipe chosen by URL parameter `key` (1-based), or the first. */
export function chosenRecipe(list: readonly RoadRecipe[], key: string): RoadRecipe {
  const n = typeof location === 'undefined' ? 1 : Number(new URLSearchParams(location.search).get(key) ?? 1);
  return list[Math.min(list.length, Math.max(1, Math.round(n) || 1)) - 1]!;
}
