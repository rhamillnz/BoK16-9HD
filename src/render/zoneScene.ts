import * as THREE from 'three/webgpu';
import { chunkBillboards } from './cullMath';
import { createIceMaterial } from './iceMaterial';
import { snowCover } from './seasonUniforms';
import { type PbrMaps, loadRockMaps, pbrRockRequested } from './pbrRock';
import { createSlotMaterial } from './slotMaterial';
import { buildShoreField, shoreTexture } from './shoreField';
import { DEFAULT_SKIRT, buildSkirtGeometry, skirtGroves, skirtHeight } from './worldSkirt';
import { FOG_FAR } from './sky';
import { buildYardGeometry, createYardMaterial, placedFootprints } from './buildingYards';
import { CHIMNEY_TOPS, createChimneySmoke, smokingChimneys } from './chimneySmoke';
import { buildLitterGeometry, createLitterMaterial, hasLitter, litterSpots } from './treeLitter';
import { type FireflySite, createFireflies } from './fireflies';
import { createButterflies } from './butterflies';
import { createBirds } from './birds';
import { CAVE_DUST, createWindDust } from './windDust';
import { deadwoodMeshes, deadwoodPlacements } from './deadwood';
import { BUILDING_MODELS } from './buildingMaterial';
import {
  Fn,
  attribute,
  cameraPosition,
  cross,
  float,
  instancedBufferAttribute,
  normalize,
  positionLocal,
  vec3,
} from 'three/tsl';
import { toRGBA, type IndexedImage } from '../formats/bmx';
import { Terrain } from '../formats/scx';
import { EF_2D_OBJECT, type Face, type Model } from '../formats/tbl';
import { TILE_SIZE, angleToRadians } from '../formats/world';
import {
  BARE_SCAN,
  BARREN_GROUND,
  type BareScan,
  createGrassGroundMaterial,
  createScanTerrainMaterial,
  createSnowGroundMaterial,
  createTerrainMaterial,
} from './terrainMaterial';
import { createWaterMaterial } from './waterMaterial';
import { createHillMaterial } from './hillMaterial';
import { stripAcross, stripDirection } from './zoneStrip';
export { stripAcross, stripDirection } from './zoneStrip';
import { type RoadMaps, createMixedRoadMaterial } from './mixedRoadMaterial';
import { highwayRecipes, pathRecipes, villageRecipes } from './roadMixes';
import { buildCliffFootField, cliffFootTexture, footSpots } from './cliffFoot';
import { buildRoadField, roadFieldTexture, sampleRoadField } from './roadField';
import { type VergeQuad, buildVergeGeometry, createVergeMaterial } from './vergeStrips';
import { buildRiverBandGeometry, createRiverBandMaterial, riverOutline, shoreSpots } from './riverBanks';
import { buildHeightField } from '../world/heightField';
import type { RoadFieldNode } from './roadFieldNode';
import { hillTriangles, isHillModel } from './hillMesh';
import { closeOpenSides } from './hillCliffs';
import { detailHill, type DetailedHill } from './hillDetail';
import { HILL_FOLIAGE, applyInstanceColors, isPlantModel, styleInstances, treeOverrideName } from './treeStyle';
import { applyScatterRockMaterial } from './scatterRockMaterial';
import { DEFAULT_TUFTS, createTuftField } from './ledgeTufts';
import {
  DEFAULT_FLORA,
  FLORA,
  FLOWER_MODELS,
  GREEN_SHARE_MIN,
  barrenFlora,
  greenShare,
  isSnowGround,
  quadSides,
} from './flora';
import { type FloraLods, createFloraField, floraLods, groundTint, stoneLods } from './floraField';
import { ROAD_STONES } from './roadStones';
import {
  DEFAULT_SCATTER,
  PBR_ROCK_SCATTER,
  SCATTER_CHUNK_CELL,
  SCATTER_MODELS,
  SCATTER_PINES,
  SCATTER_ROCKS,
  SCATTER_SCREE,
  type ScatterPlacement,
  chunkPlacements,
  footGrid,
  scatterCullDistance,
  scatterOnTriangles,
} from './scatter';
import { PATH_STYLE, ROAD_STYLE, createRoadMaterial } from './roadMaterial';
import { buildCollisionPolygons, type CollisionPolygon } from '../world/collision';
import type { ZoneData } from '../world/zone';
import { buildOverrideMeshes, placementMatrix, type ZoneOverridePlan } from './overrideResolve';
import { SOLID_PROPS, footprintPolygon } from '../world/propColliders';
import { GRAVE_MOUND_MODEL, TROUGH_MODEL, placeZoneExtraProps } from './extraProps';

/**
 * Builds a three.js scene graph for an outdoor zone from the original data.
 * Static meshes are baked into world space and merged per material, so the whole
 * zone renders in a handful of draw calls. Trees and other billboards are instanced upright billboards (one draw call per sprite texture).
 *
 * Coordinates: BaK (x east, y north, z up) -> render (x/100, z/100, -y/100).
 */

export const WORLD_SCALE = 100;

/**
 * Detailed hill surfaces per placed item. (Hills carry the 2D-object flag, so they are scenery the
 * party never walks on: the height field skips them, like the original's.)
 */
const hillDetailCache = new WeakMap<object, DetailedHill>();
function detailedHill(item: object, loops: THREE.Vector3[][]): DetailedHill {
  let d = hillDetailCache.get(item);
  if (!d) {
    // Close the original pieces' open sides with rock walls (hillCliffs.ts), down from the lowest point.
    const ground = Math.min(...loops.flat().map((p) => p.y));
    hillDetailCache.set(item, (d = closeOpenSides(detailHill(hillTriangles(loops)), ground)));
  }
  return d;
}
/** BaK units covered by one repeat of a terrain texture. */
const TERRAIN_TEXTURE_SPAN = 800;
/** Small lifts (BaK units) so coplanar terrain decals (roads, rivers, fields) draw above the ground. */
const DECAL_LIFT = { ground: 0, field: 3, road: 6 } as const;
/** Original VGA pixels were 1.2x taller than wide. */
const VGA_PIXEL_STRETCH = 1.2;

const MAT_TEXTURE = new Set([0x90, 0x91, 0xd1, 0x11]);
const MAT_TERRAIN = 0xc1;

type FaceMaterial =
  { kind: 'color'; index: number } | { kind: 'terrain'; strip: number } | { kind: 'slot'; image: number };

/** Mirrors the original engine's per-model rules for which faces use terrain/slot textures. */
export function classifyFace(model: Model, face: Face): FaceMaterial {
  const n = model.name;
  const c = face.color;
  const color = { kind: 'color', index: c } as const;
  const terrain = (strip: number) => ({ kind: 'terrain', strip }) as const;
  if (n.startsWith('t0'))
    return c === 1 ? terrain(Terrain.Road) : c === 2 ? terrain(Terrain.Path) : c === 3 ? terrain(Terrain.River) : color;
  if (n.startsWith('r0')) return c === 3 ? terrain(Terrain.River) : c === 5 ? terrain(Terrain.Bank) : color;
  if (n.startsWith('g0')) return c === 0 ? terrain(Terrain.Ground) : c === 5 ? terrain(Terrain.River) : color;
  if (n.startsWith('field')) return c === 2 ? terrain(Terrain.Bank) : terrain(Terrain.Dirt);
  if (n.startsWith('fall') || n.startsWith('spring')) {
    return c === 3
      ? terrain(Terrain.River)
      : c === 5
        ? terrain(Terrain.Bank)
        : c === 6
          ? terrain(Terrain.Waterfall)
          : color;
  }
  if (face.material === MAT_TERRAIN) return terrain(Math.min(7, c));
  if (MAT_TEXTURE.has(face.material)) return { kind: 'slot', image: c };
  return color;
}

function decalLift(model: Model): number {
  const n = model.name;
  if (n === 'ground' || n.startsWith('g0')) return DECAL_LIFT.ground;
  if (n.startsWith('field')) return DECAL_LIFT.field;
  if (n.startsWith('t0') || n.startsWith('r0') || n.startsWith('fall') || n.startsWith('spring'))
    return DECAL_LIFT.road;
  return 0;
}

/** Accumulates non-indexed triangles for one material. */
/** Side of the ground cells the hills are batched in (render units). */
const HILL_CELL = 240;

class Batch {
  positions: number[] = [];
  normals: number[] = [];
  colors: number[] = [];
  uvs: number[] = [];
  /** Road and path strips: 0 on one edge of the strip, 1 on the other (-1 when unknown). */
  across: number[] = [];
  /** Road and path strips: unit direction along the strip (x, z), [0, 0] when unknown. */
  dirs: number[] = [];
  /** Hills (?pbr=1): height of each vertex above its hill's foot. */
  aboveFoot: number[] = [];

  geometry(): THREE.BufferGeometry {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.positions, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(this.normals, 3));
    if (this.colors.length) g.setAttribute('color', new THREE.Float32BufferAttribute(this.colors, 3));
    if (this.uvs.length) g.setAttribute('uv', new THREE.Float32BufferAttribute(this.uvs, 2));
    if (this.across.length) g.setAttribute('roadAcross', new THREE.Float32BufferAttribute(this.across, 1));
    if (this.dirs.length) g.setAttribute('roadDir', new THREE.Float32BufferAttribute(this.dirs, 2));
    if (this.aboveFoot.length) g.setAttribute('aboveFoot', new THREE.Float32BufferAttribute(this.aboveFoot, 1));
    g.computeBoundingSphere();
    return g;
  }
}

function imageTexture(img: IndexedImage, palette: Uint8Array, repeat: boolean): THREE.DataTexture {
  // Original images are stored top row first; texture data starts at the bottom (v = 0).
  const rgba = toRGBA(img, palette);
  const flipped = new Uint8ClampedArray(rgba.length);
  const row = img.width * 4;
  for (let y = 0; y < img.height; y++) flipped.set(rgba.subarray(y * row, (y + 1) * row), (img.height - 1 - y) * row);
  const tex = new THREE.DataTexture(flipped, img.width, img.height, THREE.RGBAFormat);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.generateMipmaps = true;
  tex.flipY = false;
  if (repeat) tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  return tex;
}

/**
 * The original terrain strips are shaded top-to-bottom (a fake distance gradient), so they
 * don't tile. Build a seamless 64x64 texture by sampling pixels from the strip's middle rows,
 * which keeps the original palette and grain.
 */
function tileableTerrain(strip: IndexedImage, seed: number): IndexedImage {
  const size = 64;
  const y0 = Math.floor(strip.height * 0.3);
  const y1 = Math.max(y0 + 1, Math.ceil(strip.height * 0.7));
  const pool: number[] = [];
  for (let y = y0; y < y1; y++) for (let x = 0; x < strip.width; x++) pool.push(strip.pixels[y * strip.width + x]!);
  let s = seed * 9301 + 49297;
  const rand = () => (s = (s * 9301 + 49297) % 233280) / 233280;
  const pixels = new Uint8Array(size * size);
  for (let i = 0; i < pixels.length; i++) pixels[i] = pool[Math.floor(rand() * pool.length)] ?? 0;
  return { width: size, height: size, pixels };
}

let billboardQuad: THREE.PlaneGeometry | undefined;

/**
 * One InstancedMesh for all billboards sharing a texture. `data` holds 5 floats per instance
 * (render-space x, y, z of the bottom centre, then width and height). Each quad turns around
 * the Y axis to face the camera, so trees stay upright. Unlit, alpha-tested and fogged like
 * the THREE.Sprite it replaces.
 */
export function createBillboards(map: THREE.Texture, data: number[], name: string): THREE.InstancedMesh {
  const count = data.length / 5;
  if (!billboardQuad) {
    // Bottom-centre anchored unit quad.
    billboardQuad = new THREE.PlaneGeometry(1, 1);
    billboardQuad.translate(0, 0.5, 0);
  }
  const size = new Float32Array(count * 2);
  const geometry = billboardQuad.clone();
  const material = new THREE.MeshBasicNodeMaterial({ map, alphaTest: 0.5, fog: true, side: THREE.DoubleSide });
  // The instance matrix (translation only) is applied to positionLocal before positionNode runs,
  // so subtracting the quad's own vertex recovers the instance's anchor point.
  const sizeAttr = new THREE.InstancedBufferAttribute(size, 2);
  const quad = attribute<'vec3'>('position', 'vec3');
  material.positionNode = Fn(() => {
    const anchor = positionLocal.sub(quad);
    const wh = instancedBufferAttribute<'vec2'>(sizeAttr, 'vec2');
    const toCamera = vec3(cameraPosition.x.sub(anchor.x), float(0), cameraPosition.z.sub(anchor.z));
    const right = normalize(cross(vec3(0, 1, 0), toCamera));
    return anchor.add(right.mul(quad.x.mul(wh.x))).add(vec3(0, 1, 0).mul(quad.y.mul(wh.y)));
  })();

  const mesh = new THREE.InstancedMesh(geometry, material, count);
  mesh.name = name;
  const m = new THREE.Matrix4();
  for (let i = 0; i < count; i++) {
    m.makeTranslation(data[i * 5]!, data[i * 5 + 1]!, data[i * 5 + 2]!);
    mesh.setMatrixAt(i, m);
    size[i * 2] = data[i * 5 + 3]!;
    size[i * 2 + 1] = data[i * 5 + 4]!;
  }
  mesh.instanceMatrix.needsUpdate = true;
  mesh.computeBoundingSphere();
  // The shader moves vertices, so the bounding sphere must cover the quads, not just the anchors.
  const bs = mesh.boundingSphere!;
  const maxExtent = size.reduce((a, v) => Math.max(a, v), 0);
  bs.radius += maxExtent;
  return mesh;
}

export interface ZoneScene {
  group: THREE.Group;
  collision: CollisionPolygon[];
  stats: {
    items: number;
    meshItems: number;
    sprites: number;
    overridden: number;
    triangles: number;
    drawCalls: number;
  };
}

/** Indices of slot images the zone actually draws (billboards and textured faces). */
export function usedSlotImages(zone: ZoneData): number[] {
  const used = new Set<number>();
  for (const item of zone.items) {
    const model = zone.table.models[item.type];
    if (!model) continue;
    if (model.sprite) used.add(model.sprite.index);
    else
      for (const face of model.faces) {
        const m = classifyFace(model, face);
        if (m.kind === 'slot') used.add(m.image);
      }
  }
  return [...used].filter((i) => zone.slotImages[i]);
}

/**
 * `overrides` (from `prepareZoneOverrides`) swaps in replacement models, drawn instanced from
 * their .glb instead of the original geometry, and upscaled slot textures at the original size.
 */
export function buildZoneScene(zone: ZoneData, overrides?: ZoneOverridePlan): ZoneScene {
  const { palette, table, items, slotImages } = zone;
  const group = new THREE.Group();
  group.name = `zone${zone.zone}`;

  const colorBatch = new Batch();
  // Hills in ground cells, one mesh each, so the camera and the shadow map can skip the ones out of view (the whole
  // set is over a million triangles once detailed).
  const hillCells = new Map<string, Batch>();
  const hillCellFor = (x: number, z: number): Batch => {
    const key = `${Math.floor(x / HILL_CELL)},${Math.floor(z / HILL_CELL)}`;
    let b = hillCells.get(key);
    if (!b) hillCells.set(key, (b = new Batch()));
    return b;
  };
  const terrainBatches = new Map<number, Batch>();
  const slotBatches = new Map<number, Batch>();
  const batchFor = (m: FaceMaterial): Batch => {
    if (m.kind === 'color') return colorBatch;
    const map = m.kind === 'terrain' ? terrainBatches : slotBatches;
    const key = m.kind === 'terrain' ? m.strip : m.image;
    let b = map.get(key);
    if (!b) map.set(key, (b = new Batch()));
    return b;
  };

  const billboards = new Map<number, number[]>();
  /** Cart-road strip quads (render units), for the verges and ditches beside them. */
  const roadQuads: VergeQuad[] = [];
  const overridePlacements = new Map<string, THREE.Matrix4[]>();

  const c = new THREE.Vector3();
  const n = new THREE.Vector3();
  let meshItems = 0;
  let sprites = 0;
  let overridden = 0;

  for (const item of items) {
    const model = table.models[item.type];
    if (!model) continue;

    const ownName = model.name.toLowerCase();
    const overrideName = overrides
      ? treeOverrideName(ownName, item.x, item.y, (n) => overrides.models.has(n))
      : ownName;
    if (overrides?.models.has(overrideName)) {
      let list = overridePlacements.get(overrideName);
      if (!list) overridePlacements.set(overrideName, (list = []));
      list.push(placementMatrix(item));
      overridden++;
      continue;
    }

    if (model.sprite) {
      const img = slotImages[model.sprite.index];
      if (!img) continue;
      const sf = model.sprite.scale === 0 ? 256 : model.sprite.scale;
      const major = ((2 * model.radius * sf) / 256) * model.scale;
      const maxDim = Math.max(img.width, img.height);
      let list = billboards.get(model.sprite.index);
      if (!list) billboards.set(model.sprite.index, (list = []));
      list.push(
        item.x / WORLD_SCALE,
        item.z / WORLD_SCALE,
        -item.y / WORLD_SCALE,
        ((img.width / maxDim) * major) / WORLD_SCALE,
        ((img.height / maxDim) * major * VGA_PIXEL_STRETCH) / WORLD_SCALE,
      );
      sprites++;
      continue;
    }
    if (model.faces.length === 0) continue;
    meshItems++;

    const yaw = angleToRadians(item.zRot);
    const cos = Math.cos(yaw);
    const sin = Math.sin(yaw);
    const lift = decalLift(model);
    const v = model.vertices;
    const world = (i: number, out: THREE.Vector3) => {
      const vx = v[i * 3]!;
      const vy = v[i * 3 + 1]!;
      const vz = v[i * 3 + 2]!;
      const wx = item.x + vx * cos - vy * sin;
      const wy = item.y + vx * sin + vy * cos;
      const wz = item.z + vz + lift;
      return out.set(wx / WORLD_SCALE, wz / WORLD_SCALE, -wy / WORLD_SCALE);
    };

    if (isHillModel(model.name)) {
      // Subdivided, curved and sculpted (hillDetail.ts); palette colour per original face.
      const faces = model.faces.filter((f) => f.indices.length >= 3);
      const loops = faces.map((f) => f.indices.map((i) => world(i, new THREE.Vector3())));
      const faceOfTriangle = faces.flatMap((f, fi) => Array.from({ length: f.indices.length - 2 }, () => fi));
      const colours = faces.map((f) =>
        new THREE.Color().setRGB(
          palette[f.color * 4]! / 255,
          palette[f.color * 4 + 1]! / 255,
          palette[f.color * 4 + 2]! / 255,
          THREE.SRGBColorSpace,
        ),
      );
      const detail = detailedHill(item, loops);
      const hillBatch = hillCellFor(item.x / WORLD_SCALE, -item.y / WORLD_SCALE);
      for (const x of detail.positions) hillBatch.positions.push(x);
      for (const x of detail.normals) hillBatch.normals.push(x);
      for (const t of detail.source) {
        const rgb = colours[faceOfTriangle[t]!]!;
        hillBatch.colors.push(rgb.r, rgb.g, rgb.b, rgb.r, rgb.g, rgb.b, rgb.r, rgb.g, rgb.b);
      }
      continue;
    }

    for (const face of model.faces) {
      if (face.indices.length < 3) continue;
      const mat = classifyFace(model, face);
      const batch = batchFor(mat);
      const loop = face.indices.map((i) => world(i, new THREE.Vector3()));
      n.subVectors(loop[1]!, loop[0]!).cross(c.subVectors(loop[2]!, loop[0]!)).normalize();
      const rgb =
        mat.kind === 'color'
          ? new THREE.Color().setRGB(
              palette[face.color * 4]! / 255,
              palette[face.color * 4 + 1]! / 255,
              palette[face.color * 4 + 2]! / 255,
              THREE.SRGBColorSpace,
            )
          : null;
      // Slot textures stretch over the face's first four corners, as in the original.
      const corner = [
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
      ] as const;
      const across =
        mat.kind === 'terrain' && (mat.strip === Terrain.Road || mat.strip === Terrain.Path)
          ? stripAcross(loop)
          : undefined;
      const dir = across ? stripDirection(loop) : undefined;
      if (across && loop.length === 4)
        roadQuads.push({ loop, ditch: mat.kind === 'terrain' && mat.strip === Terrain.Road });
      for (let k = 1; k + 1 < loop.length; k++) {
        for (const idx of [0, k, k + 1]) {
          const p = loop[idx]!;
          batch.positions.push(p.x, p.y, p.z);
          batch.normals.push(n.x, n.y, n.z);
          if (rgb) batch.colors.push(rgb.r, rgb.g, rgb.b);
          if (mat.kind === 'terrain') {
            const span = TERRAIN_TEXTURE_SPAN / WORLD_SCALE;
            batch.uvs.push(p.x / span, p.z / span);
            if (across) batch.across.push(across[idx]!);
            if (dir) batch.dirs.push(dir[0], dir[1]);
          } else if (mat.kind === 'slot') {
            const uv = corner[Math.min(idx, 3)]!;
            batch.uvs.push(uv[0], uv[1]);
          }
        }
      }
    }
  }

  let triangles = 0;
  let drawCalls = 0;
  const addMesh = (batch: Batch, material: THREE.Material, name: string) => {
    if (!batch.positions.length) return;
    const mesh = new THREE.Mesh(batch.geometry(), material);
    mesh.name = name;
    mesh.receiveShadow = true;
    mesh.castShadow = !name.startsWith('terrain');
    group.add(mesh);
    triangles += batch.positions.length / 9;
    drawCalls++;
  };

  addMesh(
    colorBatch,
    new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.95, side: THREE.DoubleSide }),
    'flat',
  );
  const pbr = pbrRockRequested();
  const cliffMaps = pbr ? loadRockMaps('cliff_rock') : undefined;
  const screeMaps = pbr ? loadRockMaps('scree') : undefined;
  const hillMaterial = createHillMaterial(
    cliffMaps,
    cliffMaps ? { turf: loadRockMaps('ledge_turf'), moss: loadRockMaps('cliff_moss'), scree: screeMaps! } : undefined,
  );
  const boulderMaps = cliffMaps ? { rock: cliffMaps, moss: loadRockMaps('cliff_moss') } : undefined;
  // Distance from the hills' foot (the new look): the meadow's scree and soil apron and the foot rocks and plants.
  const cliffFootField =
    pbr && hillCells.size ? buildCliffFootField([...hillCells.values()].flatMap((b) => b.positions)) : undefined;
  const cliffFoot = cliffFootField ? { field: cliffFootField, texture: cliffFootTexture(cliffFootField) } : undefined;
  // Red, grey or sandy worlds: no meadow flowers, thinner ferns, and soil instead of grass underfoot (new look).
  const groundStrip = zone.terrain[Terrain.Ground];
  const barren = !!groundStrip && greenShare(toRGBA(groundStrip, palette)) < GREEN_SHARE_MIN;
  // Snow-covered zones (zone 6): barren ground whose colour is bluest.
  const snowy = barren && isSnowGround(toRGBA(groundStrip!, palette));
  const snowMaps = pbr && snowy ? loadRockMaps('snow_ground') : undefined;
  snowCover.value = pbr && snowy ? 1 : 0;
  const meadowMaps = pbr ? loadRockMaps('meadow_ground') : undefined;
  const dirtMaps = pbr ? loadRockMaps('dirt_road') : undefined;
  // Dirt, sand and bank strips (the new look): the strip's colour with a scan's detail.
  const bareScans: Record<BareScan, PbrMaps> | undefined = dirtMaps
    ? {
        dirt_road: dirtMaps,
        river_mud: loadRockMaps('river_mud'),
        sand: loadRockMaps('sand'),
        red_soil: loadRockMaps('red_soil'),
      }
    : undefined;
  const roadMaps: RoadMaps | undefined =
    pbr && dirtMaps
      ? { dirt: dirtMaps, gravel: loadRockMaps('gravel_road'), cobble: loadRockMaps('cobble_road') }
      : undefined;
  // Where the cart roads and towns are, for paving near towns and for verges and ditches (?pbr=1).
  const roadField = pbr ? bakeRoadField(zone, terrainBatches.get(Terrain.Road)?.positions ?? []) : undefined;
  group.userData.roadField = roadField?.field;
  group.userData.cliffFoot = cliffFoot?.field;
  if (pbr) {
    // Height above each hill's foot (fine grid, so the foot is the one right under the wall) for the scree band.
    const all = [...hillCells.values()].flatMap((b) => b.positions);
    const foot = footGrid(all, 8);
    for (const b of hillCells.values()) {
      for (let i = 0; i < b.positions.length; i += 3) {
        const [x, y, z] = [b.positions[i]!, b.positions[i + 1]!, b.positions[i + 2]!];
        b.aboveFoot.push(y - foot(x, z, y));
      }
    }
  }
  for (const batch of hillCells.values()) addMesh(batch, hillMaterial, 'hills');
  // Distance from the river bank (the new look's shallows and foam).
  const shoreEdges = pbr ? riverOutline(terrainBatches.get(Terrain.River)?.positions ?? []) : [];
  const shoreField = shoreEdges.length ? buildShoreField(shoreEdges) : undefined;
  const shore = shoreField ? { field: shoreField, texture: shoreTexture(shoreField) } : undefined;
  let groundMaterial: THREE.Material | undefined;
  for (const [strip, batch] of terrainBatches) {
    const src = zone.terrain[strip];
    if (!src) continue;
    const map = imageTexture(tileableTerrain(src, strip + 1), palette, true);
    // Ground textures are a few pixels across: smooth them instead of showing each texel as a square.
    map.magFilter = THREE.LinearFilter;
    const material =
      strip === Terrain.Road
        ? roadMaps
          ? createMixedRoadMaterial(map, ROAD_STYLE, roadMaps, highwayRecipes(), villageRecipes(), roadField)
          : createRoadMaterial(map, ROAD_STYLE)
        : strip === Terrain.Path
          ? roadMaps
            ? createMixedRoadMaterial(map, PATH_STYLE, roadMaps, pathRecipes(), villageRecipes(), roadField)
            : createRoadMaterial(map, PATH_STYLE)
          : strip === Terrain.Ground && snowMaps
            ? createSnowGroundMaterial(map, snowMaps)
            : strip === Terrain.Ground && barren && bareScans
              ? createScanTerrainMaterial(map, strip, bareScans[BARREN_GROUND.maps], BARREN_GROUND.tile)
              : strip === Terrain.Ground
                ? createGrassGroundMaterial(
                    map,
                    meadowMaps,
                    cliffFoot && screeMaps ? { field: cliffFoot, scree: screeMaps } : undefined,
                  )
                : strip === Terrain.River
                  ? snowMaps
                    ? createIceMaterial(loadRockMaps('lake_ice'), shore)
                    : createWaterMaterial(map, shore)
                  : snowMaps && (strip === Terrain.Bank || strip === Terrain.Sand)
                    ? createSnowGroundMaterial(undefined, snowMaps) // no strip tint: its stripes showed through
                    : bareScans && BARE_SCAN[strip]
                      ? createScanTerrainMaterial(map, strip, bareScans[BARE_SCAN[strip]!.maps], BARE_SCAN[strip]!.tile)
                      : createTerrainMaterial(map, strip);
    addMesh(batch, material, `terrain${strip}`);
    if (strip === Terrain.Ground) groundMaterial = material;
  }
  // Ground beyond the zone's tiles (new look), so the land runs on into the haze instead of ending in mid-air.
  if (pbr && groundMaterial) {
    const heights = buildHeightField(collectTerrainTriangles(zone));
    const skirt = buildSkirtGeometry(
      zone.tiles,
      (x, z) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE,
      { ...DEFAULT_SKIRT, tileSize: TILE_SIZE / WORLD_SCALE, uvSpan: TERRAIN_TEXTURE_SPAN / WORLD_SCALE },
    );
    if (skirt) {
      const mesh = new THREE.Mesh(skirt, groundMaterial);
      mesh.name = 'skirt';
      mesh.receiveShadow = true;
      group.add(mesh);
      drawCalls++;
    }
  }
  // Verges and ditches beside the cart roads (?pbr=1), drawn before the roads so a road covers a neighbour's verge.
  if (meadowMaps && roadQuads.length) {
    const heights = buildHeightField(collectTerrainTriangles(zone));
    const heightAt = (x: number, z: number) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE;
    const field = roadField?.field;
    const fadeAt = (x: number, z: number) =>
      field ? 1 - Math.min(1, Math.max(0, (sampleRoadField(field, x, z).town - 0.4) / 0.3)) : 1;
    const geometry = buildVergeGeometry(roadQuads, heightAt, fadeAt);
    if (geometry) {
      const verges = new THREE.Mesh(geometry, createVergeMaterial(meadowMaps));
      verges.name = 'verges';
      verges.receiveShadow = true;
      verges.renderOrder = -1;
      group.add(verges);
      drawCalls++;
    }
  }
  // Shade, leaf litter and bare soil round the trees' feet (new look, green zones).
  if (pbr && dirtMaps && !barren) {
    const spots = [...overridePlacements].flatMap(([name, placements]) =>
      hasLitter(name) ? litterSpots(placements) : [],
    );
    if (spots.length) {
      const heights = buildHeightField(collectTerrainTriangles(zone));
      const litter = buildLitterGeometry(
        spots,
        (x, z) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE,
      );
      if (litter) {
        const mesh = new THREE.Mesh(litter, createLitterMaterial(dirtMaps));
        mesh.name = 'tree-litter';
        mesh.receiveShadow = true;
        mesh.renderOrder = -1;
        group.add(mesh);
        drawCalls++;
      }
    }
  }
  // Fireflies round the trees and along the river banks after dusk (new look, green zones)...
  if (pbr && !barren) {
    const heights = buildHeightField(collectTerrainTriangles(zone));
    const groundAt = (x: number, z: number) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE;
    const sites: FireflySite[] = [];
    for (const [name, placements] of overridePlacements) {
      if (!hasLitter(name)) continue;
      for (const spot of litterSpots(placements))
        for (const a of [0.7, 2.3, 3.8, 5.4]) {
          const x = spot.x + Math.cos(a + spot.x) * spot.r,
            z = spot.z + Math.sin(a + spot.z) * spot.r;
          sites.push({ x, y: groundAt(x, z), z });
        }
    }
    const river = terrainBatches.get(Terrain.River)?.positions ?? [];
    if (river.length)
      for (const p of shoreSpots(riverOutline(river), 5, 0.6, 0.5, 2.5, zone.zone + 11))
        sites.push({ x: p.x, y: groundAt(p.x, p.z), z: p.z });
    const flies = createFireflies(sites);
    if (flies) {
      group.add(flies);
      drawCalls++;
    }
    // ...and butterflies fluttering round the party by day (outdoors only: underground zones have no terrain).
    if (terrainBatches.size) {
      group.add(createButterflies());
      drawCalls++;
    }
  }
  // Dust blowing over barren ground (new look), in the ground's own colour.
  if (pbr && barren && groundStrip) {
    // Over snow it is fine spindrift: white, not the red plain's ruddy grit.
    const dust = snowy
      ? new THREE.Color(0.85, 0.88, 0.93)
      : groundTint(toRGBA(groundStrip, palette)).multiply(new THREE.Color(0.75, 0.48, 0.36));
    group.add(createWindDust(dust));
    drawCalls++;
  }
  // Motes hanging in the still air underground (new look).
  if (pbr && terrainBatches.size === 0) {
    group.add(createWindDust(new THREE.Color(0.4, 0.36, 0.3), CAVE_DUST));
    drawCalls++;
  }
  // Fallen logs and stumps under the trees (new look, green zones).
  if (pbr && !barren && overrides) {
    const trunks = [...overridePlacements].flatMap(([name, placements]) =>
      hasLitter(name) ? litterSpots(placements) : [],
    );
    if (trunks.length) {
      const heights = buildHeightField(collectTerrainTriangles(zone));
      const placed = deadwoodPlacements(
        trunks,
        (x, z) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE,
      );
      // stoneLods brightens by 1.6: with this tint the weathered wood comes out a little paler than its scan.
      const ownColours = new THREE.Color(0.8, 0.8, 0.8);
      for (const [name, placements] of placed) {
        const scene = overrides.models.get(name);
        if (!scene) continue;
        for (const mesh of deadwoodMeshes(stoneLods(scene, ownColours).lod0, placements)) {
          group.add(mesh);
          drawCalls++;
        }
      }
    }
  }
  // Birds wheeling high over every outdoor zone, red worlds included (new look).
  if (pbr && terrainBatches.size) {
    group.add(createBirds());
    drawCalls++;
  }
  // Chimney smoke over the town buildings (new look).
  if (pbr && overrides) {
    const tops: THREE.Vector3[] = [];
    for (const [name, placements] of overridePlacements) {
      const top = CHIMNEY_TOPS[name];
      const model = top && overrides.models.get(name);
      if (!top || !model) continue;
      model.updateMatrixWorld(true);
      let src: THREE.Object3D | undefined;
      model.traverse((o) => {
        if (!src && (o as THREE.Mesh).isMesh) src = o;
      });
      const local = new THREE.Vector3(...top).applyMatrix4(src?.matrixWorld ?? model.matrixWorld);
      for (const p of placements) tops.push(local.clone().applyMatrix4(p));
    }
    const smoke = createChimneySmoke(smokingChimneys(tops));
    if (smoke) {
      group.add(smoke);
      drawCalls++;
    }
  }
  // Trodden yards round the town buildings (new look): bare earth at the walls, patchy a couple of units out.
  const yardPrints =
    pbr && dirtMaps && overrides
      ? [...overridePlacements].flatMap(([name, placements]) =>
          BUILDING_MODELS.has(name)
            ? placedFootprints(new THREE.Box3().setFromObject(overrides.models.get(name)!), placements)
            : [],
        )
      : [];
  if (yardPrints.length) {
    const heights = buildHeightField(collectTerrainTriangles(zone));
    const yardHeight = (x: number, z: number) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE;
    const yards = buildYardGeometry(yardPrints, yardHeight);
    if (yards) {
      const mesh = new THREE.Mesh(yards, createYardMaterial(dirtMaps!));
      mesh.name = 'yards';
      mesh.receiveShadow = true;
      mesh.renderOrder = -1;
      group.add(mesh);
      drawCalls++;
    }
  }
  // River banks (?pbr=1): a wet band of mud along the shore, reed beds at the water's edge and a few stones.
  const riverTriangles = terrainBatches.get(Terrain.River)?.positions ?? [];
  if (meadowMaps && riverTriangles.length) {
    const heights = buildHeightField(collectTerrainTriangles(zone));
    const heightAt = (x: number, z: number) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE;
    const shore = riverOutline(riverTriangles);
    const band = buildRiverBandGeometry(shore, heightAt);
    if (band) {
      // Over a frozen river the bank is snow, not wet mud.
      const bandMaterial = snowMaps
        ? createSnowGroundMaterial(undefined, snowMaps)
        : createRiverBandMaterial(loadRockMaps('river_mud'));
      const mesh = new THREE.Mesh(band, bandMaterial);
      mesh.name = 'river-band';
      mesh.receiveShadow = true;
      mesh.renderOrder = -1;
      group.add(mesh);
      drawCalls++;
    }
    const stones = ROAD_STONES.filter((n) => overrides?.models.has(n));
    if (stones.length) {
      const byName = new Map<string, THREE.Matrix4[]>();
      for (const s of shoreSpots(shore, 1.6, 0.25, 0, 1, zone.zone + 7, 5)) {
        const name = stones[Math.floor(s.r * stones.length)]!;
        const k = 0.9 + s.r * 0.8;
        const m = new THREE.Matrix4().compose(
          new THREE.Vector3(s.x, heightAt(s.x, s.z) - 0.03, s.z),
          new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), s.r * 40),
          new THREE.Vector3(k, k, k),
        );
        let list = byName.get(name);
        if (!list) byName.set(name, (list = []));
        list.push(m);
      }
      for (const [name, matrices] of byName)
        for (const mesh of buildOverrideMeshes(name, overrides!.models.get(name)!, matrices)) {
          mesh.castShadow = false;
          group.add(mesh);
          drawCalls++;
        }
    }
  }
  // Underground (no terrain strips): a damp stone-floor scan on every floor (new look).
  const floorMaps = pbr && terrainBatches.size === 0 ? loadRockMaps('cave_floor') : undefined;
  const wallMaps = floorMaps ? loadRockMaps('cliff_rock') : undefined;
  for (const [image, batch] of slotBatches) {
    const src = slotImages[image];
    const map = overrides?.slotTextures.get(image) ?? (src ? imageTexture(src, palette, false) : null);
    addMesh(
      batch,
      pbr
        ? createSlotMaterial(map, floorMaps, wallMaps)
        : new THREE.MeshStandardMaterial({ map, alphaTest: 0.5, roughness: 0.9, side: THREE.DoubleSide }),
      `slot${image}`,
    );
  }
  for (const [index, data] of billboards) {
    const img = slotImages[index]!;
    const map = overrides?.slotTextures.get(index) ?? imageTexture(img, palette, false);
    // One mesh per ground chunk (sharing the texture): chunks are frustum- and distance-culled separately.
    for (const chunk of chunkBillboards(data)) {
      const mesh = createBillboards(map, chunk, `sprite${index}`);
      const bs = mesh.boundingSphere!;
      mesh.userData.chunk = { x: bs.center.x, z: bs.center.z, r: bs.radius };
      group.add(mesh);
      drawCalls++;
    }
  }

  const extraPlaced =
    overrides && (overrides.models.has(GRAVE_MOUND_MODEL) || overrides.models.has(TROUGH_MODEL))
      ? placeZoneExtraProps(zone, overrides, collectTerrainTriangles(zone))
      : [];
  for (const p of extraPlaced) {
    let list = overridePlacements.get(p.name);
    if (!list) overridePlacements.set(p.name, (list = []));
    list.push(p.matrix);
  }

  for (const [name, placements] of overridePlacements) {
    // Trees and other plants: per-instance size and tint (plus the zone's foliage colour), so forests are not clones.
    const styled = isPlantModel(name) ? styleInstances(zone.zone, placements) : undefined;
    const meshes = buildOverrideMeshes(name, overrides!.models.get(name)!, styled?.matrices ?? placements);
    if (styled) applyInstanceColors(meshes, styled.colors);
    applyScatterRockMaterial(name, meshes, boulderMaps);
    for (const mesh of meshes) {
      group.add(mesh);
      drawCalls++;
    }
  }

  // Groves on the land past the zone's tiles (new look), from the zone's own commonest trees: the edge view sees
  // woods fading into the haze, not a bare field. Chunked so far ones drop out; no shadows (too far to matter).
  if (pbr && groundMaterial && !barren && overrides) {
    const trees = [...overridePlacements]
      .filter(([name]) => isPlantModel(name) && /^tree\d/.test(name) && overrides.models.has(name))
      .sort((a, b) => b[1].length - a[1].length)
      .slice(0, 3)
      .map(([name]) => name);
    if (trees.length) {
      const heights = buildHeightField(collectTerrainTriangles(zone));
      const opts = { ...DEFAULT_SKIRT, tileSize: TILE_SIZE / WORLD_SCALE, uvSpan: TERRAIN_TEXTURE_SPAN / WORLD_SCALE };
      const groundAt = skirtHeight(
        zone.tiles,
        (x, z) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE,
        opts,
      );
      const up = new THREE.Vector3(0, 1, 0);
      const placed = skirtGroves(zone.tiles, zone.zone, opts).map((g) => {
        const k = 0.85 + ((g.r * 7.3) % 1) * 0.5;
        return {
          name: trees[Math.floor(g.r * trees.length)]!,
          matrix: new THREE.Matrix4().compose(
            new THREE.Vector3(g.x, groundAt(g.x, g.z) - 0.1, g.z),
            new THREE.Quaternion().setFromAxisAngle(up, g.r * 50),
            new THREE.Vector3(k, k, k),
          ),
        };
      });
      for (const chunk of chunkPlacements(placed, SCATTER_CHUNK_CELL)) {
        const styled = styleInstances(zone.zone, chunk.matrices);
        const meshes = buildOverrideMeshes(chunk.name, overrides.models.get(chunk.name)!, styled.matrices);
        applyInstanceColors(meshes, styled.colors);
        for (const mesh of meshes) {
          mesh.castShadow = false;
          const bs = mesh.boundingSphere!;
          mesh.userData.chunk = { x: bs.center.x, z: bs.center.z, r: bs.radius, far: FOG_FAR + 100 };
          group.add(mesh);
          drawCalls++;
        }
      }
    }
  }

  // Decor scattered over the hills (clumped plants, pines on flat tops, boulders, scree), from the models the zone's
  // overrides loaded. Split into ground cells that are frustum- and distance-culled, so the zone can hold many.
  const hillPositions = [...hillCells.values()].flatMap((b) => b.positions);
  if (overrides && hillPositions.length) {
    const available = new Set(SCATTER_MODELS.filter((n) => overrides.models.has(n)));
    const placed = scatterOnTriangles(hillPositions, available, {
      ...DEFAULT_SCATTER,
      ...(pbr ? PBR_ROCK_SCATTER : {}),
      seed: zone.zone,
    });
    for (const chunk of chunkPlacements(placed, SCATTER_CHUNK_CELL)) {
      const name = chunk.name;
      const styled = isPlantModel(name) ? styleInstances(zone.zone, chunk.matrices, HILL_FOLIAGE) : undefined;
      const meshes = buildOverrideMeshes(name, overrides.models.get(name)!, styled?.matrices ?? chunk.matrices);
      if (styled) applyInstanceColors(meshes, styled.colors);
      applyScatterRockMaterial(name, meshes, boulderMaps);
      // Ground cover, shrubs and loose stones are too small to read as shadows; they only cost shadow-pass time.
      const noShadow =
        !(SCATTER_ROCKS as readonly string[]).includes(name) && !(SCATTER_PINES as readonly string[]).includes(name);
      for (const mesh of meshes) {
        if (noShadow) mesh.castShadow = false;
        const bs = mesh.boundingSphere!;
        mesh.userData.chunk = { x: bs.center.x, z: bs.center.z, r: bs.radius, far: scatterCullDistance(name) };
        group.add(mesh);
        drawCalls++;
      }
    }
  }

  // Fallen rocks and scree along the cliffs' foot on the meadow side (the new look): drifts, not a hedge, bigger blocks
  // nearest the wall, part-buried; the rock material darkens their contact band.
  if (cliffFoot && overrides) {
    const blocks = SCATTER_ROCKS.filter((n) => overrides.models.has(n));
    // (Not the rock pile: its own dark material reads black down here.)
    const stones = SCATTER_SCREE.filter((n) => n !== 'rockpile' && overrides.models.has(n));
    if (blocks.length || stones.length) {
      const footHeights = buildHeightField(collectTerrainTriangles(zone));
      const placed: ScatterPlacement[] = [];
      const up = new THREE.Vector3(0, 1, 0);
      for (const s of footSpots(cliffFoot.field, zone.zone + 17, 0.45, 2.6, 0.45, 4)) {
        const y = footHeights.getHeight(s.x * WORLD_SCALE, -s.z * WORLD_SCALE) / WORLD_SCALE;
        if (!Number.isFinite(y)) continue;
        const block = blocks.length && (s.d < 1.2 ? s.r < 0.45 : s.r < 0.12);
        const list = block ? blocks : stones;
        if (!list.length) continue;
        const name = list[Math.floor(((s.r * 7.31) % 1) * list.length)]!;
        const k = block ? 0.35 + ((s.r * 13.7) % 1) * 0.6 : 0.9 + ((s.r * 5.3) % 1) * 0.9;
        const q = new THREE.Quaternion().setFromAxisAngle(up, s.r * 97);
        // Part-buried: blocks sink a third of their height, stones a little.
        const sink = block ? k * 0.45 : 0.02;
        placed.push({
          name,
          matrix: new THREE.Matrix4().compose(
            new THREE.Vector3(s.x, y - sink, s.z),
            q,
            new THREE.Vector3(k, k * (0.8 + s.r * 0.4), k),
          ),
        });
      }
      for (const chunk of chunkPlacements(placed, SCATTER_CHUNK_CELL)) {
        const meshes = buildOverrideMeshes(chunk.name, overrides.models.get(chunk.name)!, chunk.matrices);
        applyScatterRockMaterial(chunk.name, meshes, boulderMaps);
        for (const mesh of meshes) {
          mesh.castShadow = false;
          mesh.name = `foot:${chunk.name}`;
          const bs = mesh.boundingSphere!;
          mesh.userData.chunk = { x: bs.center.x, z: bs.center.z, r: bs.radius, far: scatterCullDistance(chunk.name) };
          group.add(mesh);
          drawCalls++;
        }
      }
    }
  }

  // Grass tufts on cliff ledges and tops, and hanging over the rims (?pbr=1), streamed around the view.
  if (pbr && hillPositions.length) {
    group.add(createTuftField(new Float32Array(hillPositions), { ...DEFAULT_TUFTS, seed: zone.zone }));
    drawCalls += 2;
  }

  // TreeGen ground flora (the new look): ferns, heather, wildflowers, reeds and grass clumps on the meadow, the ledges
  // and tops, the verges and the river bank, streamed around the view.
  const floraModels = new Map<string, FloraLods>();
  // Loose stones on barren ground take on the ground's own colour (red worlds get red stones).
  const stoneTint = snowy
    ? new THREE.Color(0.8, 0.8, 0.82)
    : barren && groundStrip
      ? groundTint(toRGBA(groundStrip, palette))
      : new THREE.Color(1, 1, 1);
  for (const f of FLORA) {
    if (barren && FLOWER_MODELS.has(f.model)) continue;
    // No green reed beds along a frozen river.
    if (snowy && f.habitats.shore && !f.habitats.meadow) continue;
    if (f.barrenOnly && !barren) continue;
    const scene = overrides?.models.get(f.model);
    if (scene) floraModels.set(f.model, f.barrenOnly ? stoneLods(scene, stoneTint) : floraLods(scene, !f.shrub));
  }
  if (pbr && floraModels.size) {
    const heights = buildHeightField(collectTerrainTriangles(zone));
    const heightAt = (x: number, z: number) => heights.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE;
    const field = roadField?.field;
    const ground = terrainBatches.get(Terrain.Ground)?.positions ?? [];
    const river = terrainBatches.get(Terrain.River)?.positions ?? [];
    group.add(
      createFloraField(
        {
          meadow: ground.length ? new Float32Array(ground) : undefined,
          hills: hillPositions.length ? new Float32Array(hillPositions) : undefined,
          verges: roadQuads.flatMap((q) => quadSides(q.loop)),
          shore: riverOutline(river),
          foot: cliffFoot
            ? footSpots(cliffFoot.field, zone.zone + 31, 0.9, 2.6, 0.38, 6).map((p) => ({
                x: p.x,
                y: heightAt(p.x, p.z),
                z: p.z,
                habitat: 'foot' as const,
              }))
            : undefined,
          heightAt,
          // Not in town centres or on the roads themselves.
          skip: field
            ? (x, z) => {
                const s = sampleRoadField(field, x, z);
                return s.core > 0.35 || s.dist < 1.2;
              }
            : undefined,
        },
        floraModels,
        { ...(barren ? barrenFlora(DEFAULT_FLORA) : DEFAULT_FLORA), seed: zone.zone },
      ),
    );
    drawCalls += 2;
  }

  // Terrain pieces (entity flags without EF_2D_OBJECT) are floor, not obstacles.
  const clips = table.clips.map((clip, i) =>
    table.models[i] && table.models[i]!.flags & EF_2D_OBJECT ? clip : undefined,
  );
  const scales = table.models.map((m) => m?.scale ?? 1);
  const collision = buildCollisionPolygons(items, clips, {}, scales);
  // HD props that stand up but have no outline in the original (dirt mounds, standing stones): block their footprint.
  const box = new THREE.Box3();
  const footprints = new Map<string, THREE.Box3>();
  for (const item of items) {
    const name = table.models[item.type]?.name.toLowerCase();
    const model = name && SOLID_PROPS.test(name) ? overrides?.models.get(name) : undefined;
    if (!name || !model || clips[item.type]?.elements.length) continue;
    let local = footprints.get(name);
    if (!local) footprints.set(name, (local = new THREE.Box3().setFromObject(model)));
    if (local.isEmpty()) continue;
    box.copy(local).applyMatrix4(placementMatrix(item));
    // Render space (x east, z south) back to BaK units (x east, y north).
    collision.push(
      footprintPolygon(
        box.min.x * WORLD_SCALE,
        -box.max.z * WORLD_SCALE,
        box.max.x * WORLD_SCALE,
        -box.min.z * WORLD_SCALE,
      ),
    );
  }
  for (const p of extraPlaced) {
    const model = SOLID_PROPS.test(p.name) ? overrides?.models.get(p.name) : undefined;
    if (!model) continue;
    let local = footprints.get(p.name);
    if (!local) footprints.set(p.name, (local = new THREE.Box3().setFromObject(model)));
    if (local.isEmpty()) continue;
    box.copy(local).applyMatrix4(p.matrix);
    collision.push(
      footprintPolygon(
        box.min.x * WORLD_SCALE,
        -box.max.z * WORLD_SCALE,
        box.max.x * WORLD_SCALE,
        -box.min.z * WORLD_SCALE,
      ),
    );
  }

  return { group, collision, stats: { items: items.length, meshItems, sprites, overridden, triangles, drawCalls } };
}

/** Town buildings (render-space x, z): the models the film's route also treats as town. */
const TOWN_MODELS: ReadonlySet<string> = new Set(['inn', 'house', 'house1', 'blcksmth', 'temple', 'church']);

function bakeRoadField(zone: ZoneData, roadPositions: readonly number[]): RoadFieldNode | undefined {
  const buildings: { x: number; z: number }[] = [];
  for (const it of zone.items) {
    const name = zone.table.models[it.type]?.name;
    if (name && TOWN_MODELS.has(name)) buildings.push({ x: it.x / WORLD_SCALE, z: -it.y / WORLD_SCALE });
  }
  const field = buildRoadField(roadPositions, buildings);
  return field ? { field, texture: roadFieldTexture(field) } : undefined;
}

/**
 * Terrain triangles (models without EF_2D_OBJECT) in placed world space, BaK coordinates,
 * as a flat array of 9 numbers per triangle (x, y, z per corner) for `buildHeightField`.
 */
export function collectTerrainTriangles(zone: ZoneData): number[] {
  const { table, items } = zone;
  const out: number[] = [];
  for (const item of items) {
    const model = table.models[item.type];
    if (!model || model.sprite || model.flags & EF_2D_OBJECT) continue;
    const yaw = angleToRadians(item.zRot);
    const cos = Math.cos(yaw);
    const sin = Math.sin(yaw);
    const v = model.vertices;
    const world = (i: number) => {
      const vx = v[i * 3]!;
      const vy = v[i * 3 + 1]!;
      const vz = v[i * 3 + 2]!;
      return [item.x + vx * cos - vy * sin, item.y + vx * sin + vy * cos, item.z + vz] as const;
    };
    for (const face of model.faces) {
      if (face.indices.length < 3) continue;
      const loop = face.indices.map(world);
      for (let k = 1; k + 1 < loop.length; k++) out.push(...loop[0]!, ...loop[k]!, ...loop[k + 1]!);
    }
  }
  return out;
}
