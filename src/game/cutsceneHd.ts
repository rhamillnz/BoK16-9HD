import type { TtmFrame } from '../formats/ttm';

/**
 * HD (4x) replacements for cutscene and book pictures.
 * - Cutscenes: whole frames, upscaled after the original renderer has composed them, so a moving piece (a
 *   talking head) always matches the picture it sits on. `scripts/export-cutscene-frames.ts` writes each distinct
 *   frame by its hash (sceneHash); tools/upscale puts them in art/reference/cutscene-frames-4x/, served from
 *   /art/cutscene-frames-4x/.
 * - Books: the drawn capitals and borders of BOOK.BMX, one picture per (image, palette), exported by
 *   `scripts/export-cutscene-art.ts` and served from /art/cutscenes-4x/.
 * A missing file means the original picture is used, enlarged.
 */

/** Upscale factor of the HD pictures. */
export const HD_SCALE = 4;

/** An upscaled picture as the browser holds it (an image or a canvas). */
export type HdPicture = CanvasImageSource & { width: number; height: number };

const stem = (name: string) => name.replace(/\.[A-Z0-9]+$/i, '').toUpperCase();

/** File stem of image `index` of BMX file `bmx` in palette `pal`: `INT_TITL-0-INT_TITL`. */
export const hdSpriteName = (bmx: string, index: number, pal: string): string => `${stem(bmx)}-${index}-${stem(pal)}`;

/** File stem of screen `scx` in palette `pal`: `C11-C11A`. */
export const hdScreenName = (scx: string, pal: string): string => `${stem(scx)}-${stem(pal)}`;

export const hdUrl = (stemName: string): string => `/art/cutscenes-4x/${stemName}.png`;

/** The player wants the upscaled art (Options > Cutscene art; `?hdart=0` turns it off for a test). */
export function hdArtWanted(setting: 'hd' | 'original'): boolean {
  return setting === 'hd' && new URLSearchParams(globalThis.location?.search ?? '').get('hdart') !== '0';
}

export interface HdUse {
  sprites: { bmx: string; index: number; pal: string }[];
  screens: { scx: string; pal: string }[];
}

/**
 * Which pictures a cutscene draws in which palette, by walking its ops in file order and tracking the image
 * and palette slots, as the renderer does.
 */
export function hdUses(frames: readonly TtmFrame[]): HdUse {
  const images = new Map<number, string>();
  const palettes = new Map<number, string>();
  let imageSlot = 0;
  let paletteSlot = 0;
  const sprites = new Map<string, HdUse['sprites'][number]>();
  const screens = new Map<string, HdUse['screens'][number]>();
  for (const f of frames) {
    for (const op of f.ops) {
      switch (op.op) {
        case 'slotImage':
          imageSlot = op.slot;
          break;
        case 'slotPalette':
          paletteSlot = op.slot;
          break;
        case 'loadImage':
          images.set(imageSlot, op.name);
          break;
        case 'loadPalette':
          palettes.set(paletteSlot, op.name);
          break;
        case 'loadScreen': {
          const pal = palettes.get(paletteSlot);
          if (pal) screens.set(hdScreenName(op.name, pal), { scx: op.name, pal });
          break;
        }
        case 'sprite':
        case 'spriteRotated': {
          const bmx = images.get(op.slot);
          const pal = palettes.get(paletteSlot);
          if (bmx && pal) sprites.set(hdSpriteName(bmx, op.index, pal), { bmx, index: op.index, pal });
          break;
        }
        default:
          break;
      }
    }
  }
  return { sprites: [...sprites.values()], screens: [...screens.values()] };
}

/** Every cutscene of the game with the chapter it plays in (for exporting its frames). */
export const ALL_CUTSCENES: readonly { ads: string; ttm: string; chapter: number }[] = [
  { ads: 'INTRO.ADS', ttm: 'INTRO.TTM', chapter: 1 },
  ...Array.from({ length: 9 }, (_, i) => ({ ads: `CHAPTER${i + 1}.ADS`, ttm: `CHAPTER${i + 1}.TTM`, chapter: i + 1 })),
  ...Array.from({ length: 9 }, (_, i) =>
    [1, 2, 3].map((k) => ({ ads: `C${i + 1}${k}.ADS`, ttm: `C${i + 1}${k}.TTM`, chapter: i + 1 })),
  ).flat(),
];

/**
 * A whole cutscene frame upscaled (scripts/export-cutscene-frames.ts), by the hash of the original frame's pixels
 * (sceneHash). Upscaling finished frames keeps moving pieces matched to the picture they are drawn on.
 */
export const cutsceneFrameUrl = (hash: string): string => `/art/cutscene-frames-4x/${hash}.png`;

/** C12.TTM (end of chapter 1), built by tools/cutscenes/make_c12_frames.py; its plain black and white frames stay. */
const C12_FRAMES = `
  d9b4de55 9b3175f8 fcf47f66 93e9a915 c48590ce 97f2079c e8894048 7e3189d2 d259a077 7cbbce3d
  245bff3c 4c2c2694 9c700326 4bfb4a17 79d02b7f 646947dc 0daaeafd 3bd0e432 d589f4d6 32527e47
  e74ff8dc c500915c a0198b79 412b85f4 08be0c55 be370ba1 cb3bafa1 a39acbb9 57feb3d4 15bb705a
  70f8e1ea 5c1947cd bdbe614b e083725e dd5dc968 6b6a8260 15296d83 5035758d c3e86681 497a45d0
  a5ea4385 6d5ba19c e7a2cd1c f54409c8 b59d4dfe b82b247c 51de6765 2d89bbdc 8de11f4f 85ffec3c
  5e46da3d bacab719 27babe78 53aa0bbf b02e7c9e 4cd65e2f 17ca0755 62046170 3dd0b5f1 bf2a9041
  8675444a 29595889 669a17c7 1084c390 3478bb4c d5d729a8 858a90e2 d5cf2e8f ae924106 d9b0e7d0
  ea187b6d 79af02e1 0b17e356 4f931102 39bfc262 c92d03ce 519295ff f82a42cd fa5c5b92 6e697e19
  d09dfe87 a82aafc0 acbd6e3b 050b338a e8299202 cff5ed6b 3aa984ed c0b31827 913977be 1b183dd5
  8a178e9a a03ccbb0 caf76770 b20c0b4a 69ef6e1d 48dc1f4c a68a37a2 a3e828fc e9ff7f8f 5f0dabe6
`
  .trim()
  .split(/\s+/);

/** CHAPTER1.TTM (the chapter 1 title card), built by tools/cutscenes/make_chapter_card.py. */
const CHAPTER1_FRAMES =
  `888aed73 f4f540ce 0f521138 2a5fd744 c512d949 34c9449b bb583762 3f022c76 722c64ac bf0d1a76 541b33e8`.split(' ');

/**
 * Cutscene frames replaced with the remake's own characters (public/cutscenes/<hash>.png).
 * `?cutscenes=original` switches them off.
 */
export const REMAKE_CUTSCENE_FRAMES: ReadonlySet<string> = new Set([
  '18f3df55',
  'd687d481',
  '81713e6f',
  '641eadb5',
  'c6a380f1',
  'c0ac9fbe',
  'f7a74f9c',
  'ef09b9b1',
  'd248604f',
  'ba432c14',
  '839e1ce2',
  '374fce90',
  'c7ccd474',
  ...C12_FRAMES,
  ...CHAPTER1_FRAMES,
]);

/** Whether the remake's redrawn cutscene frames are wanted (`?cutscenes=original` switches back to the originals). */
export function remakeCutscenesEnabled(search = globalThis.location?.search ?? ''): boolean {
  return new URLSearchParams(search).get('cutscenes') !== 'original';
}

export const remakeCutsceneUrl = (hash: string): string => `/cutscenes/${hash}.png`;
