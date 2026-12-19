import * as THREE from 'three/webgpu';
import {
  Fn,
  float,
  mix,
  mx_noise_float,
  normalWorld,
  positionWorld,
  smoothstep,
  step,
  texture,
  uv,
  vec2,
  vec3,
} from 'three/tsl';
import { bumpedNormal } from './bump';
import { type CliffFootNode, cliffFootDist, footScree, footWobble } from './cliffFootNode';
import { type PbrMaps, colourDetail, groundSample } from './pbrRock';

/** Noise scales in world units (1 unit = 100 game units): macro hides tiling, patches add colour drift. */
export const TERRAIN_MACRO_SCALE = 0.035;
export const TERRAIN_PATCH_SCALE = 0.11;
/** Slope-based darkening: faces steeper than SLOPE_START (1 − normal.y) fade towards SLOPE_DARKEN. */
export const SLOPE_START = 0.12;
export const SLOPE_END = 0.6;
export const SLOPE_DARKEN = 0.4;

/**
 * Stylised terrain: the original per-terrain palette texture, broken up by cheap procedural layers so
 * the recognisable colours survive but the repeat pattern does not. All TSL, no custom shaders.
 */
export function createTerrainMaterial(map: THREE.Texture, strip: number): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 1, metalness: 0, side: THREE.DoubleSide });
  const seed = vec2(strip * 17.3, strip * 5.1);

  material.colorNode = Fn(() => {
    const p = positionWorld.xz.add(seed);
    const base = texture(map, uv()).rgb;
    // A second, rotated and rescaled sample, mixed in by macro noise, de-correlates the repeat.
    const uv2 = vec2(uv().x.mul(0.37).add(uv().y.mul(0.19)), uv().y.mul(0.37).sub(uv().x.mul(0.19)));
    const alt = texture(map, uv2).rgb;
    const macro = mx_noise_float(p.mul(TERRAIN_MACRO_SCALE)).mul(0.5).add(0.5);
    const mixed = mix(base, alt, smoothstep(0.35, 0.65, macro).mul(0.6));

    // Low-frequency patches: brightness drift plus a warm/cool tint.
    const patch = mx_noise_float(p.mul(TERRAIN_PATCH_SCALE).add(31.7));
    const tint = vec3(1.0, 1.0, 1.0).add(vec3(0.07, 0.03, -0.06).mul(patch));
    const shaded = mixed.mul(tint).mul(float(1).add(patch.mul(0.14)));

    // Steep faces read darker (cliff/bank shading); flat ground keeps the palette colour.
    const slope = float(1).sub(normalWorld.y.abs());
    const rock = smoothstep(SLOPE_START, SLOPE_END, slope).mul(SLOPE_DARKEN);
    return shaded.mul(float(1).sub(rock));
  })();

  return material;
}

/** Scans the bare ground strips borrow in the new look. */
export type BareScan = 'dirt_road' | 'river_mud' | 'sand' | 'red_soil';

/** Per bare strip (by Terrain number: 4 dirt, 6 sand, 7 bank): its scan and the scan's repeat in render units. */
export const BARE_SCAN: Partial<Record<number, { maps: BareScan; tile: number }>> = {
  4: { maps: 'dirt_road', tile: 3 },
  6: { maps: 'sand', tile: 2.5 },
  7: { maps: 'river_mud', tile: 3 },
};

/** Open ground of a barren zone (not green: the red world, grey or sandy regions) in the new look. */
export const BARREN_GROUND: { maps: BareScan; tile: number } = { maps: 'red_soil', tile: 3.5 };

/**
 * Bare ground strips (dirt, sand, banks) in the new look: the strip's own colour from a coarse mip (so its pixel
 * checkerboard is gone), with a generated scan's detail, ambient occlusion, roughness and a fine bump over it, and
 * the same warm/cool patches and slope shading as the plain terrain.
 */
export function createScanTerrainMaterial(
  map: THREE.Texture,
  strip: number,
  scan: PbrMaps,
  tile: number,
  bump = 0.03,
): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 1, metalness: 0, side: THREE.DoubleSide });
  const p = positionWorld.xz.add(vec2(strip * 17.3, strip * 5.1));
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.045).add(2.1)).mul(0.5).add(0.5));
  const colour = groundSample(scan.basecolor, tile, layers);
  material.colorNode = Fn(() => {
    const base = texture(map, uv()).level(float(8)).rgb.mul(1.25);
    const patch = mx_noise_float(p.mul(TERRAIN_PATCH_SCALE).add(31.7));
    const tint = vec3(1.0, 1.0, 1.0).add(vec3(0.07, 0.03, -0.06).mul(patch));
    const detailed = base
      .mul(colourDetail(scan.basecolor, colour))
      .mul(groundSample(scan.ao, tile, layers).r.mul(0.4).add(0.6))
      .mul(tint)
      .mul(float(1).add(patch.mul(0.14)));
    const slope = float(1).sub(normalWorld.y.abs());
    return detailed.mul(float(1).sub(smoothstep(SLOPE_START, SLOPE_END, slope).mul(SLOPE_DARKEN)));
  })();
  material.normalNode = bumpedNormal(groundSample(scan.height, tile, layers).r.mul(bump));
  material.roughnessNode = groundSample(scan.roughness, tile, layers).r.mul(0.3).add(0.65);
  return material;
}

/** Snow-covered ground (zone 6 in the new look): one repeat of the snow scan, in render units. */
export const SNOW_TILE = 4;
/** Cool tint of snow away from the sun (linear multiplier). */
const SNOW_SHADE = vec3(0.86, 0.92, 1.0);

/**
 * Open ground under snow (the new look): the generated snow scan's own near-white colour (the zone's blue-grey
 * strip colour only tints it slightly), soft drifts from broad noise, a cooler tint on slopes, and the scan's
 * fine relief and roughness so low sun picks out the wind ripples.
 */
export function createSnowGroundMaterial(
  map: THREE.Texture | undefined,
  scan: PbrMaps,
): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 0.8, metalness: 0, side: THREE.DoubleSide });
  const p = positionWorld.xz;
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.045).add(6.3)).mul(0.5).add(0.5));
  material.colorNode = Fn(() => {
    const strip = map ? texture(map, uv()).level(float(8)).rgb : vec3(1);
    const tint = mix(vec3(1), strip.div(strip.x.max(strip.y).max(strip.z).max(0.01)), map ? 0.12 : 0);
    const snow = groundSample(scan.basecolor, SNOW_TILE, layers).rgb.mul(0.9);
    const drift = mx_noise_float(p.mul(0.07).add(3.1)).mul(0.06).add(1);
    const slope = smoothstep(0.08, 0.5, float(1).sub(normalWorld.y.abs()));
    return snow
      .mul(tint)
      .mul(drift)
      .mul(mix(vec3(1), SNOW_SHADE, slope));
  })();
  material.normalNode = bumpedNormal(groundSample(scan.height, SNOW_TILE, layers).r.mul(0.05));
  material.roughnessNode = groundSample(scan.roughness, SNOW_TILE, layers).r.mul(0.25).add(0.62);
  return material;
}

/** Grass colours (linear) the ground drifts towards: sun-dried straw and dark, lush clover. */
const DRY_GRASS = vec3(0.24, 0.2, 0.065);
const LUSH_GRASS = vec3(0.03, 0.1, 0.02);
const FLOWER_WHITE = vec3(0.7, 0.68, 0.6);
const FLOWER_YELLOW = vec3(0.65, 0.5, 0.08);

/**
 * Open grassland. The original ground strip is a tiny pixel texture that tiles into a visible
 * checkerboard, so only its average colour is kept (a coarse mip level). Everything else is
 * procedural and smooth: patches of dry and lush grass, a fine blade-like grain, scattered
 * flowers and a bumpy surface, all in world space so nothing swims or repeats.
 */
/** World units covered by one repeat of the Tatami meadow texture (its blades are a few cm long). */
export const GRASS_TILE = 4;
/** Bump height (render units) of the meadow height map. */
const GRASS_HEIGHT = 0.04;

/** Darker soil between the scree and the grass at the hills' foot (linear). */
const FOOT_SOIL = vec3(0.17, 0.125, 0.08);

/**
 * `foot` (the new look): an apron at the hills' foot, by the cliff-foot distance field: scree right at the wall (the
 * same scree as the hill's own foot), then darker soil, then thinner, yellower grass, with band widths wobbling by
 * noise and a soft contact shadow against the wall.
 */
/**
 * The meadow's dryness and lushness (0..1, before thresholds) at ground position `p` (xz), shared by the ground and
 * the grass blades. Mostly slow noise with a mid-scale term and only a trace of fine noise, so patches drift into each
 * other over several units instead of showing hard, camouflage-like blobs.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- any vec2 node (positionWorld.xz or an attribute)
export function meadowPatches(p: any) {
  const macro = mx_noise_float(p.mul(TERRAIN_MACRO_SCALE)).mul(0.5).add(0.5);
  const mid = mx_noise_float(p.mul(0.07).add(12.3)).mul(0.5).add(0.5);
  const patch = mx_noise_float(p.mul(TERRAIN_PATCH_SCALE).add(31.7)).mul(0.5).add(0.5);
  const small = mx_noise_float(p.mul(0.55).add(4.4)).mul(0.5).add(0.5);
  return {
    dryness: macro.mul(0.7).add(mid.mul(0.22)).add(small.mul(0.08)),
    lushness: float(1).sub(patch).mul(0.8).add(mid.mul(0.12)).add(small.mul(0.08)),
  };
}

export function createGrassGroundMaterial(
  map: THREE.Texture,
  meadow?: PbrMaps,
  foot?: { field: CliffFootNode; scree: PbrMaps },
): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 1, metalness: 0, side: THREE.DoubleSide });
  const p = positionWorld.xz;
  // Blade grain: noise stretched a little along a slowly turning direction, fine and coarse.
  const turn = mx_noise_float(p.mul(0.07)).mul(1.5);
  const along = vec2(p.x.mul(turn.cos()).add(p.y.mul(turn.sin())), p.y.mul(turn.cos()).sub(p.x.mul(turn.sin())));
  // Kept to a few cycles per unit: finer noise only shimmers into speckle at a distance.
  const blades = mx_noise_float(vec2(along.x.mul(4.0), along.y.mul(1.2)))
    .mul(0.6)
    .add(mx_noise_float(p.mul(2.2).add(9.9)).mul(0.4));
  // Optional Tatami meadow (?pbr=1): real blades, clover and soil instead of the noise grain.
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.045).add(2.1)).mul(0.5).add(0.5));
  const meadowColour = meadow ? groundSample(meadow.basecolor, GRASS_TILE, layers) : null;
  const meadowAo = meadow ? groundSample(meadow.ao, GRASS_TILE, layers).r : null;

  material.colorNode = Fn(() => {
    const base = texture(map, uv()).level(float(8)).rgb;
    // Dry, sunny patches and dark lush hollows (soft-edged, see meadowPatches).
    const patches = meadowPatches(p);
    const dry = smoothstep(0.5, 0.9, patches.dryness);
    const lush = smoothstep(0.58, 0.92, patches.lushness);
    // How green the zone's ground is: 1 for meadows, 0 for red, grey or sandy worlds, which keep their own colour
    // instead of drifting towards straw and clover and sprouting daisies.
    const green = smoothstep(0.36, 0.42, base.g.div(base.r.add(base.g).add(base.b).max(0.001)));
    // The VGA ground green is dark in linear light: lift it towards the grass blades' brightness.
    let grass = base.mul(1.45);
    grass = mix(grass, DRY_GRASS, dry.mul(0.7).mul(green));
    grass = mix(grass, LUSH_GRASS, lush.mul(0.45).mul(green));
    grass =
      meadow && meadowColour && meadowAo
        ? grass.mul(mix(vec3(1), colourDetail(meadow.basecolor, meadowColour), 0.85)).mul(meadowAo.mul(0.4).add(0.6))
        : grass.mul(float(0.9).add(blades.mul(0.2)));
    // Flowers: rare specks in clusters, white daisies and yellow buttercups.
    const cluster = smoothstep(0.55, 0.8, mx_noise_float(p.mul(0.25).add(17.0)).mul(0.5).add(0.5));
    const speck = smoothstep(0.8, 0.88, mx_noise_float(p.mul(6.0).add(2.7)).mul(0.5).add(0.5)).mul(cluster);
    const flower = mix(FLOWER_WHITE, FLOWER_YELLOW, step(0.5, mx_noise_float(p.mul(3.1)).mul(0.5).add(0.5)));
    grass = mix(grass, flower, speck.mul(0.8).mul(green));
    if (foot) {
      const raw = cliffFootDist(foot.field);
      const d = raw.add(footWobble().mul(1.6));
      const thin = float(1).sub(smoothstep(2.6, 5.5, d));
      grass = mix(grass, mix(grass, DRY_GRASS, 0.55).mul(vec3(1.05, 1, 0.8)), thin.mul(0.7));
      const soil = float(1).sub(smoothstep(1.3, 2.8, d));
      grass = mix(grass, mix(FOOT_SOIL, grass, 0.3), soil.mul(0.7));
      const screeAmt = float(1).sub(smoothstep(0.4, 1.5, d));
      grass = mix(grass, footScree(foot.scree), screeAmt);
      // Contact shadow: the wall shuts out half the sky right at its foot.
      grass = grass.mul(float(0.7).add(smoothstep(0, 2.5, raw).mul(0.3)));
    }
    // Steep banks read darker, as on other terrain.
    const slope = float(1).sub(normalWorld.y.abs());
    return grass.mul(float(1).sub(smoothstep(SLOPE_START, SLOPE_END, slope).mul(SLOPE_DARKEN)));
  })();
  // Gentle lumps only: bumping the fine grain flickers pixel to pixel (screen-space derivatives).
  // The meadow height map is mipmapped, so unlike fine noise it fades out smoothly with distance.
  const lumps = mx_noise_float(p.mul(0.6)).mul(0.12);
  material.normalNode = bumpedNormal(
    meadow ? lumps.add(groundSample(meadow.height, GRASS_TILE, layers).r.mul(GRASS_HEIGHT)) : lumps,
  );
  if (meadow) material.roughnessNode = groundSample(meadow.roughness, GRASS_TILE, layers).r.mul(0.3).add(0.7);
  return material;
}
