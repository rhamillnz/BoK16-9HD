import * as THREE from 'three/webgpu';
import { AssetOverrides } from '../assets/overrides';
import type { ZoneData } from '../world/zone';
import { overriddenModelNames, slotTextureUrl, type ZoneOverridePlan } from './overrideResolve';
import { usedSlotImages } from './zoneScene';
import { isHillModel } from './hillMesh';
import { DEADWOOD_MODELS } from './deadwood';
import { FLORA } from './flora';
import { SCATTER_MODELS } from './scatter';
import { ROAD_STONES } from './roadStones';
import { EXTRA_TREES, pbrPlantName } from './treeStyle';
import { pbrRockRequested } from './pbrRock';
import { useTreeGenMaterials } from './treeGenMaterial';
import { BUILDING_MODELS, KIT_PROP_MODELS, useBuildingMaterials } from './buildingMaterial';
import { isCrystalModel, useCrystalMaterials } from './crystalMaterial';
import { useWaySignMaterials, waySignKind } from './waySignMaterial';
import { neededExtraProps } from './extraProps';

export type { ZoneOverridePlan };

/** True when `url` serves an image (the dev server's SPA fallback answers misses with HTML). */
async function imageExists(url: string): Promise<boolean> {
  try {
    const res = await fetch(url, { method: 'HEAD' });
    return res.ok && (res.headers.get('content-type') ?? '').startsWith('image/');
  } catch {
    return false;
  }
}

/**
 * Loads everything the zone's overrides need: model .glb files listed in the manifest and
 * upscaled slot textures that exist under /art. Anything missing silently falls back to the
 * original data, so this never throws.
 */
export async function prepareZoneOverrides(zone: ZoneData, overrides?: AssetOverrides): Promise<ZoneOverridePlan> {
  const plan: ZoneOverridePlan = { models: new Map(), slotTextures: new Map() };
  try {
    overrides ??= await AssetOverrides.fromUrl();
  } catch (err) {
    console.warn('Override manifest unavailable, using original assets', err);
  }

  // Rocks and bushes scattered over the zone's hills (not tied to any item).
  const hasHills = zone.items.some((item) => {
    const model = zone.table.models[item.type];
    return model && isHillModel(model.name);
  });
  const scatterNames = overrides
    ? [...(hasHills ? SCATTER_MODELS : []), ...ROAD_STONES].filter((n) => overrides.has(n))
    : [];

  // A few of the zone's trees are drawn as the extra HD conifers (see treeOverrideName).
  const usedNames = overrides
    ? overriddenModelNames(zone.items, zone.table, (n) => overrides.has(n))
    : new Set<string>();
  const hasTrees = [...usedNames].some((n) => /^tree\d+a?$/.test(n));
  // With ?pbr=1 the TreeGen species (bare oak included) give the variety, and the dark Pixal3D extras read as blobs.
  const pbr = pbrRockRequested();
  const has = (n: string) => overrides?.has(n) ?? false;
  const extraNames = overrides && hasTrees && !pbr ? EXTRA_TREES.filter((n) => overrides.has(n)) : [];
  const decorNames = overrides ? neededExtraProps(zone.items, zone.table, (n) => overrides.has(n), zone.zone) : [];
  // TreeGen ground flora (floraField.ts) for outdoor zones in the new look, and deadwood under the trees (deadwood.ts).
  const floraNames =
    overrides && pbr && (hasHills || hasTrees)
      ? [...FLORA.map((f) => f.model), ...(hasTrees ? DEADWOOD_MODELS : [])].filter((n) => overrides.has(n))
      : [];

  const loader = new THREE.TextureLoader();
  await Promise.all([
    ...(overrides
      ? scatterNames.map(async (name) => {
          const key = pbr ? pbrPlantName(name, has) : name;
          const r = await overrides.resolve(key);
          if (r.fallback) return;
          if (key !== name) useTreeGenMaterials(r.scene);
          plan.models.set(name, r.scene);
        })
      : []),
    ...(overrides
      ? [...new Set([...usedNames, ...extraNames, ...decorNames, ...floraNames])].map(async (name) => {
          const key = pbr ? pbrPlantName(name, has) : name;
          const r = await overrides.resolve(key);
          if (r.fallback) return;
          if (key !== name) useTreeGenMaterials(r.scene);
          // Stone markers get weathered rock, wooden signs a light old-wood scan (Reuben chose wood-after3).
          const sign = pbr ? waySignKind(name) : undefined;
          if (sign) useWaySignMaterials(r.scene, sign);
          // Town buildings: scanned plaster, brick and stone, toned-down roofs and timber.
          if (pbr && (BUILDING_MODELS.has(name) || KIT_PROP_MODELS.has(name))) useBuildingMaterials(r.scene);
          if (pbr && isCrystalModel(name)) useCrystalMaterials(r.scene);
          plan.models.set(name, r.scene);
        })
      : []),
    ...usedSlotImages(zone).map(async (index) => {
      const url = slotTextureUrl(zone.zone, index);
      if (!(await imageExists(url))) return;
      try {
        const tex = await loader.loadAsync(url);
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = 8;
        tex.generateMipmaps = true;
        plan.slotTextures.set(index, tex);
      } catch (err) {
        console.warn(`Upscaled slot ${index} failed to load, using original`, err);
      }
    }),
  ]);
  return plan;
}
