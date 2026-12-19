import { describe, expect, it } from 'vitest';
import { REMAKE_SCENES, remakeScenesEnabled, remakeSceneUrl, sceneHash, sceneHdUrl, scenePictureUrl } from './sceneHd';

describe('sceneHash', () => {
  it('is stable, 8 hex digits and sensitive to colour changes', () => {
    const a = new Uint8ClampedArray([1, 2, 3, 255, 4, 5, 6, 255]);
    const b = new Uint8ClampedArray([1, 2, 3, 255, 4, 5, 7, 255]);
    expect(sceneHash(a)).toMatch(/^[0-9a-f]{8}$/);
    expect(sceneHash(a)).toBe(sceneHash(new Uint8ClampedArray(a)));
    expect(sceneHash(a)).not.toBe(sceneHash(b));
  });
  it('ignores alpha', () => {
    expect(sceneHash([1, 2, 3, 255])).toBe(sceneHash([1, 2, 3, 0]));
  });
  it('maps to a path under /art/scenes-4x', () => {
    expect(sceneHdUrl('0123abcd')).toBe('/art/scenes-4x/0123abcd.png');
  });
});

describe('scenePictureUrl', () => {
  it('uses the remake picture for a redrawn scene unless the originals are asked for', () => {
    const [hash] = [...REMAKE_SCENES];
    if (!hash) return;
    expect(scenePictureUrl(hash, true)).toBe(remakeSceneUrl(hash));
    expect(scenePictureUrl(hash, false)).toBe(sceneHdUrl(hash));
  });
  it('falls back to the upscale for other scenes', () => {
    expect(scenePictureUrl('00000000', true)).toBe('/art/scenes-4x/00000000.png');
  });
  it('reads ?scenes=original', () => {
    expect(remakeScenesEnabled('?scenes=original')).toBe(false);
    expect(remakeScenesEnabled('')).toBe(true);
  });
});
