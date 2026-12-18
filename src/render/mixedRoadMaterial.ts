import * as THREE from 'three/webgpu';
import {
  Fn,
  abs,
  attribute,
  dot,
  float,
  fract,
  max,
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
import { type PbrMaps, colourDetail, groundSample } from './pbrRock';
import type { RoadStyle } from './roadMaterial';
import { type RoadFieldNode, sampleRoadFieldNode } from './roadFieldNode';
import type { RecipeMix } from './roadMixes';
import type { RoadRecipe } from './roadRecipes';
import { weatherLight } from './weatherUniforms';

/**
 * Roads that change with the place they run through (?pbr=1): cobbled stone highway in and near towns, packed
 * gravel on the cart roads out in the country with stretches worn back to dirt, and dirt footpaths. The town
 * weight comes from the baked road field (roadField.ts); the surfaces are Tatami material maps.
 *
 * Gravel and dirt are isotropic, so they are sampled in world x/z. The cobbles are laid in rows across the road,
 * so they are sampled along the road: each strip quad carries its long-edge direction (`roadDir`).
 *
 * Strip coordinates as in roadMaterial.ts: `roadAcross` is 0 on one edge, 1 on the other.
 */
export interface RoadMaps {
  dirt: PbrMaps;
  gravel: PbrMaps;
  cobble: PbrMaps;
}

/** World units per texture repeat. Cobbles are ~0.2 units (≈ 30 cm) across. */
export const COBBLE_TILE = 5;
export const GRAVEL_TILE = 3;
export const DIRT_TILE = 3;
/** Kerb band (fraction of the strip width from the middle) and the length of one kerb stone (world units). */
const KERB_IN = 0.41;
const KERB_OUT = 0.465;
const KERB_STONE = 1.3;
/** Bump heights (render units). */
const RUT_DEPTH = 0.12;
const CAMBER = 0.25;
const COBBLE_HEIGHT = 0.07;
const GRAVEL_HEIGHT = 0.035;
const DIRT_HEIGHT = 0.05;

/** Puddle and mud colours (linear). */
const MUD = vec3(0.1, 0.075, 0.05);
const PUDDLE = vec3(0.075, 0.085, 0.1);

/**
 * `country` is the recipe mix out in the wilds, `village` the one in towns; the strip blends between them with the
 * road field's town weight (cart roads start paving further out than footpaths). Each mix weighs its recipes by
 * place (remoteness, town centre) and noise.
 */
export function createMixedRoadMaterial(
  map: THREE.Texture,
  style: RoadStyle,
  maps: RoadMaps,
  country: RecipeMix,
  village: RecipeMix,
  field?: RoadFieldNode,
): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({
    roughness: 1,
    metalness: 0,
    side: THREE.DoubleSide,
    transparent: true,
  });
  const p = positionWorld.xz;
  const n01 = (scale: number, offset: number) => mx_noise_float(p.mul(scale).add(offset)).mul(0.5).add(0.5);
  /** 1 on a share `amount` of the ground, in patches of noise `n` (0 → nowhere, 1 → everywhere). */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const patches = (amount: any, n: any, soft = 0.08) =>
    smoothstep(float(1).sub(amount).sub(soft), float(1).sub(amount).add(soft), n);

  // ---- The recipe for this spot: country → village with the town weight ----
  const sampled = field ? sampleRoadFieldNode(field) : undefined;
  const town = sampled ? sampled.town : float(0);
  const place = {
    town,
    remote: sampled ? sampled.remote : float(1),
    core: sampled ? sampled.core : float(0),
    noise: n01,
  };
  /* eslint-disable @typescript-eslint/no-explicit-any */
  const blend = (m: RecipeMix) => {
    const parts = m(place);
    const total = parts.reduce((a: any, e) => a.add(e.w), float(0)).max(1e-4);
    return (k: keyof Omit<RoadRecipe, 'name'>) =>
      parts.reduce((a: any, e) => a.add(e.w.mul(e.recipe[k])), float(0)).div(total);
  };
  /* eslint-enable @typescript-eslint/no-explicit-any */
  const countryAt = blend(country),
    villageAt = blend(village);
  const ragged = town.add(n01(0.02, 3.1).sub(0.5).mul(0.3));
  const inTown = style.ruts ? smoothstep(0.45, 0.75, ragged) : smoothstep(0.55, 0.8, ragged);
  const r = (k: keyof Omit<RoadRecipe, 'name'>) => mix(countryAt(k), villageAt(k), inTown);
  const cobbleAmt = r('cobble'),
    gravelAmt = r('gravel'),
    missing = r('missing'),
    mudAmt = r('mud'),
    puddles = r('puddles'),
    grassAmt = r('grass'),
    rutAmt = r('ruts'),
    crownAmt = r('crown'),
    trackOnly = r('trackOnly'),
    width = r('width'),
    raggedness = r('ragged'),
    kerbAmt = r('kerb');

  // ---- Where on the strip ----
  const raw = attribute('roadAcross', 'float');
  const known = step(-0.5, raw);
  // Unpaved tracks meander within the strip (narrow ones more); kerbed roads run straight.
  const meander = mx_noise_float(p.mul(0.05))
    .mul(0.05)
    .add(mx_noise_float(p.mul(0.11).add(4.2)).mul(float(0.5).sub(width.mul(0.5)).mul(0.5)))
    .mul(raggedness.min(1))
    .mul(float(1).sub(kerbAmt));
  const across = mix(float(0.5), raw, known).add(meander);
  const fromMiddle = abs(across.sub(0.5));
  const rutAt = style.ruts ? abs(fromMiddle.sub(style.rutOffset)) : fromMiddle;
  // Wheel ruts on cart roads only: footpaths have no dark centre line (it read as a stripe down every path).
  const rutLine = style.ruts
    ? float(1)
        .sub(smoothstep(style.rutWidth * 0.35, style.rutWidth, rutAt.add(mx_noise_float(p.mul(1.7)).mul(0.008))))
        .mul(known)
    : float(0);
  const rut = rutLine.mul(rutAmt.min(1));
  const crown = style.ruts
    ? float(1).sub(smoothstep(style.rutOffset - style.rutWidth * 2.2, style.rutOffset - style.rutWidth, fromMiddle))
    : float(0);
  const weeds = crown
    .mul(smoothstep(0.1, 0.6, n01(0.9, 3.3)))
    .mul(known)
    .mul(crownAmt);

  // Along-the-road coordinates for the cobbles (falls back to world x/z on pieces that are not simple strips).
  const dir = attribute('roadDir', 'vec2');
  const hasDir = step(0.5, dir.length());
  const along = dot(p, dir);
  const roadUv = mix(p, vec2(dot(p, vec2(dir.y.negate(), dir.x)), along), hasDir);

  // ---- What the ground is made of, in patches ----
  const hole = patches(missing, n01(0.8, 21.7), 0.05);
  const cobbleMask = patches(cobbleAmt, n01(0.09, 1.3)).mul(float(1).sub(hole));
  const gravelMask = patches(gravelAmt, n01(0.15, 7.0));
  const mud = max(patches(mudAmt.mul(0.5), n01(0.2, 3.0)), rut.mul(mudAmt).mul(0.3)).mul(
    float(1).sub(cobbleMask.mul(0.6)),
  );
  const puddle = smoothstep(0.55, 0.7, n01(0.35, 11.0)).mul(rutLine).mul(puddles.mul(1.6).min(1));

  const layers = smoothstep(0.3, 0.7, n01(0.06, 8.2));
  const dirtCol = groundSample(maps.dirt.basecolor, DIRT_TILE, layers);
  const dirtAo = groundSample(maps.dirt.ao, DIRT_TILE, layers).r;
  const gravelCol = groundSample(maps.gravel.basecolor, GRAVEL_TILE, layers).rgb;
  const gravelAo = groundSample(maps.gravel.ao, GRAVEL_TILE, layers).r;
  const cobbleUv = roadUv.div(COBBLE_TILE);
  const cobbleCol = texture(maps.cobble.basecolor, cobbleUv).rgb;
  const cobbleH = texture(maps.cobble.height, cobbleUv).r;
  const cobbleAo = texture(maps.cobble.ao, cobbleUv).r;
  const joint = float(1).sub(smoothstep(0.12, 0.4, cobbleH));
  const grassy = smoothstep(0.35, 0.75, n01(0.35, 1.9))
    .mul(float(1).sub(rut.mul(0.8)))
    .add(smoothstep(0.3, 0.4, fromMiddle).mul(0.5))
    .add(grassAmt)
    .min(1);
  const kerb = smoothstep(KERB_IN - 0.005, KERB_IN + 0.005, fromMiddle)
    .mul(float(1).sub(smoothstep(KERB_OUT - 0.005, KERB_OUT + 0.005, fromMiddle)))
    .mul(known)
    .mul(kerbAmt)
    .mul(float(1).sub(hole.mul(0.7)));
  const kerbCell = along.div(KERB_STONE);
  const kerbJoint = float(1).sub(
    smoothstep(0.0, 0.04, fract(kerbCell)).mul(float(1).sub(smoothstep(0.96, 1, fract(kerbCell)))),
  );

  material.colorNode = Fn(() => {
    const orig = texture(map, uv().mul(0.25))
      .rgb.add(texture(map, uv().mul(0.25).add(0.5)).rgb)
      .mul(0.5);
    const blotch = n01(0.3, 0);
    const earth = mix(orig.mul(vec3(1.0, 0.92, 0.8)), vec3(0.3, 0.23, 0.15), 0.45);
    const dust = earth
      .mul(float(0.88).add(blotch.mul(0.3)))
      .mul(mix(vec3(1), colourDetail(maps.dirt.basecolor, dirtCol), 0.9))
      .mul(dirtAo.mul(0.5).add(0.5));
    const groove = earth.mul(vec3(0.52, 0.48, 0.45));
    // Gravel pressed into the road's own earth: warmer than the clean stone texture.
    const grit = mix(gravelCol, earth.mul(1.4), 0.35)
      .mul(gravelAo.mul(0.45).add(0.55))
      .mul(float(0.85).add(blotch.mul(0.25)));
    const stones = cobbleCol
      .mul(cobbleAo.mul(0.5).add(0.5))
      .mul(float(1).add(rut.mul(0.15)))
      .mul(float(0.8).add(blotch.mul(0.3)));
    const jointFill = mix(vec3(0.07, 0.055, 0.04), vec3(0.05, 0.1, 0.025), grassy);
    const cobbled = mix(stones, jointFill, joint.mul(0.85));
    // Layered: dirt, gravel over it, cobbles over that; ruts cut through the loose surfaces.
    let surface = mix(dust, grit, gravelMask);
    // Ruts read by their relief and only a slight darkening (full-strength grooves looked like painted stripes).
    surface = mix(surface, mix(surface, groove, 0.25), rut.mul(float(1).sub(cobbleMask)));
    surface = mix(surface, cobbled, cobbleMask);
    const kerbTone = mx_noise_float(vec2(kerbCell.floor().mul(7.3), fromMiddle.mul(3))).mul(0.12);
    const kerbStone = vec3(0.27, 0.25, 0.22)
      .mul(float(0.85).add(kerbTone))
      .mul(float(1).sub(kerbJoint.mul(0.6)));
    surface = mix(surface, kerbStone, kerb);
    // Mud smears over everything but the tops of the stones; water stands in the ruts.
    surface = mix(surface, MUD.mul(float(0.8).add(blotch.mul(0.4))), mud.mul(0.6));
    surface = mix(surface, vec3(0.05, 0.09, 0.025).mul(float(0.8).add(blotch.mul(0.4))), weeds.mul(0.75));
    surface = mix(surface, PUDDLE, puddle);
    const slope = float(1).sub(normalWorld.y.abs());
    const dry = surface.mul(float(1).sub(smoothstep(0.12, 0.6, slope).mul(0.35)));
    return dry.mul(float(1).sub(weatherLight.wet.mul(float(0.28).add(rut.mul(0.2)))));
  })();

  // Roughness: dusty earth and gravel, smoother stone, slick mud, glassy puddles.
  const roughDirt = groundSample(maps.dirt.roughness, DIRT_TILE, layers).r.mul(0.3).add(0.7);
  const roughGravel = groundSample(maps.gravel.roughness, GRAVEL_TILE, layers).r.mul(0.3).add(0.7);
  const roughStone = texture(maps.cobble.roughness, cobbleUv).r.mul(0.35).add(0.6).sub(rut.mul(0.15)).max(joint);
  let rough = mix(mix(roughDirt, roughGravel, gravelMask), roughStone, cobbleMask);
  rough = mix(rough, float(0.45), mud);
  rough = mix(rough, float(0.08), puddle);
  material.roughnessNode = mix(rough, float(0.5), weatherLight.wet.mul(float(0.35).add(rut.mul(0.65))));

  // Relief: lumpy, rutted earth; cambered cobbles and kerbs; puddles lie flat.
  const lumps = mx_noise_float(p.mul(2.3))
    .mul(0.25)
    .add(mx_noise_float(p.mul(7.0)).mul(0.1));
  const dirtH = groundSample(maps.dirt.height, DIRT_TILE, layers).r.mul(DIRT_HEIGHT);
  const gravelH = groundSample(maps.gravel.height, GRAVEL_TILE, layers).r.mul(GRAVEL_HEIGHT);
  const trackH = lumps
    .sub(rutLine.mul(rutAmt))
    .add(weeds.mul(0.3))
    .mul(RUT_DEPTH)
    .add(mix(dirtH, gravelH, gravelMask));
  const camber = across
    .sub(0.5)
    .mul(across.sub(0.5))
    .mul(-4 * CAMBER)
    .mul(kerbAmt);
  const pavedH = cobbleH.mul(COBBLE_HEIGHT).sub(rut.mul(0.015));
  const height = mix(trackH, pavedH, cobbleMask)
    .add(camber)
    .add(kerb.mul(float(0.08).sub(kerbJoint.mul(0.05))))
    .mul(float(1).sub(puddle.mul(0.9)));
  material.normalNode = bumpedNormal(height);

  // ---- Coverage: width, ragged edges, grass creeping in, two-track lanes ----
  const edge = fromMiddle.add(
    mx_noise_float(p.mul(0.45).add(9.1)).mul(0.05).mul(raggedness).mul(float(1).sub(kerbAmt)),
  );
  const half = width.mul(0.5);
  const fadeStart = mix(half.sub(float(style.edgeFade).mul(width)), float(KERB_OUT), kerbAmt);
  const fadeEnd = mix(half, float(0.5), kerbAmt);
  let opacity = float(1).sub(smoothstep(fadeStart, fadeEnd, edge));
  // Grass takes back the surface in patches, most at the edges; the wheel lines and kerbs stay clear.
  const creep = patches(grassAmt, n01(0.25, 5.0).add(fromMiddle.mul(0.6)).sub(0.15), 0.12);
  opacity = opacity.mul(float(1).sub(creep.mul(float(1).sub(rutLine.mul(0.8))).mul(float(1).sub(kerb))));
  // Two-track lanes: bare only in the wheel tracks.
  const track = float(1).sub(smoothstep(style.rutWidth * 1.3, style.rutWidth * 2.6, rutAt));
  opacity = opacity.mul(mix(float(1), track, trackOnly));
  material.opacityNode = max(opacity, float(1).sub(known));
  material.depthWrite = false;
  return material;
}
