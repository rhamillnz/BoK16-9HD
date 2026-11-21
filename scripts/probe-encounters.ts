// List a zone's encounters for one chapter: type, trigger rectangle (cells and world units), flags and, for
// dialogues, the first lines. Usage: npx vite-node scripts/probe-encounters.ts <zone> [x y]   (CH=n for the chapter)
// With x y (world units, as the game's "pos" line times 100, y positive) the list is sorted by distance to it.
import { readFileSync } from 'node:fs';
import { ResourceArchive } from '../src/formats/archive';
import { loadZone } from '../src/world/zone';
import { loadEncounterRunner } from '../src/game/encounterDriver';
import { DialogSession, type DialogStore } from '../src/game/encounterRunner';
import type { EncounterMap } from '../src/world/encounters';

const D = process.env.BAK_DIR ?? 'C:/Program Files (x86)/GOG Galaxy/Games/Betrayal at Krondor';
const a = new ResourceArchive(readFileSync(`${D}/KRONDOR.RMF`), readFileSync(`${D}/KRONDOR.001`));
const zone = Number(process.argv[2] ?? 1);
const at = process.argv.length > 4 ? { x: Number(process.argv[3]), y: Number(process.argv[4]) } : undefined;
const chapter = Number(process.env.CH ?? 1);
const data = loadZone(a, zone);
const read = (n: string) => {
  if (a.has(n)) return a.get(n);
  try {
    return new Uint8Array(readFileSync(`${D}/${n}`));
  } catch {
    return undefined;
  }
};
const world = { chapter, ticks: 0, ticksLastSlept: 0, bytes: new Uint8Array(0x20000), expiringEvents: [] };
const runner = loadEncounterRunner({ read, zone, tiles: data.tiles, chapter, world });
const o = (runner as unknown as { o: { map: EncounterMap; store: DialogStore; defDial: number[]; keywords: string[] } })
  .o;

function firstLines(key: number): string {
  const s = new DialogSession(o.store, world, o.keywords ?? [], { playSound: () => {} });
  try {
    s.start(key);
  } catch (err) {
    return `(could not start: ${String(err)})`;
  }
  const out: string[] = [];
  for (let i = 0; i < 3 && s.view; i++) {
    out.push(`[${s.view.speaker?.name ?? '-'}] ${s.view.snippet.text.replace(/\s+/g, ' ').slice(0, 160)}`);
    if (s.view.options.length > 0) break;
    s.advance();
  }
  return out.join(' | ');
}

const dist = (e: { minX: number; maxX: number; minY: number; maxY: number }) =>
  at ? Math.hypot(Math.max(e.minX - at.x, 0, at.x - e.maxX), Math.max(e.minY - at.y, 0, at.y - e.maxY)) : 0;
const list = o.map.all().sort((p, q) => dist(p) - dist(q));
for (const e of list) {
  const r = e.record;
  const w = Math.abs(r.right - r.left) + 1;
  const h = Math.abs(r.top - r.bottom) + 1;
  console.log(
    [
      r.action.kind.padEnd(10),
      `#${r.tableIndex}`.padEnd(5),
      `tile ${e.tileX},${e.tileY}`,
      `${w}x${h} cells`,
      `x ${e.minX}-${e.maxX} y ${e.minY}-${e.maxY}`,
      at ? `dist ${Math.round(dist(e))}` : '',
      `req ${r.requiredState} inh ${r.inhibitState} done ${r.completionState} rep ${r.repeatable} chFlag ${r.chapterFlag} unk ${r.unknown0},${r.unknown1}`,
    ].join('  '),
  );
  if (r.action.kind === 'dialog' && o.defDial[r.tableIndex] !== undefined)
    console.log(`    ${firstLines(o.defDial[r.tableIndex]!)}`);
}
