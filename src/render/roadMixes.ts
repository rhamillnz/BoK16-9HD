import { float, smoothstep } from 'three/tsl';
import { HIGHWAY, PATH, type RoadRecipe, VILLAGE, chosenRecipe } from './roadRecipes';

/* eslint-disable @typescript-eslint/no-explicit-any */
/** TSL nodes describing the spot being shaded (all 0..1). */
export interface Place {
  /** Town weight (1 in and around a town). */
  town: any;
  /** 0 near towns, 1 far out in the wilds. */
  remote: any;
  /** 1 in a dense town centre. */
  core: any;
  /** Smooth noise 0..1 at world scale `scale`, for picking variety along a road. */
  noise: (scale: number, offset: number) => any;
}

/** Which recipes to blend at a spot, and how much of each (weights need not sum to 1). */
export type RecipeMix = (place: Place) => { recipe: RoadRecipe; w: any }[];

const one =
  (recipe: RoadRecipe): RecipeMix =>
  () => [{ recipe, w: float(1) }];
/** Noise picking one of two recipes in stretches a few hundred units long. */
const split = (place: Place, offset: number) => smoothstep(0.42, 0.58, place.noise(0.004, offset));

/**
 * Town streets: cobbles or mud-and-stones in the centre, gravel streets elsewhere in town, packed-earth lanes
 * on the outskirts (the town weight there is below 1).
 */
const villageMix: RecipeMix = (place) => {
  const inner = smoothstep(0.8, 0.97, place.town);
  const centre = place.core.mul(inner);
  const pick = split(place, 11.3);
  return [
    { recipe: VILLAGE[0]!, w: centre.mul(pick) },
    { recipe: VILLAGE[1]!, w: centre.mul(float(1).sub(pick)) },
    { recipe: VILLAGE[2]!, w: inner.mul(float(1).sub(place.core)) },
    { recipe: VILLAGE[3]!, w: float(1).sub(inner) },
  ];
};

/** Cart roads: an old paved highway near towns, gravel road in between, rutted or two-track lanes far out. */
const highwayMix: RecipeMix = (place) => {
  const near = float(1).sub(smoothstep(0.04, 0.16, place.remote));
  const far = smoothstep(0.5, 0.75, place.remote);
  const pick = split(place, 23.7);
  return [
    { recipe: HIGHWAY[0]!, w: float(1).sub(near).sub(far).max(0) },
    { recipe: HIGHWAY[1]!, w: near },
    { recipe: HIGHWAY[2]!, w: far.mul(pick) },
    { recipe: HIGHWAY[3]!, w: far.mul(float(1).sub(pick)) },
  ];
};

/** Footpaths: stony path as the norm, stretches of dirt footpath or grassy trail for variety, sheep tracks far out. */
const pathMix: RecipeMix = (place) => {
  // Far out, about half the footpath stretches thin to sheep tracks.
  const far = smoothstep(0.45, 0.7, place.remote).mul(smoothstep(0.4, 0.55, place.noise(0.004, 63.5)));
  const dirt = smoothstep(0.62, 0.72, place.noise(0.005, 37.1));
  const grassy = smoothstep(0.62, 0.72, place.noise(0.005, 51.9));
  const varied = float(1).sub(far);
  return [
    { recipe: PATH[0]!, w: varied.mul(dirt) },
    { recipe: PATH[1]!, w: varied.mul(grassy) },
    { recipe: PATH[2]!, w: varied.mul(float(1).sub(dirt).sub(grassy).max(0.05)) },
    { recipe: PATH[3]!, w: far },
  ];
};

const asked = (key: string) => typeof location !== 'undefined' && new URLSearchParams(location.search).has(key);

/** The mix for each kind of road; `?village=n` etc. force a single recipe everywhere (for comparisons). */
export const villageRecipes = (): RecipeMix => (asked('village') ? one(chosenRecipe(VILLAGE, 'village')) : villageMix);
export const highwayRecipes = (): RecipeMix => (asked('highway') ? one(chosenRecipe(HIGHWAY, 'highway')) : highwayMix);
export const pathRecipes = (): RecipeMix => (asked('path') ? one(chosenRecipe(PATH, 'path')) : pathMix);
