import * as THREE from 'three/webgpu';
import {
  color,
  float,
  floor,
  fract,
  luminance,
  mix,
  mx_noise_float,
  normalWorld,
  positionGeometry,
  positionWorld,
  sin,
  smoothstep,
  step,
  texture,
  time,
  uv,
  vec2,
  vec3,
} from 'three/tsl';
import { bumpedNormal } from './bump';
import { colourDetail, loadRockMaps, triplanar } from './pbrRock';
import { skyLight } from './skyUniforms';
import { snowCover } from './seasonUniforms';

/**
 * Town buildings (?pbr=1). The kit's walls are painted in a bright, cartoon style. Plaster, brick and stone walls get
 * a generated scan of their material laid on in world space instead. Roof tiles and timber keep the kit's own texture
 * for its layout (rows of tiles, planks cut to the trim), toned down, with the scan's colour detail, roughness and a
 * fine bump over it. Window glass glows with lamplight after dusk. Metal, signs and furniture are left as they are.
 */

export type BuildingFamily = 'plaster' | 'brick' | 'fieldstone' | 'ashlar' | 'roof' | 'wood';

/** Which family a kit material belongs to, by its name (MI_Plaster.002 -> plaster), or undefined to leave it. */
export function buildingFamily(name: string): BuildingFamily | undefined {
  if (/^MI_Plaster\b/.test(name)) return 'plaster';
  if (/^(MI_Brick|bricks)\b/.test(name)) return 'brick';
  // The kit's 'uneven brick' is painted as rough stonework.
  if (/^(MI_UnevenBrick|MI_RockTrim|stone_dark)\b/.test(name)) return 'fieldstone';
  if (/^ashlar\b/.test(name)) return 'ashlar';
  if (/^MI_RoundTiles/.test(name)) return 'roof';
  // Timber, and the kit's wooden furniture trim sheet and trough (its metal fittings keep their own colour).
  if (/^(MI_WoodTrim|plank_dark|boards|MI_Trim_Furniture|trough)/.test(name)) return 'wood';
  return undefined;
}

interface Look {
  /** The scan in public/materials. */
  maps: string;
  /** Size of one repeat of the scan in render units (about metres). */
  tile: number;
  /**
   * replace: the scan alone; overlay: the kit texture with the scan's detail over it; recolour: the kit texture's
   * shading (its pattern of tiles) in the scan's colours.
   */
  mode: 'replace' | 'overlay' | 'recolour';
  /** Overlay: how strongly the scan's detail shows. Replace: how much of the kit colour tints the scan (0 = none). */
  mix: number;
  /** Brightness multiplier. */
  lift: number;
  bump: number;
}

export const BUILDING_LOOK: Record<BuildingFamily, Look> = {
  plaster: { maps: 'lime_plaster', tile: 2.5, mode: 'replace', mix: 0.25, lift: 1, bump: 0.012 },
  brick: { maps: 'old_brick', tile: 3.2, mode: 'replace', mix: 0.2, lift: 1, bump: 0.02 },
  fieldstone: { maps: 'fieldstone_wall', tile: 4, mode: 'replace', mix: 0.15, lift: 1, bump: 0.035 },
  ashlar: { maps: 'dressed_stone', tile: 2, mode: 'replace', mix: 0.3, lift: 1.05, bump: 0.025 },
  roof: { maps: 'roof_tiles', tile: 2, mode: 'recolour', mix: 0.5, lift: 0.85, bump: 0.02 },
  wood: { maps: 'oak_timber', tile: 1.2, mode: 'overlay', mix: 0.35, lift: 1, bump: 0.01 },
};

/** How much of the kit's own saturation is kept where its texture still shows. */
const KIT_SATURATION = 0.6;

const cache = new WeakMap<THREE.Material, THREE.Material>();

function buildingMaterial(src: THREE.MeshStandardMaterial, family: BuildingFamily): THREE.MeshStandardNodeMaterial {
  const look = BUILDING_LOOK[family];
  const maps = loadRockMaps(look.maps);
  const m = new THREE.MeshStandardNodeMaterial({ name: `building:${family}:${src.name}`, metalness: 0 });
  const scan = triplanar(maps.basecolor, look.tile);
  const kitRaw = src.map ? texture(src.map, uv()).rgb.mul(color(src.color)) : color(src.color);
  const kit = mix(vec3(luminance(kitRaw)), kitRaw, KIT_SATURATION);
  if (look.mode === 'replace') {
    // The kit colour, divided by its own brightness, tints the scan a little so painted walls keep their hue.
    const hue = kit.div(luminance(kit).max(0.05));
    m.colorNode = scan.rgb.mul(mix(vec3(1), hue, look.mix)).mul(look.lift);
  } else if (look.mode === 'recolour') {
    // Kit brightness relative to its own average, times the scan's colour: the kit's tile rows, the scan's clay.
    const kitAvg = src.map ? texture(src.map, vec2(0.5, 0.5)).level(float(16)).rgb : color(src.color);
    const shade = luminance(kitRaw).div(luminance(kitAvg).max(0.02));
    m.colorNode = scan.rgb.mul(mix(float(1), shade, look.mix)).mul(look.lift);
  } else {
    const detail = colourDetail(maps.basecolor, scan);
    m.colorNode = kit.mul(mix(float(1), detail, look.mix)).mul(look.lift);
  }
  m.colorNode = weathered(m.colorNode, family);
  m.roughnessNode = triplanar(maps.roughness, look.tile).r.mul(0.3).add(0.65);
  m.aoNode = triplanar(maps.ao, look.tile).r.mul(0.5).add(0.5);
  m.normalNode = bumpedNormal(triplanar(maps.height, look.tile).r.mul(look.bump));
  return m;
}

/** Rising damp and splash grime: how high it reaches up the walls (model units from the base) and its colour. */
export const DAMP_HEIGHT = 1.1;
const DAMP = vec3(0.5, 0.52, 0.42);
/** Moss on roof tiles that face the sky. */
const MOSS = vec3(0.22, 0.27, 0.09);
export const MOSS_SHARE = 0.3;

/**
 * Weathering over a building surface: damp darkening the foot of every wall with a ragged top edge, and patches of
 * moss on the roof where the tiles face up.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function weathered(base: any, family: BuildingFamily): any {
  const p = positionWorld;
  if (family === 'roof') {
    const patch = mx_noise_float(p.mul(0.35))
      .mul(0.6)
      .add(mx_noise_float(p.mul(2.4)).mul(0.5))
      .add(mx_noise_float(p.mul(9)).mul(0.25));
    const moss = smoothstep(MOSS_SHARE - 0.1, MOSS_SHARE + 0.15, patch).mul(smoothstep(0.3, 0.6, normalWorld.y));
    const mossy = mix(base, MOSS.mul(luminance(base).mul(2.2).add(0.5)), moss.mul(0.55));
    // Snow on the roof slopes in the snowy zone, thinner on the steepest and where the noise breaks it up.
    const snow = smoothstep(0.35, 0.6, normalWorld.y.add(patch.mul(0.15))).mul(snowCover);
    return mix(mossy, ROOF_SNOW, snow.mul(0.92));
  }
  const ragged = positionGeometry.y.add(mx_noise_float(p.mul(1.3)).mul(0.25)).add(mx_noise_float(p.mul(5)).mul(0.06));
  const damp = float(1).sub(smoothstep(0.1, DAMP_HEIGHT, ragged));
  const weathered = base.mul(mix(vec3(1), DAMP, damp.mul(0.85)));
  if (family === 'wood') return weathered;
  // Ivy: on some stretches of wall only (a broad patch field), climbing from the ground to a ragged top 1.5-3.5
  // units up, broken into clumps and runners.
  const leaves = loadRockMaps('hedge_leaves');
  const stretch = float(1).sub(smoothstep(IVY_SHARE - 0.06, IVY_SHARE + 0.12, mx_noise_float(p.mul(0.11).add(4.7))));
  const reach = mx_noise_float(p.xz.mul(0.45).add(1.3)).add(2.5);
  const climb = float(1).sub(smoothstep(reach.sub(0.9), reach, positionGeometry.y));
  const clumps = smoothstep(-0.15, 0.25, mx_noise_float(p.mul(1.6)).add(mx_noise_float(p.mul(4.5)).mul(0.35)));
  const wall = float(1).sub(smoothstep(0.4, 0.7, normalWorld.y.abs()));
  const ivy = stretch.mul(climb).mul(clumps).mul(wall);
  const leaf = triplanar(leaves.basecolor, IVY_TILE).rgb.mul(IVY_TINT);
  return mix(weathered, leaf, ivy.mul(0.92));
}

/** Ivy on the walls: how much of the wall area the patch field leaves ivy-free (noise threshold, about a quarter
 * covered), the size of one repeat of the leaf scan, and a darkening so it reads as ivy rather than hedge. */
export const IVY_SHARE = -0.25;
const IVY_TILE = 1.1;
const IVY_TINT = vec3(0.62, 0.72, 0.55);

/** Snow lying on roofs in the snowy zone (linear). */
const ROOF_SNOW = vec3(0.78, 0.81, 0.86);

/** Lamplight behind the windows (linear, before bloom), the share of windows lit, and the size of one window cell. */
export const WINDOW_GLOW = new THREE.Color(1.0, 0.52, 0.2);
export const WINDOW_GLOW_STRENGTH = 1.6;
export const WINDOWS_LIT = 0.65;
const WINDOW_CELL = 1.6;

export function isWindowGlass(name: string): boolean {
  return /^MI_WindowGlass\b/.test(name);
}

/**
 * Window glass: the kit's glass, glossy, by day; after dusk most windows glow with lamplight, each its own steady
 * brightness and a faint flicker (hashed from a world-space cell, so a window's panes agree and it never changes).
 */
function windowMaterial(src: THREE.MeshStandardMaterial): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({ name: `building:window:${src.name}`, metalness: 0, roughness: 0.15 });
  m.colorNode = src.map ? texture(src.map, uv()).rgb.mul(color(src.color)) : color(src.color);
  const cell = floor(positionWorld.div(WINDOW_CELL));
  const hash = fract(sin(cell.x.mul(127.1).add(cell.y.mul(311.7)).add(cell.z.mul(74.7))).mul(43758.5453));
  const lit = step(float(1 - WINDOWS_LIT), hash);
  const flicker = sin(time.mul(hash.mul(3).add(2)).add(hash.mul(40)))
    .mul(0.06)
    .add(0.94);
  const night = float(1).sub(smoothstep(0.15, 0.6, skyLight.sunVis));
  m.emissiveNode = color(WINDOW_GLOW)
    .mul(WINDOW_GLOW_STRENGTH)
    .mul(night)
    .mul(lit)
    .mul(hash.mul(0.5).add(0.6))
    .mul(flicker);
  return m;
}

/** Swaps a building scene's wall, roof and timber materials for scan-based ones (shared per source material). */
export function useBuildingMaterials(scene: THREE.Object3D): void {
  scene.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const swap = (mat: THREE.Material) => {
      if (!(mat instanceof THREE.MeshStandardMaterial)) return mat;
      if (isWindowGlass(mat.name)) {
        let glass = cache.get(mat);
        if (!glass) cache.set(mat, (glass = windowMaterial(mat)));
        return glass;
      }
      const family = buildingFamily(mat.name);
      if (!family) return mat;
      let out = cache.get(mat);
      if (!out) cache.set(mat, (out = buildingMaterial(mat, family)));
      return out;
    };
    mesh.material = Array.isArray(mesh.material) ? mesh.material.map(swap) : swap(mesh.material);
  });
}

/** The kit models that are town buildings (their files sit in public/models/buildings). */
/** Wooden kit props in and around the towns that take the building scans too: the old fence, trough, box and chest. */
export const KIT_PROP_MODELS: ReadonlySet<string> = new Set(['fence', 'trough', 'box', 'chest_nl']);

export const BUILDING_MODELS: ReadonlySet<string> = new Set([
  'blcksmth',
  'church',
  'house',
  'house1',
  'illhouse',
  'inn',
  'rftshack',
  'temple',
]);
