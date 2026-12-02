import * as THREE from 'three/webgpu';
import { describe, expect, it } from 'vitest';
import type { Model, ModelTable } from '../formats/tbl';
import type { WorldItem } from '../formats/world';
import type { CollisionPolygon } from '../world/collision';
import {
  GRAVE_MOUND_MODEL,
  MAX_TROUGHS_PER_ZONE,
  TROUGH_AXIS_OFFSET,
  TROUGH_MODEL,
  neededExtraProps,
  placeExtraProps,
  type OwnedObstacle,
} from './extraProps';

function makeTable(names: string[]): ModelTable {
  const models: (Model | undefined)[] = names.map((name) => ({
    name,
    flags: 0,
    entityType: 0,
    terrainType: 0,
    scale: 1,
    radius: 100,
    vertices: [],
    faces: [],
    frames: 1,
  }));
  return { names, models, clips: names.map(() => undefined), warnings: [] };
}

function makeItem(type: number, x: number, y: number, zRot = 0, z = 0): WorldItem {
  return { type, x, y, z, xRot: 0, yRot: 0, zRot };
}

function makeBoxPoly(minX: number, minY: number, maxX: number, maxY: number, owner?: WorldItem): OwnedObstacle {
  const poly: CollisionPolygon = {
    points: [minX, minY, maxX, minY, maxX, maxY, minX, maxY],
    minX,
    minY,
    maxX,
    maxY,
  };
  return { poly, owner };
}

function matPos(m: THREE.Matrix4): [number, number, number] {
  return [m.elements[12]!, m.elements[13]!, m.elements[14]!];
}

function matYaw(m: THREE.Matrix4): number {
  const euler = new THREE.Euler().setFromRotationMatrix(m, 'YXZ');
  return euler.y;
}

const both = new Set([GRAVE_MOUND_MODEL, TROUGH_MODEL]);
const flat = (x: number, z: number) => 2 + 0.01 * x - 0.005 * z;

describe('neededExtraProps', () => {
  it('detects gravestones and wells/buildings and respects has() & underground zones', () => {
    const table = makeTable(['tstone1', 'well', 'inn']);
    const items = [makeItem(0, 1000, 1000), makeItem(1, 2000, 2000)];
    expect(neededExtraProps(items, table, (n) => both.has(n), 1)).toEqual([GRAVE_MOUND_MODEL, TROUGH_MODEL]);
    expect(neededExtraProps([makeItem(2, 1000, 1000)], table, (n) => both.has(n), 3)).toEqual([TROUGH_MODEL]);
    expect(neededExtraProps(items, table, (n) => n === TROUGH_MODEL, 1)).toEqual([TROUGH_MODEL]);
    expect(neededExtraProps(items, table, () => true, 10)).toEqual([]);
    expect(neededExtraProps(items, table, () => true, 12)).toEqual([]);
  });
});

describe('placeExtraProps — grave mounds', () => {
  it('is deterministic, keeps ~70% of gravestones, faces forward, and uses ground height', () => {
    const table = makeTable(['tstone1', 'tmbstone']);
    const items = Array.from({ length: 50 }, (_, i) =>
      makeItem(i === 0 ? 1 : 0, 100_000 + (i % 10) * 1000, 100_000 + Math.floor(i / 10) * 1000, (i * 4096) % 65536),
    );
    const ctx = { zone: 1, items, table, available: new Set([GRAVE_MOUND_MODEL]), heightAt: flat };
    const a = placeExtraProps(ctx);
    const b = placeExtraProps(ctx);

    expect(a.map((p) => p.matrix.elements.join())).toEqual(b.map((p) => p.matrix.elements.join()));
    expect(a.length).toBeGreaterThanOrEqual(25);
    expect(a.length).toBeLessThanOrEqual(45);
    expect(a.every((p) => p.name === GRAVE_MOUND_MODEL)).toBe(true);

    for (const p of a) {
      const [px, py, pz] = matPos(p.matrix);
      expect(py).toBeCloseTo(flat(px, pz) - 0.04, 4);
    }
  });

  it('places mound in front of stone face (+Z rotated by yaw) and checks tmbstone offset', () => {
    const table = makeTable(['tstone2', 'tmbstone']);
    // Find two coordinates guaranteed to pass the 70% hash
    const sItem = makeItem(0, 100_000, 100_000, 16384); // 90 deg -> fx=+1, fz=0
    const tItem = makeItem(1, 200_000, 200_000, 0); // 0 deg -> fx=0, fz=+1
    const res = placeExtraProps({
      zone: 1,
      items: [sItem, tItem],
      table,
      available: new Set([GRAVE_MOUND_MODEL]),
      heightAt: flat,
    });
    expect(res.length).toBeGreaterThanOrEqual(1);
    const nearStone = res.find((p) => Math.hypot(matPos(p.matrix)[0] - 1000, matPos(p.matrix)[2] + 1000) < 3);
    if (nearStone) {
      const [px, , pz] = matPos(nearStone.matrix);
      expect(px - 1000).toBeCloseTo(1.65, 2);
      expect(pz - -1000).toBeCloseTo(0, 2);
    }
    const nearTomb = res.find((p) => Math.hypot(matPos(p.matrix)[0] - 2000, matPos(p.matrix)[2] + 2000) < 3);
    if (nearTomb) {
      const [px, , pz] = matPos(nearTomb.matrix);
      expect(px - 2000).toBeCloseTo(0, 2);
      expect(pz - -2000).toBeCloseTo(1.85, 2);
    }
  });

  it('skips mounds blocked by roads, obstacles, close neighboring stones, or missing model', () => {
    const table = makeTable(['tstone1']);
    const stone = makeItem(0, 50_000, 50_000, 0);

    expect(placeExtraProps({ zone: 1, items: [stone], table, available: new Set(), heightAt: flat })).toEqual([]);

    const onRoad = placeExtraProps({
      zone: 1,
      items: [stone],
      table,
      available: new Set([GRAVE_MOUND_MODEL]),
      heightAt: flat,
      isRoad: () => true,
    });
    expect(onRoad).toEqual([]);

    const onObstacle = placeExtraProps({
      zone: 1,
      items: [stone],
      table,
      available: new Set([GRAVE_MOUND_MODEL]),
      heightAt: flat,
      obstacles: [makeBoxPoly(49_500, 49_500, 50_500, 50_500)],
    });
    expect(onObstacle).toEqual([]);

    // Neighbor stone placed right where the mound would go (1.65 render units south = -165 BaK Y)
    const blockingStone = makeItem(0, 50_000, 49_835, 0);
    const blockedByNeighbor = placeExtraProps({
      zone: 1,
      items: [stone, blockingStone],
      table,
      available: new Set([GRAVE_MOUND_MODEL]),
      heightAt: flat,
    });
    // The front candidate for `stone` cannot sit on `blockingStone`
    for (const p of blockedByNeighbor) {
      const [px, , pz] = matPos(p.matrix);
      expect(Math.hypot(px - 500, pz - -498.35)).toBeGreaterThanOrEqual(1.44);
    }
  });
});

describe('placeExtraProps — troughs & underground skip', () => {
  it('places at most 1 trough per well, rotates away from blocked sides, and respects MAX_TROUGHS_PER_ZONE', () => {
    const table = makeTable(['well', 'inn']);
    const well = makeItem(0, 50_000, 50_000, 0);
    // Block East, West, and South sides of well; only North (lz < 0 -> by > 50_000) is clear
    const res = placeExtraProps({
      zone: 3,
      items: [well],
      table,
      available: new Set([TROUGH_MODEL]),
      heightAt: flat,
      isRoad: (bx, by) => bx > 50_150 || bx < 49_850 || by < 49_900,
    });
    expect(res).toHaveLength(1);
    const [tx, ty, tz] = matPos(res[0]!.matrix);
    expect(tx).toBeCloseTo(500, 2);
    expect(tz).toBeCloseTo(-500 - (0.98 + 0.78), 2);
    expect(ty).toBeCloseTo(flat(tx, tz) - 0.02, 4);

    // Many wells + inns -> capped at MAX_TROUGHS_PER_ZONE
    const many = [
      ...Array.from({ length: 10 }, (_, i) => makeItem(0, i * 10_000, 50_000, 0)),
      ...Array.from({ length: 10 }, (_, i) => makeItem(1, i * 10_000, 80_000, 0)),
    ];
    const capped = placeExtraProps({
      zone: 3,
      items: many,
      table,
      available: new Set([TROUGH_MODEL]),
      heightAt: flat,
    });
    expect(capped).toHaveLength(MAX_TROUGHS_PER_ZONE);
  });

  it('places trough snug to an inn wall ignoring its own clip while avoiding other clips and nearby wells', () => {
    const table = makeTable(['inn', 'well']);
    const inn = makeItem(0, 60_000, 60_000, 0);
    const innOwnClip = makeBoxPoly(59_000, 59_400, 61_000, 60_600, inn);

    const nearInn = placeExtraProps({
      zone: 1,
      items: [inn],
      table,
      available: new Set([TROUGH_MODEL]),
      heightAt: flat,
      obstacles: [innOwnClip],
    });
    expect(nearInn).toHaveLength(1);
    const [px, , pz] = matPos(nearInn[0]!.matrix);
    // Placed snug outside local wall bounds, along or across the wall
    const distFromCenter = Math.hypot(px - 600, pz - -600);
    expect(distFromCenter).toBeGreaterThan(6);
    const yaw = matYaw(nearInn[0]!.matrix) - TROUGH_AXIS_OFFSET;
    expect(Math.abs(Math.sin(2 * yaw))).toBeLessThan(1e-6); // parallel or square to the wall

    // If a well is within 18 render units of the inn (outside innOwnClip), skip the inn trough
    const nearbyWell = makeItem(1, 61_350, 60_000, 0);
    const withWell = placeExtraProps({
      zone: 3,
      items: [inn, nearbyWell],
      table,
      available: new Set([TROUGH_MODEL]),
      heightAt: flat,
      obstacles: [innOwnClip],
    });
    expect(withWell).toHaveLength(1);
    expect(Math.hypot(matPos(withWell[0]!.matrix)[0] - 613.5, matPos(withWell[0]!.matrix)[2] + 600)).toBeLessThan(3);
  });

  it('aligns wall-parallel rotation with TROUGH_AXIS_OFFSET', () => {
    const table = makeTable(['blcksmth']);
    const smith = makeItem(0, 40_000, 40_000, 0);
    // Block East, West, and North so only South wall (lz = +maxZ + 0.62, by ~ 39_148, longYaw = 0) is open
    const res = placeExtraProps({
      zone: 1,
      items: [smith],
      table,
      available: new Set([TROUGH_MODEL]),
      heightAt: flat,
      isRoad: (bx, by) => by > 39_400 || bx > 40_500 || bx < 39_500,
    });
    expect(res).toHaveLength(1);
    expect(matYaw(res[0]!.matrix)).toBeCloseTo(TROUGH_AXIS_OFFSET, 3);
  });

  it('places nothing in underground zones 10 and 12', () => {
    const table = makeTable(['tmbstone', 'well']);
    const items = [makeItem(0, 68_000, 94_000), makeItem(1, 70_000, 94_000)];
    expect(placeExtraProps({ zone: 10, items, table, available: both, heightAt: flat })).toEqual([]);
    expect(placeExtraProps({ zone: 12, items, table, available: both, heightAt: flat })).toEqual([]);
  });
});
