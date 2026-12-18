import * as THREE from 'three/webgpu';
import type { ResourceArchive } from '../formats/archive';
import { createDriftMotes, driftMotesRequested } from '../render/driftMotes';
import { createGrass, type Grass } from '../render/grass';
import { createGroundSampler, groundIsGrassy, roadEdgePoints, roadMask } from '../render/grassGround';
import { buildOverrideMeshes } from '../render/overrideResolve';
import { DEFAULT_ROAD_STONES, ROAD_STONE_CHUNK, ROAD_STONE_FAR, roadStonePlacements } from '../render/roadStones';
import { pbrRockRequested } from '../render/pbrRock';
import { sampleRoadField, type RoadField } from '../render/roadField';
import { roadPropMeshes } from '../render/roadPropMeshes';
import {
  DEFAULT_ROAD_PROPS,
  PROP_FOOTPRINT,
  orientedFootprint,
  roadEdges,
  roadPropPlacements,
} from '../render/roadProps';
import { prepareZoneOverrides, type ZoneOverridePlan } from '../render/zoneOverrides';
import { WORLD_SCALE, buildZoneScene, collectTerrainTriangles, type ZoneScene } from '../render/zoneScene';
import { buildHeightField, type HeightField } from '../world/heightField';
import { isUndergroundZone } from '../world/underground';
import { loadZone, type ZoneData } from '../world/zone';
import { SurfaceIndex } from '../world/surfaceIndex';

/** One loaded outdoor zone: its data, the scene group, the ground height lookup and its grass. */
export interface LoadedZone {
  zone: number;
  data: ZoneData;
  scene: ZoneScene;
  heightField: HeightField;
  grass: Grass;
  info: string;
}

function noGrass(): Grass {
  return { mesh: new THREE.Mesh(), quality: 'off', instances: 0, setQuality: () => {}, dispose: () => {} };
}

/** Stones lying along road and path edges, instanced from the zone's loaded stone models. */
/** Fences, hedges, milestones and wayside shrines beside the roads (?pbr=1), each with a collision outline. */
function addRoadProps(scene: ZoneScene, data: ZoneData, heightField: HeightField): void {
  const field = scene.group.userData.roadField as RoadField | undefined;
  if (!field) return;
  const height = (x: number, z: number) => heightField.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE;
  const mask = roadMask(data);
  const props = roadPropPlacements(
    roadEdges(mask, WORLD_SCALE),
    (x, z) => sampleRoadField(field, x, z),
    (x, z) => mask.get(Math.round(x) * WORLD_SCALE, -Math.round(z) * WORLD_SCALE),
    height,
    { ...DEFAULT_ROAD_PROPS, seed: data.zone },
  );
  for (const mesh of roadPropMeshes(props, height)) {
    scene.group.add(mesh);
    scene.stats.drawCalls++;
  }
  for (const p of props) {
    const [hx, hz] = PROP_FOOTPRINT[p.kind];
    scene.collision.push(orientedFootprint(p, hx, hz, WORLD_SCALE));
  }
}

function addRoadStones(scene: ZoneScene, data: ZoneData, overrides: ZoneOverridePlan, heightField: HeightField): void {
  const available = new Set(overrides.models.keys());
  const height = (x: number, z: number) => heightField.getHeight(x * WORLD_SCALE, -z * WORLD_SCALE) / WORLD_SCALE;
  // One group per model and ground chunk, so each chunk is frustum- and distance-culled on its own.
  const groups = new Map<string, { name: string; cx: number; cz: number; matrices: THREE.Matrix4[] }>();
  for (const p of roadStonePlacements(roadEdgePoints(data), height, available, {
    ...DEFAULT_ROAD_STONES,
    seed: data.zone,
  })) {
    const cx = Math.floor(p.matrix.elements[12]! / ROAD_STONE_CHUNK);
    const cz = Math.floor(p.matrix.elements[14]! / ROAD_STONE_CHUNK);
    const key = `${p.name}|${cx}|${cz}`;
    let g = groups.get(key);
    if (!g) groups.set(key, (g = { name: p.name, cx, cz, matrices: [] }));
    g.matrices.push(p.matrix);
  }
  for (const g of groups.values()) {
    for (const mesh of buildOverrideMeshes(g.name, overrides.models.get(g.name)!, g.matrices)) {
      mesh.castShadow = false;
      mesh.userData.chunk = {
        x: (g.cx + 0.5) * ROAD_STONE_CHUNK,
        z: (g.cz + 0.5) * ROAD_STONE_CHUNK,
        r: ROAD_STONE_CHUNK * 0.75,
        far: ROAD_STONE_FAR,
      };
      scene.group.add(mesh);
      scene.stats.drawCalls++;
    }
  }
}

export async function loadZoneScene(archive: ResourceArchive, zone: number, parent: THREE.Scene): Promise<LoadedZone> {
  const data = loadZone(archive, zone);
  const overrides = await prepareZoneOverrides(data);
  const scene = buildZoneScene(data, overrides);
  const heightField = buildHeightField(collectTerrainTriangles(data));
  if (!isUndergroundZone(zone)) addRoadStones(scene, data, overrides, heightField);
  if (!isUndergroundZone(zone) && pbrRockRequested()) addRoadProps(scene, data, heightField);
  // No grass underground: an inert stand-in keeps the quality switch and disposal calls harmless.
  // No grass underground or on snow.
  const outdoors = !isUndergroundZone(zone) && groundIsGrassy(data);
  const sampler = outdoors ? createGroundSampler(data, heightField) : undefined;
  const pbr = pbrRockRequested();
  const grass = sampler ? createGrass(parent, sampler, { gusts: pbr }) : noGrass();
  // Pollen and falling leaves in the gusts (?pbr=1).
  // Falling leaves read as confetti in three checks: off unless ?motes=1.
  if (sampler && pbr && driftMotesRequested()) scene.group.add(createDriftMotes(sampler));
  const info = `zone ${zone}: ${scene.stats.meshItems} meshes, ${scene.stats.sprites} sprites, ${Math.round(scene.stats.triangles / 1000)}k tris, ${scene.collision.length} colliders`;
  return { zone, data, scene, heightField, grass, info };
}

/** Every triangle of the zone's hill meshes, in world render units (for `SurfaceIndex`). */
export function hillTriangles(group: THREE.Object3D): Float32Array {
  const out: number[] = [];
  const v = new THREE.Vector3();
  group.updateMatrixWorld(true);
  group.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh || mesh.name !== 'hills') return;
    const pos = mesh.geometry.getAttribute('position');
    const index = mesh.geometry.getIndex();
    const count = index ? index.count : pos.count;
    for (let i = 0; i < count; i++) {
      v.fromBufferAttribute(pos, index ? index.getX(i) : i).applyMatrix4(mesh.matrixWorld);
      out.push(v.x, v.y, v.z);
    }
  });
  return new Float32Array(out);
}

/** Free the GPU resources of a zone group that is no longer shown. */
export function disposeGroup(group: THREE.Object3D): void {
  group.traverse((o) => {
    const mesh = o as THREE.Mesh;
    mesh.geometry?.dispose();
    const materials = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : [];
    for (const m of materials) {
      (m as THREE.MeshBasicMaterial).map?.dispose();
      m.dispose();
    }
  });
}

/**
 * Owns the zone currently in the scene and swaps it for another on a zone transition.
 * Callers read `current` each frame, so ground height and collision follow the swap.
 */
export class ZoneHost {
  private constructor(
    private readonly scene: THREE.Scene,
    private readonly archive: ResourceArchive,
    public current: LoadedZone,
  ) {}

  static async create(scene: THREE.Scene, archive: ResourceArchive, zone: number): Promise<ZoneHost> {
    const current = await loadZoneScene(archive, zone, scene);
    scene.add(current.scene.group);
    return new ZoneHost(scene, archive, current);
  }

  /** Ground height at a BaK position in the current zone. */
  getHeight = (x: number, y: number): number => this.current.heightField.getHeight(x, y);

  private surface: { zone: LoadedZone; index: SurfaceIndex } | undefined;

  /**
   * Height of what is actually drawn at a BaK position: the ground, or the top of a hill model standing on it
   * (the height field leaves hills out). The hill index is built on first use for each zone.
   */
  surfaceHeight = (x: number, y: number): number => {
    const ground = this.getHeight(x, y);
    if (this.surface?.zone !== this.current)
      this.surface = { zone: this.current, index: new SurfaceIndex(hillTriangles(this.current.scene.group)) };
    const hill = this.surface.index.heightAt(x / WORLD_SCALE, -y / WORLD_SCALE);
    return hill === undefined ? ground : Math.max(ground, hill * WORLD_SCALE);
  };

  /** Replace the current zone's scene (and its grass) with `zone` and return it. */
  async switchTo(zone: number): Promise<LoadedZone> {
    const old = this.current;
    const next = await loadZoneScene(this.archive, zone, this.scene);
    this.scene.remove(old.scene.group);
    disposeGroup(old.scene.group);
    old.grass.dispose();
    this.scene.add(next.scene.group);
    this.current = next;
    return next;
  }
}
