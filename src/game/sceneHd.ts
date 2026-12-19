/**
 * HD replacements for the 320x200 town-scene pictures. A scene picture is composed at load time from
 * the original images (and depends on the chapter), so replacements are keyed by a hash of the
 * composed RGBA pixels: `/art/scenes-4x/<hash>.png`, made by `scripts/export-town-scenes.ts` and
 * `tools/upscale`. A missing file just means the original picture is used.
 */

/** FNV-1a over the RGB bytes, as 8 hex digits (alpha is always opaque). */
export function sceneHash(rgba: ArrayLike<number>): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < rgba.length; i++) {
    if ((i & 3) === 3) continue;
    h = Math.imul(h ^ rgba[i]!, 0x01000193);
  }
  return (h >>> 0).toString(16).padStart(8, '0');
}

export const sceneHdUrl = (hash: string): string => `/art/scenes-4x/${hash}.png`;

/**
 * Scene pictures redrawn for the remake (public/scenes/<hash>.png, tools/cutscenes/make_scene_stills.py); they are
 * used before the upscaled originals. `?scenes=original` switches them off.
 */
export const REMAKE_SCENES: ReadonlySet<string> = new Set([
  'a7c906e9', // GDS1A, village by day
  'c589d5df', // GDS1B, the inn
  '40899e00', // GDS1C, the shop
  'be8d43fb', // GDS1D, village by night
  'f3d666a6', // GDS2A, castle at sunset
  '4ac072dd', // GDS2B, the woman in the pink robe
  '1d05c161', // GDS2C, tavern
  'e34fd734', // GDS2D, decorated chamber
  '66ad9763', // GDS2E, door in the cave
  '44439685', // GDS2F, armourer
  'd16bc7ec', // GDS2G, storeroom
  '1f7abd70', // GDS3A, town street at sunset
  'ce43419e', // GDS3B, tavern
  'a4b83d35', // GDS3C, decorated chamber
  'bed31d15', // GDS3D, armourer
  '059be716', // GDS4A, fortress wall in the snow
  '4616ff00', // GDS4B, mountain tavern
  '462cfeab', // GDS4D, general store
  'bf2d32a4', // GDS5A, keep on a crag above the clouds
  '7af91323', // GDS5B, library
  '13c5a7a8', // GDS5D, storeroom
  '8ceef69f', // GDS6A, town square
  'd1d27999', // GDS6B, tavern
  '2f9d4b8e', // GDS7A, mountain town at sunset
  '0096aaef', // GDS7B, tavern
  '8d9eb732', // GDS7C, smithy
  'f995af54', // GDS8A, castle in the canyon
  '7ac64a44', // GDS8C, armourer
  '7addde66', // GDS9A, town square with a fountain
  'a937866e', // GDS9B, inn
  '0247bbd8', // GDS9C, the merchant
  '922add5e', // GDS10A, ruined keep at sunset
  'cbcb0260', // GDS10B, tavern
  '60db76bb', // GDS10C, cavern with cauldrons
  '6e898e2f', // GDS10D, armourer
  '678f1097', // GDS11A, harbour at night
  '1fbb0dea', // GDS11B, dockside tavern
  '7dc60873', // GDS11C, temple at sunset
  '6f28ced2', // GDS11D, decorated chamber
  'ff730d55', // GDS11E, storeroom
  '0095ebb8', // GDS12A, burned ruins
  'd7380536', // GDS40C, woman in a black gown
  '5f74f42e', // GDS40I, waterfall
  '9fd494ba', // GDS70A, temple emblem
  'd0beb3b4', // GDS70B, temple emblem
  '3e8fe34e', // GDS70C, temple emblem
  'ba080550', // GDS70D, temple emblem
  'b3dcfa27', // GDS70E, temple emblem
  'b5a8e1b9', // GDS70F, temple emblem
  'b35be0e3', // GDS70G, temple emblem
  '54fa707d', // GDS70H, temple emblem
  'a5b66fbc', // GDS70I, temple emblem
  '323a0a5a', // GDS70J, temple emblem
]);

export const remakeSceneUrl = (hash: string): string => `/scenes/${hash}.png`;

/** Whether the remake's redrawn scene pictures are wanted (`?scenes=original` switches back to the originals). */
export function remakeScenesEnabled(search = globalThis.location?.search ?? ''): boolean {
  return new URLSearchParams(search).get('scenes') !== 'original';
}

/** Where the picture for a scene hash comes from: the remake's redrawing when there is one, else the upscale. */
export function scenePictureUrl(hash: string, remake = remakeScenesEnabled()): string {
  return remake && REMAKE_SCENES.has(hash) ? remakeSceneUrl(hash) : sceneHdUrl(hash);
}

/** The redrawn or upscaled picture for composed scene pixels, or undefined when none exists or it fails to load. */
export async function loadSceneHd(rgba: ArrayLike<number>): Promise<HTMLImageElement | undefined> {
  const url = scenePictureUrl(sceneHash(rgba));
  try {
    const res = await fetch(url, { method: 'HEAD' });
    if (!res.ok || !(res.headers.get('content-type') ?? '').startsWith('image/')) return undefined;
    const img = new Image();
    img.src = url;
    await img.decode();
    return img;
  } catch {
    return undefined;
  }
}
