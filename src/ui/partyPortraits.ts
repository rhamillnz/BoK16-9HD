/**
 * The remake's own party portraits (public/portraits/, made by tools/portraits/make_portraits.py from the
 * character pictures in art/characters): a head for the party bar and a bust for dialogue, in place of the
 * original's HEADS.BMX and ACT00n.BMX pictures. A character without files keeps the original's.
 * `?portraits=original` switches them off.
 */

/**
 * File stems by character index (HEADS.BMX order: Locklear, Gorath, Owyn, Pug, James, Patrus); dialogue actor n
 * is character n - 1. Undefined (none at present): no picture of our own yet, the original's is kept.
 */
export const PARTY_PORTRAIT_NAMES: readonly (string | undefined)[] = [
  'locklear',
  'gorath',
  'owyn',
  'pug',
  'james',
  'patrus',
];

export interface PartyPortraits {
  /** By character index; undefined where there is no file. */
  heads: (HTMLCanvasElement | undefined)[];
  talk: (HTMLCanvasElement | undefined)[];
}

/** The portrait kinds wanted by the page address: false when it asks for the original's. */
export function partyPortraitsEnabled(search: string): boolean {
  return new URLSearchParams(search).get('portraits') !== 'original';
}

/** A dialogue actor's character index when it is a party member (actors 1 to 6), else undefined. */
export function actorCharacter(actor: number): number | undefined {
  return actor >= 1 && actor <= 6 ? actor - 1 : undefined;
}

async function loadCanvas(url: string): Promise<HTMLCanvasElement | undefined> {
  try {
    const res = await fetch(url);
    // A static host may answer a missing file with its HTML page: that is not a picture.
    if (!res.ok || !(res.headers.get('content-type') ?? '').startsWith('image/')) return undefined;
    const bitmap = await createImageBitmap(await res.blob());
    const canvas = document.createElement('canvas');
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.getContext('2d')!.drawImage(bitmap, 0, 0);
    return canvas;
  } catch {
    return undefined;
  }
}

export async function loadPartyPortraits(
  search = location.search,
  base = '/portraits/',
  names: readonly (string | undefined)[] = PARTY_PORTRAIT_NAMES,
): Promise<PartyPortraits> {
  if (!partyPortraitsEnabled(search)) return { heads: [], talk: [] };
  const [heads, talk] = await Promise.all(
    ['head', 'talk'].map((kind) =>
      Promise.all(names.map((n) => (n ? loadCanvas(`${base}${n}_${kind}.png`) : Promise.resolve(undefined)))),
    ),
  );
  return { heads: heads!, talk: talk! };
}

/** `originals` with every head we have our own picture for replaced. */
export function withPartyHeads<T>(originals: readonly T[], ours: readonly (T | undefined)[]): T[] {
  return originals.map((o, i) => ours[i] ?? o);
}
