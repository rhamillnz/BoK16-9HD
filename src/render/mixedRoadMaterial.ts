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

export function createMixedRoadMaterial(
  map: THREE.Texture,
  style: RoadStyle,
  maps: RoadMaps,
  field?: RoadFieldNode,
): THREE.MeshStandardNodeMaterial {
  const material = new THREE.MeshStandardNodeMaterial({
    roughness: 1,
    metalness: 0,
    side: THREE.DoubleSide,
    transparent: true,
  });
  const p = positionWorld.xz;

  // ---- What kind of road this stretch is ----
  const town = field ? sampleRoadFieldNode(field).town : float(0);
  const placeNoise = mx_noise_float(p.mul(0.02).add(3.1)).mul(0.5).add(0.5);
  const wornNoise = mx_noise_float(p.mul(0.012).add(-7.7)).mul(0.5).add(0.5);
  // Cart roads are paved in and near towns (with a ragged boundary); footpaths only in the heart of a town.
  const ragged = town.add(placeNoise.sub(0.5).mul(0.3));
  const stone = style.ruts ? smoothstep(0.45, 0.75, ragged) : smoothstep(0.55, 0.8, ragged);
  // Unpaved: gravel on cart roads, worn back to dirt in places far from town; footpaths gravelled near towns.
  const gravel = style.ruts
    ? float(1).sub(smoothstep(0.58, 0.75, wornNoise).mul(float(1).sub(town)))
    : smoothstep(0.2, 0.5, ragged);

  // ---- Where on the strip ----
  const raw = attribute('roadAcross', 'float');
  const known = step(-0.5, raw);
  // Unpaved tracks meander a little; paved roads keep their straight kerbs.
  const across = mix(float(0.5), raw, known).add(mx_noise_float(p.mul(0.05)).mul(0.05).mul(float(1).sub(stone)));
  const fromMiddle = abs(across.sub(0.5));
  const rutAt = style.ruts ? abs(fromMiddle.sub(style.rutOffset)) : fromMiddle;
  const rut = float(1)
    .sub(smoothstep(style.rutWidth * 0.35, style.rutWidth, rutAt.add(mx_noise_float(p.mul(1.7)).mul(0.008))))
    .mul(known);
  const crown = style.ruts
    ? float(1).sub(smoothstep(style.rutOffset - style.rutWidth * 2.2, style.rutOffset - style.rutWidth, fromMiddle))
    : float(0);
  const weeds = crown
    .mul(smoothstep(0.1, 0.6, mx_noise_float(p.mul(0.9).add(3.3)).mul(0.5).add(0.5)))
    .mul(known)
    .mul(float(1).sub(stone));

  // Along-the-road coordinates for the cobbles (falls back to world x/z on pieces that are not simple strips).
  const dir = attribute('roadDir', 'vec2');
  const hasDir = step(0.5, dir.length());
  const side = dot(p, vec2(dir.y.negate(), dir.x));
  const along = dot(p, dir);
  const roadUv = mix(p, vec2(side, along), hasDir);

  // ---- Samples ----
  const layers = smoothstep(0.3, 0.7, mx_noise_float(p.mul(0.06).add(8.2)).mul(0.5).add(0.5));
  const dirtCol = groundSample(maps.dirt.basecolor, DIRT_TILE, layers);
  const dirtAo = groundSample(maps.dirt.ao, DIRT_TILE, layers).r;
  const gravelCol = groundSample(maps.gravel.basecolor, GRAVEL_TILE, layers).rgb;
  const gravelAo = groundSample(maps.gravel.ao, GRAVEL_TILE, layers).r;
  const cobbleUv = roadUv.div(COBBLE_TILE);
  const cobbleCol = texture(maps.cobble.basecolor, cobbleUv).rgb;
  const cobbleH = texture(maps.cobble.height, cobbleUv).r;
  const cobbleAo = texture(maps.cobble.ao, cobbleUv).r;
  // Cobble joints (low in the height map) hold soil and, here and there, grass; less in the wheel lines.
  const joint = float(1).sub(smoothstep(0.12, 0.4, cobbleH));
  const grassy = smoothstep(0.35, 0.75, mx_noise_float(p.mul(0.35).add(1.9)).mul(0.5).add(0.5))
    .mul(float(1).sub(rut.mul(0.8)))
    .add(smoothstep(0.3, 0.4, fromMiddle).mul(0.5))
    .min(1);
  // Kerb stones: a band of long blocks along each edge of a paved road.
  const kerb = smoothstep(KERB_IN - 0.005, KERB_IN + 0.005, fromMiddle)
    .mul(float(1).sub(smoothstep(KERB_OUT - 0.005, KERB_OUT + 0.005, fromMiddle)))
    .mul(known);
  const kerbCell = along.div(KERB_STONE);
  const kerbJoint = float(1).sub(
    smoothstep(0.0, 0.04, fract(kerbCell)).mul(float(1).sub(smoothstep(0.96, 1, fract(kerbCell)))),
  );

  material.colorNode = Fn(() => {
    // Dirt: the original road colour with the Tatami dirt's detail, as on the plain roads.
    const orig = texture(map, uv().mul(0.25))
      .rgb.add(texture(map, uv().mul(0.25).add(0.5)).rgb)
      .mul(0.5);
    const blotch = mx_noise_float(p.mul(0.3)).mul(0.5).add(0.5);
    const earth = mix(orig.mul(vec3(1.0, 0.92, 0.8)), vec3(0.3, 0.23, 0.15), 0.45);
    const dust = earth
      .mul(float(0.88).add(blotch.mul(0.3)))
      .mul(mix(vec3(1), colourDetail(maps.dirt.basecolor, dirtCol), 0.9))
      .mul(dirtAo.mul(0.5).add(0.5));
    const dirtSurface = mix(dust, earth.mul(vec3(0.52, 0.48, 0.45)), rut);
    // Gravel: its own colour, a little warmed by the earth; the ruts are pressed down to darker grit.
    const grit = gravelCol.mul(gravelAo.mul(0.45).add(0.55)).mul(float(0.85).add(blotch.mul(0.25)));
    const gravelSurface = mix(grit, mix(grit, earth, 0.5).mul(0.7), rut.mul(0.8));
    const unpaved = mix(dirtSurface, gravelSurface, gravel);
    const weedColour = vec3(0.05, 0.09, 0.025).mul(float(0.8).add(blotch.mul(0.4)));
    const track = mix(unpaved, weedColour, weeds.mul(0.75));

    // Stone: cobbles, polished paler in the wheel lines, soil and grass in the joints, and kerb stones.
    const stones = cobbleCol.mul(cobbleAo.mul(0.5).add(0.5)).mul(float(1).add(rut.mul(0.18)));
    const jointFill = mix(vec3(0.07, 0.055, 0.04), vec3(0.05, 0.1, 0.025), grassy);
    const cobbled = mix(stones, jointFill, joint.mul(0.85));
    const kerbTone = mx_noise_float(vec2(kerbCell.floor().mul(7.3), fromMiddle.mul(3))).mul(0.12);
    const kerbStone = vec3(0.3, 0.28, 0.25)
      .mul(float(0.9).add(kerbTone))
      .mul(float(1).sub(kerbJoint.mul(0.6)));
    const paved = mix(cobbled, kerbStone, kerb);

    const surface = mix(track, paved, stone);
    const slope = float(1).sub(normalWorld.y.abs());
    const dry = surface.mul(float(1).sub(smoothstep(0.12, 0.6, slope).mul(0.35)));
    return dry.mul(float(1).sub(weatherLight.wet.mul(float(0.28).add(rut.mul(0.2)))));
  })();

  // Roughness from the maps; polished wheel lines on the stone are smoother, and wet roads shine a little.
  const roughDirt = groundSample(maps.dirt.roughness, DIRT_TILE, layers).r.mul(0.3).add(0.7);
  const roughGravel = groundSample(maps.gravel.roughness, GRAVEL_TILE, layers).r.mul(0.3).add(0.7);
  const roughStone = texture(maps.cobble.roughness, cobbleUv).r.mul(0.35).add(0.6).sub(rut.mul(0.15)).max(joint);
  const dryRough = mix(mix(roughDirt, roughGravel, gravel), roughStone, stone);
  material.roughnessNode = mix(dryRough, float(0.5), weatherLight.wet.mul(float(0.35).add(rut.mul(0.65))));

  // Relief: lumpy, rutted tracks; cambered cobbles with raised kerbs.
  const lumps = mx_noise_float(p.mul(2.3))
    .mul(0.25)
    .add(mx_noise_float(p.mul(7.0)).mul(0.1));
  const dirtH = groundSample(maps.dirt.height, DIRT_TILE, layers).r.mul(DIRT_HEIGHT);
  const gravelH = groundSample(maps.gravel.height, GRAVEL_TILE, layers).r.mul(GRAVEL_HEIGHT);
  const trackH = lumps
    .sub(rut)
    .add(weeds.mul(0.3))
    .mul(RUT_DEPTH)
    .add(mix(dirtH, gravelH, gravel));
  const camber = across
    .sub(0.5)
    .mul(across.sub(0.5))
    .mul(-4 * CAMBER);
  const pavedH = camber
    .add(cobbleH.mul(COBBLE_HEIGHT))
    .add(kerb.mul(float(0.08).sub(kerbJoint.mul(0.05))))
    .sub(rut.mul(0.015));
  material.normalNode = bumpedNormal(mix(trackH, pavedH, stone));

  // Soft, wavy edges into the grass for tracks; a short, clean fade just outside the kerb for paved roads.
  const edge = fromMiddle.add(mx_noise_float(p.mul(0.45).add(9.1)).mul(0.04).mul(float(1).sub(stone)));
  const fadeStart = mix(float(0.5 - style.edgeFade), float(KERB_OUT), stone);
  const opacity = float(1).sub(smoothstep(fadeStart, float(0.5), edge));
  material.opacityNode = max(opacity, float(1).sub(known));
  material.depthWrite = false;
  return material;
}
