import * as THREE from 'three/webgpu';
import { EF_2D_OBJECT, type ModelTable } from '../formats/tbl';
import { angleToRadians, type WorldItem } from '../formats/world';
import { placeClip, pointInPolygon, type CollisionPolygon } from '../world/collision';
import { buildHeightField } from '../world/heightField';
import { isUndergroundZone } from '../world/underground';
import type { ZoneData } from '../world/zone';
import { roadMask } from './grassGround';
import { hash2 } from './grassMath';
import type { ZoneOverridePlan } from './overrideResolve';

export const GRAVE_MOUND_MODEL = 'grave_mound';
export const TROUGH_MODEL = 'trough';

export const GRAVESTONE_RE = /^(tstone[1-5]|tmbstone)$/;
export const WELL_RE = /^well$/;
export const TROUGH_BUILDING_RE = /^(inn|blcksmth|barn|stable\d?)$/;

export const GRAVE_MOUND_SHARE = 0.7;
export const MAX_TROUGHS_PER_ZONE = 6;

/** Extra yaw for `trough.glb`: none, the model is built with its long side along local +X. */
export const TROUGH_AXIS_OFFSET = 0;

const DEFAULT_WORLD_SCALE = 100;
const MOUND_CLEARANCE_RADIUS = 1.35;
const TROUGH_HALF_LONG = 1.35;
const TROUGH_HALF_SHORT = 0.48;

export interface ModelXZBounds {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

export const DEFAULT_MODEL_BOUNDS: Readonly<Record<string, ModelXZBounds>> = {
  well: { minX: -1.24, maxX: 1.24, minZ: -0.98, maxZ: 0.98 },
  inn: { minX: -10.0, maxX: 10.0, minZ: -6.04, maxZ: 7.53 },
  blcksmth: { minX: -6.35, maxX: 6.35, minZ: -4.65, maxZ: 7.9 },
  barn: { minX: -6.0, maxX: 6.0, minZ: -4.5, maxZ: 4.5 },
  stable: { minX: -6.0, maxX: 6.0, minZ: -4.5, maxZ: 4.5 },
};

export interface ExtraPropPlacement {
  name: string;
  matrix: THREE.Matrix4;
}

export interface OwnedObstacle {
  poly: CollisionPolygon;
  owner?: WorldItem;
}

export interface ExtraPropContext {
  zone: number;
  items: readonly WorldItem[];
  table: ModelTable;
  available: ReadonlySet<string>;
  heightAt: (x: number, z: number) => number;
  isRoad?: (bx: number, by: number) => boolean;
  obstacles?: readonly OwnedObstacle[];
  modelBounds?: ReadonlyMap<string, ModelXZBounds>;
  worldScale?: number;
}

interface PlacedItemXZ {
  item: WorldItem;
  name: string;
  x: number;
  z: number;
  yaw: number;
}

interface TroughCandidate {
  lx: number;
  lz: number;
  longYaw: number;
}

const ONE_SCALE = new THREE.Vector3(1, 1, 1);
const UP = new THREE.Vector3(0, 1, 0);

const DISK_OFFSETS: readonly (readonly [number, number])[] = [
  [0, 0],
  ...Array.from({ length: 8 }, (_, i) => {
    const a = (i * Math.PI) / 4;
    return [Math.cos(a), Math.sin(a)] as const;
  }),
];

/** Override model names needed by extra procedural decor for a zone. */
export function neededExtraProps(
  items: readonly WorldItem[],
  table: ModelTable,
  has: (name: string) => boolean,
  zone?: number,
): string[] {
  if (zone !== undefined && isUndergroundZone(zone)) return [];
  let wantMound = false;
  let wantTrough = false;
  for (const item of items) {
    const model = table.models[item.type];
    if (!model) continue;
    const name = model.name.toLowerCase();
    if (GRAVESTONE_RE.test(name)) wantMound = true;
    if (WELL_RE.test(name) || TROUGH_BUILDING_RE.test(name)) wantTrough = true;
    if (wantMound && wantTrough) break;
  }
  const out: string[] = [];
  if (wantMound && has(GRAVE_MOUND_MODEL)) out.push(GRAVE_MOUND_MODEL);
  if (wantTrough && has(TROUGH_MODEL)) out.push(TROUGH_MODEL);
  return out;
}

function distSqXZ(ax: number, az: number, bx: number, bz: number): number {
  const dx = ax - bx;
  const dz = az - bz;
  return dx * dx + dz * dz;
}

function minDistAtLeast(x: number, z: number, pts: readonly { x: number; z: number }[], minDist: number): boolean {
  const minSq = minDist * minDist;
  for (const p of pts) {
    if (distSqXZ(x, z, p.x, p.z) < minSq) return false;
  }
  return true;
}

function buildingSortOrder(name: string): number {
  return name === 'blcksmth' ? 1 : 0;
}

function rotateLocalXZ(x: number, z: number, yaw: number, lx: number, lz: number): [number, number] {
  const cos = Math.cos(yaw);
  const sin = Math.sin(yaw);
  return [x + lx * cos + lz * sin, z - lx * sin + lz * cos];
}

function boundsForModel(name: string, modelBounds?: ReadonlyMap<string, ModelXZBounds>): ModelXZBounds {
  const custom = modelBounds?.get(name);
  if (custom) return custom;
  const key = name.replace(/\d+$/, '');
  return DEFAULT_MODEL_BOUNDS[name] ?? DEFAULT_MODEL_BOUNDS[key] ?? DEFAULT_MODEL_BOUNDS.blcksmth!;
}

/** Deterministic placement of grave mounds by gravestones and water troughs beside wells/buildings. */
export function placeExtraProps(ctx: ExtraPropContext): ExtraPropPlacement[] {
  if (isUndergroundZone(ctx.zone)) return [];

  const scale = ctx.worldScale ?? DEFAULT_WORLD_SCALE;
  const out: ExtraPropPlacement[] = [];

  const gravestones: PlacedItemXZ[] = [];
  const wells: PlacedItemXZ[] = [];
  const buildings: PlacedItemXZ[] = [];

  for (const item of ctx.items) {
    const model = ctx.table.models[item.type];
    if (!model) continue;
    const name = model.name.toLowerCase();
    const entry: PlacedItemXZ = {
      item,
      name,
      x: item.x / scale,
      z: -item.y / scale,
      yaw: angleToRadians(item.zRot),
    };
    if (GRAVESTONE_RE.test(name)) gravestones.push(entry);
    else if (WELL_RE.test(name)) wells.push(entry);
    else if (TROUGH_BUILDING_RE.test(name)) buildings.push(entry);
  }

  const pointBlocked = (px: number, pz: number, ignoreOwner?: WorldItem): boolean => {
    const bx = px * scale;
    const by = -pz * scale;
    if (ctx.isRoad?.(bx, by)) return true;
    for (const obs of ctx.obstacles ?? []) {
      if (ignoreOwner && obs.owner === ignoreOwner) continue;
      const p = obs.poly;
      if (bx < p.minX || bx > p.maxX || by < p.minY || by > p.maxY) continue;
      if (pointInPolygon(p, bx, by)) return true;
    }
    return false;
  };

  const hitsRoadOrObstacle = (cx: number, cz: number, radius: number, ignoreOwner?: WorldItem): boolean => {
    for (const [ux, uz] of DISK_OFFSETS) {
      if (pointBlocked(cx + ux * radius, cz + uz * radius, ignoreOwner)) return true;
    }
    return false;
  };

  const troughHitsRoadOrObstacle = (
    cx: number,
    cz: number,
    yawAlongLongAxis: number,
    ignoreOwner?: WorldItem,
  ): boolean => {
    const cos = Math.cos(yawAlongLongAxis);
    const sin = Math.sin(yawAlongLongAxis);
    if (pointBlocked(cx, cz, ignoreOwner)) return true;
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const lx = sx * TROUGH_HALF_LONG;
        const lz = sz * TROUGH_HALF_SHORT;
        const px = cx + lx * cos + lz * sin;
        const pz = cz - lx * sin + lz * cos;
        if (pointBlocked(px, pz, ignoreOwner)) return true;
      }
    }
    return false;
  };

  const placedMounds: { x: number; z: number }[] = [];
  if (ctx.available.has(GRAVE_MOUND_MODEL)) {
    for (const stone of gravestones) {
      const ix = Math.round(stone.item.x);
      const iy = Math.round(stone.item.y);
      if (hash2(ix, iy, 4109) >= GRAVE_MOUND_SHARE) continue;

      const fx = Math.sin(stone.yaw);
      const fz = Math.cos(stone.yaw);
      const offset = stone.name === 'tmbstone' ? 1.85 : 1.65;
      const cx = stone.x + fx * offset;
      const cz = stone.z + fz * offset;

      if (hitsRoadOrObstacle(cx, cz, MOUND_CLEARANCE_RADIUS)) continue;
      if (!minDistAtLeast(cx, cz, gravestones, 1.45)) continue;
      if (!minDistAtLeast(cx, cz, placedMounds, 2.55)) continue;

      const y = ctx.heightAt(cx, cz) - 0.04;
      const jitter = (hash2(ix, iy, 4111) - 0.5) * 0.16;
      const quat = new THREE.Quaternion().setFromAxisAngle(UP, stone.yaw + jitter);
      const matrix = new THREE.Matrix4().compose(new THREE.Vector3(cx, y, cz), quat, ONE_SCALE);
      out.push({ name: GRAVE_MOUND_MODEL, matrix });
      placedMounds.push({ x: cx, z: cz });
    }
  }

  if (!ctx.available.has(TROUGH_MODEL)) return out;

  const placedTroughs: { x: number; z: number }[] = [];
  const tryAnchorTrough = (
    anchor: PlacedItemXZ,
    candidates: readonly TroughCandidate[],
    ignoreOwnClip: boolean,
    salt: number,
    minClear: { well: number; stone: number; mound: number; trough: number },
  ) => {
    const start = Math.floor(hash2(Math.round(anchor.item.x), Math.round(anchor.item.y), salt) * candidates.length);
    for (let k = 0; k < candidates.length; k++) {
      const cand = candidates[(start + k) % candidates.length]!;
      const [wx, wz] = rotateLocalXZ(anchor.x, anchor.z, anchor.yaw, cand.lx, cand.lz);
      if (troughHitsRoadOrObstacle(wx, wz, cand.longYaw, ignoreOwnClip ? anchor.item : undefined)) continue;

      const otherWells = ignoreOwnClip ? wells : wells.filter((w) => w !== anchor);
      if (!minDistAtLeast(wx, wz, otherWells, minClear.well)) continue;
      if (!minDistAtLeast(wx, wz, gravestones, minClear.stone)) continue;
      if (!minDistAtLeast(wx, wz, placedMounds, minClear.mound)) continue;
      if (!minDistAtLeast(wx, wz, placedTroughs, minClear.trough)) continue;

      const y = ctx.heightAt(wx, wz) - 0.02;
      const quat = new THREE.Quaternion().setFromAxisAngle(UP, cand.longYaw + TROUGH_AXIS_OFFSET);
      const matrix = new THREE.Matrix4().compose(new THREE.Vector3(wx, y, wz), quat, ONE_SCALE);
      out.push({ name: TROUGH_MODEL, matrix });
      placedTroughs.push({ x: wx, z: wz });
      return;
    }
  };

  for (const well of wells) {
    if (placedTroughs.length >= MAX_TROUGHS_PER_ZONE) break;
    const b = boundsForModel('well', ctx.modelBounds);
    const candidates: TroughCandidate[] = [
      { lx: b.maxX + 0.78, lz: 0, longYaw: well.yaw + Math.PI / 2 },
      { lx: b.minX - 0.78, lz: 0, longYaw: well.yaw + Math.PI / 2 },
      { lx: 0, lz: b.maxZ + 0.78, longYaw: well.yaw },
      { lx: 0, lz: b.minZ - 0.78, longYaw: well.yaw },
    ];
    tryAnchorTrough(well, candidates, false, 5101, { well: 2.2, stone: 1.8, mound: 2.4, trough: 3.0 });
  }

  const sortedBuildings = [...buildings].sort((a, b) => buildingSortOrder(a.name) - buildingSortOrder(b.name));
  for (const bldg of sortedBuildings) {
    if (placedTroughs.length >= MAX_TROUGHS_PER_ZONE) break;
    if (!minDistAtLeast(bldg.x, bldg.z, placedTroughs, 18)) continue;
    const b = boundsForModel(bldg.name, ctx.modelBounds);
    const candidates: TroughCandidate[] = [
      { lx: b.maxX + 0.62, lz: 0, longYaw: bldg.yaw + Math.PI / 2 },
      { lx: b.minX - 0.62, lz: 0, longYaw: bldg.yaw + Math.PI / 2 },
      { lx: Math.min(b.maxX - 2.0, 2.8), lz: b.minZ - 0.62, longYaw: bldg.yaw },
      { lx: Math.max(b.minX + 2.0, -2.8), lz: b.maxZ + 0.62, longYaw: bldg.yaw },
    ];
    tryAnchorTrough(bldg, candidates, true, 5209, { well: 2.4, stone: 2.0, mound: 2.5, trough: 3.2 });
  }

  return out;
}

function extractGroundXZBounds(scene: THREE.Group): ModelXZBounds | undefined {
  scene.updateMatrixWorld(true);
  let minX = Infinity;
  let maxX = -Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;
  const v = new THREE.Vector3();

  scene.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (!mesh.isMesh) return;
    const pos = mesh.geometry.getAttribute('position');
    if (!pos) return;
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(mesh.matrixWorld);
      if (v.y < 0 || v.y > 2.5) continue;
      if (v.x < minX) minX = v.x;
      if (v.x > maxX) maxX = v.x;
      if (v.z < minZ) minZ = v.z;
      if (v.z > maxZ) maxZ = v.z;
    }
  });

  if (!Number.isFinite(minX)) {
    const box = new THREE.Box3().setFromObject(scene);
    if (box.isEmpty()) return undefined;
    return { minX: box.min.x, maxX: box.max.x, minZ: box.min.z, maxZ: box.max.z };
  }
  return { minX, maxX, minZ, maxZ };
}

/** Convenience wrapper wired from `buildZoneScene`: gathers terrain height, road mask, clips, and bounds. */
export function placeZoneExtraProps(
  zone: ZoneData,
  overrides: ZoneOverridePlan,
  terrainTriangles: ArrayLike<number>,
): ExtraPropPlacement[] {
  if (isUndergroundZone(zone.zone)) return [];
  const available = new Set(overrides.models.keys());
  if (!available.has(GRAVE_MOUND_MODEL) && !available.has(TROUGH_MODEL)) return [];

  const heightField = buildHeightField(terrainTriangles);
  const heightAt = (x: number, z: number) =>
    heightField.getHeight(x * DEFAULT_WORLD_SCALE, -z * DEFAULT_WORLD_SCALE) / DEFAULT_WORLD_SCALE;
  const rMask = roadMask(zone);
  const isRoad = (bx: number, by: number) => rMask.get(bx, by);

  const clips = zone.table.clips.map((clip, i) =>
    zone.table.models[i] && zone.table.models[i]!.flags & EF_2D_OBJECT ? clip : undefined,
  );
  const obstacles: OwnedObstacle[] = [];
  for (const item of zone.items) {
    if (item.type === 0) continue;
    const clip = clips[item.type];
    if (!clip || clip.walkable) continue;
    const scale = zone.table.models[item.type]?.scale ?? 1;
    for (const poly of placeClip(clip, item, scale)) {
      obstacles.push({ poly, owner: item });
    }
  }

  const modelBounds = new Map<string, ModelXZBounds>();
  for (const [name, scene] of overrides.models) {
    if (WELL_RE.test(name) || TROUGH_BUILDING_RE.test(name) || GRAVESTONE_RE.test(name)) {
      const b = extractGroundXZBounds(scene);
      if (b) modelBounds.set(name, b);
    }
  }

  return placeExtraProps({
    zone: zone.zone,
    items: zone.items,
    table: zone.table,
    available,
    heightAt,
    isRoad,
    obstacles,
    modelBounds,
    worldScale: DEFAULT_WORLD_SCALE,
  });
}
