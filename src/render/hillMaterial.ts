import * as THREE from 'three/webgpu';
import {
  Fn,
  abs,
  attribute,
  float,
  mix,
  mx_noise_float,
  normalGeometry,
  normalWorld,
  positionWorld,
  pow,
  smoothstep,
  vec2,
  vec3,
  vertexColor,
} from 'three/tsl';
import { bumpedNormal } from './bump';
import { snowCover } from './seasonUniforms';
import { footScree, footWobble } from './cliffFootNode';
import { type RockMaps, groundSample, triplanar } from './pbrRock';
import { SLOPE_START, TERRAIN_MACRO_SCALE, TERRAIN_PATCH_SCALE } from './terrainMaterial';

/** Snow on the hills of the snowy zone (linear; the bounce light adds to it). */
const HILL_SNOW = vec3(0.62, 0.66, 0.72);

/** Rock colours (linear): dark weathered stone, lighter grey-brown faces, and pale lichen. */
const ROCK_LOW = vec3(0.1, 0.09, 0.075);
const ROCK_HIGH = vec3(0.26, 0.235, 0.205);
const LICHEN = vec3(0.3, 0.3, 0.2);
/** Regional rock tints (multipliers): cool grey granite, warm sandstone, rusty ironstone. */
const GRANITE = vec3(0.85, 0.95, 1.12);
const SANDSTONE = vec3(1.6, 1.25, 0.75);
const IRONSTONE = vec3(1.55, 0.85, 0.6);
/** Hillside plants: dark green scrub and olive moss. */
export const SCRUB = vec3(0.04, 0.075, 0.025);
export const MOSS = vec3(0.11, 0.115, 0.035);
/** Region noise scale: a few hills share a rock type, the next group has another. */
const REGION_SCALE = 0.014;
/** Exponent applied to the palette colour (< 1 brightens dark colours most). */
export const HILL_GAMMA = 0.55;
/** Fraction of the albedo added as unlit bounce light. */
export const HILL_BOUNCE = 0.35;
export const HILL_ROCK_ALTITUDE = [10, 28] as const;
/** Height (render units) of the fine shader relief; the mesh carries the large shapes (hillDetail.ts). */
export const HILL_BUMP = 0.4;
/** Tatami height map relief, as a multiple of HILL_BUMP. */
const ROCK_HEIGHT = 1.5;

/** Small-scale relief: lumps, gullies and rocky grain, in world space so it never swims. */
const relief = Fn(() => {
  const p = positionWorld;
  const lumps = mx_noise_float(p.mul(0.32)).mul(0.6);
  const grain = mx_noise_float(p.mul(1.3).add(11.1)).mul(0.28);
  const fine = mx_noise_float(p.mul(4.1).add(3.7)).mul(0.12);
  const gully = float(1)
    .sub(abs(mx_noise_float(vec3(p.x.mul(0.18), p.y.mul(0.5), p.z.mul(0.18)).add(5.5))))
    .pow(3)
    .mul(-0.5);
  // Bedding ledges: ridges along the strata that come and go, so walls read as layered rock rather than plaster.
  const ledgeAmt = smoothstep(0.1, 0.6, mx_noise_float(p.mul(0.07).add(4.4)));
  const ledges = float(1)
    .sub(abs(mx_noise_float(vec3(p.x.mul(0.08), p.y.mul(0.75), p.z.mul(0.08)).add(21.3))))
    .pow(4)
    .mul(ledgeAmt)
    .mul(0.6);
  return lumps.add(grain).add(fine).add(gully).add(ledges).mul(HILL_BUMP);
});

/**
 * The rock type at this world position: horizontal strata bands (0..1), the second region noise (0..1) and the
 * regional tint (granite, sandstone, ironstone). Shared with the boulders so they match the hill they sit on.
 */
export function rockRegion() {
  const p = positionWorld.xz;
  const bands = mx_noise_float(vec3(positionWorld.x.mul(0.05), positionWorld.y.mul(2.2), positionWorld.z.mul(0.05)))
    .mul(0.5)
    .add(0.5);
  // The rock type drifts across the zone, so neighbouring groups of hills differ in colour.
  const region = mx_noise_float(p.mul(REGION_SCALE).add(vec2(13.7, -4.1)))
    .mul(0.5)
    .add(0.5);
  const region2 = mx_noise_float(p.mul(REGION_SCALE * 1.7).add(vec2(-31.2, 8.8)))
    .mul(0.5)
    .add(0.5);
  const rockTint = mix(
    mix(GRANITE, SANDSTONE, smoothstep(0.45, 0.7, region)),
    IRONSTONE,
    smoothstep(0.62, 0.8, region2),
  );
  return { bands, region2, rockTint };
}

/** ?pbr=1 ground cover maps for the hills: ledge turf, cliff moss and scree. */
export interface HillCoverMaps {
  turf: RockMaps;
  moss: RockMaps;
  scree: RockMaps;
}

/** World units per repeat of the turf, moss and scree maps. */
const TURF_TILE = 5;
const MOSS_TILE = 4;
const SCREE_TILE = 6;
/** Height above the hill's foot (vertex attribute `aboveFoot`) up to which scree lies, in render units. */
export const SCREE_HEIGHT = 1.6;

/**
 * Masks and colours for the ?pbr=1 hill cover. Turf holds on upward faces (normal.y from ~0.75) in big patches whose
 * edges follow the moss texture's clumps; moss rings the turf and creeps over moderate slopes; scree fills the foot
 * of the walls; damp streaks run down steep faces in vertical runs that come and go.
 */
function hillCover(maps: HillCoverMaps) {
  const p = positionWorld;
  // The mesh's own normal (hills are built in world space): the bumped normalWorld would speckle the masks.
  const ny = normalGeometry.y;
  const aboveFoot = attribute<'float'>('aboveFoot', 'float');
  const turf = groundSample(maps.turf.basecolor, TURF_TILE, float(0.5)).rgb;
  const turfHeight = groundSample(maps.turf.height, TURF_TILE, float(0.5)).r;
  const moss = triplanar(maps.moss.basecolor, MOSS_TILE).rgb.mul(0.85);
  const mossHeight = triplanar(maps.moss.height, MOSS_TILE).r;
  const scree = triplanar(maps.scree.basecolor, SCREE_TILE).rgb;
  const screeHeight = triplanar(maps.scree.height, SCREE_TILE).r;
  // Big patches (bare rock shows through between them) and a finer break-up of the edges.
  const big = mx_noise_float(p.xz.mul(0.045).add(vec2(3.1, 7.7)))
    .mul(0.5)
    .add(0.5);
  const fine = mx_noise_float(p.mul(0.6).add(1.7)).mul(0.5).add(0.5);
  const clumps = mossHeight.sub(0.5).mul(0.5);
  const up = smoothstep(0.8, 0.93, ny);
  const turfAmt = smoothstep(0.5, 0.58, up.mul(0.55).add(big.mul(0.5)).add(fine.mul(0.15)).add(clumps).sub(0.22));
  const moderate = smoothstep(0.5, 0.8, ny);
  const mossAmt = smoothstep(0.55, 0.65, moderate.mul(0.5).add(big.mul(0.35)).add(fine.mul(0.25)).add(clumps).sub(0.08))
    .mul(float(1).sub(turfAmt))
    .mul(0.9);
  const screeAmt = float(1)
    .sub(smoothstep(SCREE_HEIGHT * 0.5, SCREE_HEIGHT, aboveFoot.add(fine.sub(0.5).mul(0.8))))
    .mul(smoothstep(0.15, 0.4, ny))
    .mul(float(1).sub(turfAmt));
  // Damp streaks: plumb-vertical runs down steep faces. Noise of the horizontal position only, so wherever its zero
  // lines cross a wall they run straight down. A second slow noise sets each run's width (hairlines to broad
  // seepage), a third breaks runs into lengths, and they fade out towards the wall's foot where the water soaks away.
  const steep = float(1).sub(smoothstep(0.5, 0.72, ny));
  const runs = float(1).sub(mx_noise_float(vec3(p.x.mul(0.22), float(0.5), p.z.mul(0.22))).abs());
  const width = mx_noise_float(vec3(p.x.mul(0.07), float(3.3), p.z.mul(0.07)))
    .mul(0.5)
    .add(0.5);
  const edge = mix(float(0.93), float(0.7), width);
  const along = smoothstep(
    0.3,
    0.6,
    mx_noise_float(vec3(p.x.mul(0.25), p.y.mul(0.05), p.z.mul(0.25)).add(9.1))
      .mul(0.5)
      .add(0.5),
  );
  const drain = smoothstep(0.3, 3, aboveFoot);
  const streak = smoothstep(edge, edge.add(0.06), runs).mul(along).mul(steep).mul(drain).mul(0.9);
  const cover = turfAmt.add(mossAmt).add(screeAmt).clamp(0, 1);
  const height = turfHeight
    .mul(turfAmt)
    .add(mossHeight.mul(mossAmt))
    .add(screeHeight.mul(screeAmt))
    .div(cover.max(0.001))
    .mul(HILL_BUMP * 0.8);
  // The last stretch above the foot fades into the meadow apron's scree (same texture, scale and projection), with a
  // ragged noisy edge, and darkens where the ground and the wall shut out the sky.
  const footAmt = float(1).sub(smoothstep(0.5, 1.5, aboveFoot.add(footWobble().mul(0.45))));
  const footShade = float(0.6).add(smoothstep(0, 1.4, aboveFoot).mul(0.4));
  return {
    turf,
    moss,
    scree,
    turfAmt,
    mossAmt,
    screeAmt,
    streak,
    cover,
    height,
    footAmt,
    footShade,
    footScree: footScree(maps.scree),
  };
}

/**
 * Rocky hills: bare, banded stone everywhere, with grass (the original palette colour, so the
 * landscape keeps its look from a distance) surviving only on gentle, low ground and in hollows.
 */
export function createHillMaterial(rock?: RockMaps, cover?: HillCoverMaps): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({ roughness: 1, metalness: 0, side: THREE.DoubleSide });
  // Optional Tatami rock (?pbr=1): texture colour, relief, roughness and occlusion replace the procedural stone.
  const rockColour = rock ? triplanar(rock.basecolor).rgb : null;
  const rockAo = rock ? triplanar(rock.ao).r : null;
  const coverNodes = cover ? hillCover(cover) : null;
  const albedo = Fn(() => {
    const p = positionWorld.xz;
    const base = vertexColor().rgb;
    const macro = mx_noise_float(p.mul(TERRAIN_MACRO_SCALE)).mul(0.5).add(0.5);
    const patch = mx_noise_float(p.mul(TERRAIN_PATCH_SCALE).add(7.3));
    const tint = vec3(1.0, 1.0, 1.0).add(vec3(0.1, 0.05, -0.08).mul(patch));
    // The VGA palette greens are only ~0.02 linear, which goes black in shade: a gamma lift keeps the hue
    // and the lighter/darker faces but brings them near the ground texture's brightness.
    const lit = pow(base, vec3(HILL_GAMMA))
      .mul(tint)
      .mul(float(1.1).add(patch.mul(0.2)));

    // Grass only where it could hold on: gentle, low ground, in patches. Everything else is rock.
    const slope = float(1).sub(normalWorld.y.abs());
    const gentle = float(1).sub(smoothstep(SLOPE_START * 0.5, SLOPE_START + 0.05, slope));
    const low = float(1).sub(smoothstep(HILL_ROCK_ALTITUDE[0] * 0.3, HILL_ROCK_ALTITUDE[0], positionWorld.y));
    const grassPatch = smoothstep(0.35, 0.65, macro.add(patch.mul(0.25)));
    const rockAmt = float(1).sub(gentle.mul(grassPatch).mul(low.mul(0.6).add(0.4)).mul(0.9));
    const strata = mx_noise_float(vec3(positionWorld.x.mul(0.5), positionWorld.y.mul(1.4), positionWorld.z.mul(0.5)))
      .mul(0.5)
      .add(0.5);
    const crack = mx_noise_float(positionWorld.mul(0.35)).mul(0.5).add(0.5);
    const { bands, region2, rockTint } = rockRegion();
    const stone = rockColour
      ? rockColour
          .mul(mix(vec3(1), rockTint, 0.5))
          .mul(bands.mul(0.3).add(0.85))
          .mul(rockAo!)
      : mix(ROCK_LOW, ROCK_HIGH, mx_noise_float(p.mul(0.4)).mul(0.5).add(0.5).mul(bands.mul(0.6).add(0.4)))
          .mul(strata.mul(0.5).add(0.7))
          .mul(crack.mul(0.55).add(0.7))
          .mul(rockTint);
    // Lichen and a little of the hill's own colour on the upward faces of the rock.
    const lichen = smoothstep(0.55, 0.8, mx_noise_float(positionWorld.mul(0.9).add(2.2)).mul(0.5).add(0.5)).mul(
      normalWorld.y.max(0),
    );
    const rock = mix(
      mix(stone, LICHEN.mul(stone.length().add(0.4)), lichen.mul(0.5)),
      lit,
      normalWorld.y.max(0).mul(0.15),
    );
    // Scrub and moss on moderate slopes, in patches whose mix also changes by region.
    const moderate = smoothstep(0.05, 0.2, slope).mul(float(1).sub(smoothstep(0.45, 0.65, slope)));
    const plants = smoothstep(
      0.5,
      0.74,
      mx_noise_float(p.mul(0.09).add(vec2(5.5, 9.1)))
        .mul(0.5)
        .add(0.5),
    ).mul(moderate);
    const plantColour = mix(SCRUB, MOSS, smoothstep(0.35, 0.65, region2.add(mx_noise_float(p.mul(0.03)).mul(0.25))));
    const ground = mix(lit, plantColour.mul(float(0.85).add(patch.mul(0.3))), plants.mul(0.85));
    const bare = mix(ground, rock, rockAmt.mul(float(1).sub(plants.mul(0.7))));
    if (!coverNodes) return bare;
    // ?pbr=1: turf and moss over the ledges and tops, scree at the foot, damp streaks down the walls.
    const { turf, moss, scree, turfAmt, mossAmt, screeAmt, streak, footAmt, footShade } = coverNodes;
    const turfColour = turf.mul(pow(lit, vec3(0.6)).mul(2.2)).mul(float(0.9).add(patch.mul(0.2)));
    const covered = mix(
      mix(mix(bare, scree.mul(mix(vec3(1), rockTint, 0.4)), screeAmt), moss, mossAmt),
      turfColour,
      turfAmt,
    );
    // Snow (the snowy zone): on the tops and ledges, thinning to a broken edge on moderate slopes.
    const snowEdge = mx_noise_float(positionWorld.mul(0.5).add(4.4)).mul(0.12);
    const snowAmt = smoothstep(0.6, 0.78, normalGeometry.y.add(snowEdge)).mul(snowCover);
    const snowed = mix(covered, HILL_SNOW, snowAmt);
    // Damp runs: darker and a little green-black, like water and algae down the stone.
    const damp = mix(snowed, snowed.mul(vec3(0.36, 0.42, 0.34)), streak.mul(float(1).sub(snowAmt)));
    return mix(damp, coverNodes.footScree, footAmt).mul(footShade);
  })();
  material.colorNode = albedo;
  // With Tatami rock, its height map adds the fine ledges and cracks on top of the large procedural relief.
  const rockRelief = rock
    ? relief()
        .mul(0.6)
        .add(triplanar(rock.height).r.mul(HILL_BUMP * ROCK_HEIGHT))
    : relief();
  material.normalNode = bumpedNormal(coverNodes ? mix(rockRelief, coverNodes.height, coverNodes.cover) : rockRelief);
  if (rock)
    material.roughnessNode = coverNodes
      ? triplanar(rock.roughness).r.mul(float(1).sub(coverNodes.streak.mul(0.45)))
      : triplanar(rock.roughness).r;
  // The scene's ambient light is weak, so slopes facing away from the sun would go black: fake some bounce light.
  // (Not at the foot, which the meadow beside it, unlit by bounce, must match.)
  material.emissiveNode = coverNodes
    ? albedo.mul(float(HILL_BOUNCE).mul(float(1).sub(coverNodes.footAmt.mul(0.85))))
    : albedo.mul(HILL_BOUNCE);
  return material;
}
