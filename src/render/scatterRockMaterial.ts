import * as THREE from 'three/webgpu';
import {
  Fn,
  abs,
  attribute,
  float,
  mix,
  mx_noise_float,
  normalWorld,
  positionLocal,
  positionWorld,
  smoothstep,
  vec3,
} from 'three/tsl';
import { ROCK_SINK, SCATTER_BUSHES, SCATTER_ROCKS, SCATTER_SCREE } from './scatter';
import { bumpedNormal } from './bump';
import { HILL_BOUNCE, MOSS, SCRUB, rockRegion } from './hillMaterial';
import { type RockMaps, ROCK_TILE, triplanar } from './pbrRock';

/** Stone colours (linear), close to the hill rock in hillMaterial.ts: weathered grey-brown with pale lichen. */
const STONE_DARK = vec3(0.13, 0.115, 0.095);
const STONE_LIGHT = vec3(0.3, 0.27, 0.235);
const LICHEN = vec3(0.3, 0.32, 0.2);
/** Fraction of the albedo added as unlit bounce light, so shaded faces never go black. */
const BOUNCE = 0.4;

const isScatterRock = (name: string): boolean => (SCATTER_ROCKS as readonly string[]).includes(name);
const isScree = (name: string): boolean => (SCATTER_SCREE as readonly string[]).includes(name) && name !== 'rockpile';

/** World units per repeat of the cliff rock maps on boulders: finer than the cliffs, so a boulder shows real grain. */
export const BOULDER_TILE_DEFAULT = ROCK_TILE / 2;
/** Soil in crevices and splashed up the foot of each stone (linear). */
const SOIL = vec3(0.075, 0.058, 0.04);
/** Height (model units above the ground line) of the dark, damp contact band and of the soil splash. */
const CONTACT_BAND = 0.12;
const SPLASH_BAND = 0.3;

/** Brightness multiplier on the boulder stone (picked by Decision 2 between 1, 1.25 and 1.5). */
export const BOULDER_BRIGHTNESS_DEFAULT = 1.25;

/** A positive number from the URL (?name=), for side-by-side comparisons, else `fallback`. */
function urlNumber(name: string, fallback: number): number {
  const q = typeof location !== 'undefined' ? Number(new URLSearchParams(location.search).get(name)) : NaN;
  return q > 0 ? q : fallback;
}

/**
 * ?pbr=1 boulders: the cliff's Tatami rock maps (triplanar, finer), coloured by the same regional tint and strata
 * bands as the hill they sit on, with dirt in the crevices, moss on the upward faces and a dark, soiled band where
 * they meet the ground. `contact` is off for the flat scree stones, which lie on the ground rather than in it.
 */
export interface BoulderMaps {
  rock: RockMaps;
  moss: RockMaps;
}

/** World units per repeat of the moss maps. */
const MOSS_TILE = 3;

const pbrCache = new Map<string, THREE.MeshStandardNodeMaterial>();
export function scatterRockMaterialPbr(
  { rock: maps, moss: mossMaps }: BoulderMaps,
  contact = true,
): THREE.MeshStandardNodeMaterial {
  const key = `${maps.basecolor.uuid}:${mossMaps.basecolor.uuid}:${contact}`;
  const hit = pbrCache.get(key);
  if (hit) return hit;
  const tile = urlNumber('rocktile', BOULDER_TILE_DEFAULT);
  const bright = urlNumber('rockbright', BOULDER_BRIGHTNESS_DEFAULT);
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 1, metalness: 0 });
  const colour = triplanar(maps.basecolor, tile).rgb;
  const ao = triplanar(maps.ao, tile).r;
  const height = triplanar(maps.height, tile).r;
  const mossColourMap = triplanar(mossMaps.basecolor, MOSS_TILE).rgb;
  const mossHeight = triplanar(mossMaps.height, MOSS_TILE).r;
  // Raw model-space height: the scatter sinks every boulder ROCK_SINK into the ground, so that is the ground line.
  const above = attribute('position', 'vec3').y.sub(ROCK_SINK);
  // Moss cushions on the tops, creeping down in patches: the moss texture's own height decides where each cushion
  // ends, so the edge is clumpy rather than a smooth line. Tinted a little toward this region's hillside plants.
  const up = smoothstep(0.3, 0.9, normalWorld.y);
  const patch = mx_noise_float(positionWorld.mul(0.7).add(3.3)).mul(0.5).add(0.5);
  const moss = smoothstep(0.5, 0.62, up.mul(0.75).add(patch.mul(0.5)).add(mossHeight.sub(0.5).mul(0.7)).sub(0.3));
  const albedo = Fn(() => {
    const p = positionWorld;
    const { bands, region2, rockTint } = rockRegion();
    const stone = colour
      .mul(mix(vec3(1), rockTint, 0.5))
      .mul(bands.mul(0.3).add(0.85))
      .mul(ao)
      .mul(bright);
    // Soil packed into the crevices (low AO) and the deep cracks (low height).
    const crevice = smoothstep(0.75, 0.35, ao)
      .max(smoothstep(0.35, 0.1, height))
      .mul(0.6);
    const dirty = mix(stone, SOIL.mul(ao.add(0.4)), crevice);
    const mossColour = mossColourMap.mul(mix(vec3(1), mix(SCRUB, MOSS, smoothstep(0.35, 0.65, region2)).mul(9), 0.25));
    const mossy = mix(dirty, mossColour, moss);
    if (!contact) return mossy;
    // Contact: soil splashed up the foot in a ragged edge, and a dark damp band right at the ground.
    const ragged = mx_noise_float(p.mul(2.2).add(7.7)).mul(0.25);
    const splash = float(1).sub(smoothstep(0.0, SPLASH_BAND, above.add(ragged)));
    const band = float(1).sub(smoothstep(0.0, CONTACT_BAND, above.add(ragged.mul(0.5))));
    return mix(mossy, SOIL.mul(ao.add(0.3)), splash.mul(0.55)).mul(float(1).sub(band.mul(0.55)));
  })();
  material.colorNode = albedo;
  material.emissiveNode = albedo.mul(HILL_BOUNCE);
  material.roughnessNode = triplanar(maps.roughness, tile).r.max(0.6);
  // Map relief plus soft lumps, scaled to the finer tile.
  const lumps = mx_noise_float(positionWorld.mul(1.7)).mul(0.04);
  material.normalNode = bumpedNormal(mix(height.mul(0.6 * (tile / ROCK_TILE)), mossHeight.mul(0.12), moss).add(lumps));
  pbrCache.set(key, material);
  return material;
}

/** One shared material for every scattered boulder: banded grey-brown stone, lichen on top faces and rims. */
let shared: THREE.MeshStandardNodeMaterial | undefined;
export function scatterRockMaterial(): THREE.MeshStandardNodeMaterial {
  if (shared) return shared;
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 1, metalness: 0 });
  const albedo = Fn(() => {
    const p = positionWorld;
    const band = mx_noise_float(vec3(p.x.mul(0.9), p.y.mul(2.6), p.z.mul(0.9)))
      .mul(0.5)
      .add(0.5);
    const blotch = mx_noise_float(p.mul(2.4).add(4.2)).mul(0.5).add(0.5);
    const stone = mix(STONE_DARK, STONE_LIGHT, band.mul(0.6).add(blotch.mul(0.4)));
    // Lichen: patchy, favouring upward-facing surfaces.
    const up = smoothstep(0.35, 0.9, normalWorld.y);
    const patches = smoothstep(0.45, 0.7, mx_noise_float(p.mul(3.1).add(9.7)).mul(0.5).add(0.5));
    return mix(stone, LICHEN, up.mul(patches).mul(0.7));
  })();
  material.colorNode = albedo;
  material.emissiveNode = albedo.mul(BOUNCE);
  const lumps = mx_noise_float(positionLocal.mul(4.0))
    .mul(0.5)
    .add(abs(mx_noise_float(positionLocal.mul(9.0))).mul(0.25));
  material.normalNode = bumpedNormal(lumps.mul(float(0.06)));
  shared = material;
  return material;
}

/** Share of the foliage colour added as unlit bounce light (the kit's bush materials go near-black in shade). */
const FOLIAGE_BOUNCE = 0.45;
const foliageCache = new Map<THREE.Material, THREE.Material>();

/** A copy of a foliage material that also glows with its own colour, so shaded plants stay green. */
function foliageMaterial(src: THREE.Material): THREE.Material {
  let out = foliageCache.get(src);
  if (out) return out;
  const m = (src as THREE.MeshStandardMaterial).clone();
  m.emissive = new THREE.Color(FOLIAGE_BOUNCE, FOLIAGE_BOUNCE, FOLIAGE_BOUNCE);
  m.emissiveMap = m.map;
  if (!m.map) m.emissive.copy(m.color).multiplyScalar(FOLIAGE_BOUNCE);
  foliageCache.set(src, (out = m));
  return out;
}

/**
 * Scatter models drawn with their own look: boulders get the stone material (with `rock`, the ?pbr=1 one, which scree
 * stones get too), bushes a bounce-lit copy of theirs.
 */
export function applyScatterRockMaterial(name: string, meshes: readonly THREE.Mesh[], rock?: BoulderMaps): void {
  if (isScatterRock(name)) {
    const m = rock ? scatterRockMaterialPbr(rock) : scatterRockMaterial();
    for (const mesh of meshes) mesh.material = m;
  } else if (rock && isScree(name)) {
    for (const mesh of meshes) mesh.material = scatterRockMaterialPbr(rock, false);
  } else if ((SCATTER_BUSHES as readonly string[]).includes(name)) {
    for (const mesh of meshes) {
      // TreeGen plants (?pbr=1) glow already; a clone of their node material would also lose its alpha cutout.
      if (!Array.isArray(mesh.material) && !mesh.material.name.startsWith('tg:'))
        mesh.material = foliageMaterial(mesh.material);
    }
  }
}
