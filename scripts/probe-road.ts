// Walk Follow Road along a zone's road from a point and report where it stops (fork / end), with the road mask
// around each stop, to check that forks are real junctions.
//   npx vite-node scripts/probe-road.ts <zone> <x> <y> <heading> [maxSteps]
import { readFileSync } from 'node:fs';
import { ResourceArchive } from '../src/formats/archive';
import { roadMask } from '../src/render/grassGround';
import { followRoad, waysOn } from '../src/world/followRoad';
import { headingToVector } from '../src/world/partyController';
import { loadZone } from '../src/world/zone';

const D = process.env.BAK_DIR ?? 'C:/Program Files (x86)/GOG Galaxy/Games/Betrayal at Krondor';
const a = new ResourceArchive(readFileSync(`${D}/KRONDOR.RMF`), readFileSync(`${D}/KRONDOR.001`));
const [zone, x0, y0, h0, max = 4000] = process.argv.slice(2).map(Number);
const mask = roadMask(loadZone(a, zone!));

const picture = (x: number, y: number, heading: number) => {
  const rows: string[] = [];
  for (let dy = 1500; dy >= -1500; dy -= 100) {
    let row = '';
    for (let dx = -1500; dx <= 1500; dx += 100)
      row += dx === 0 && dy === 0 ? '@' : mask.get(x + dx, y + dy) ? '#' : '.';
    rows.push(row);
  }
  console.log(rows.join('\n'));
  console.log(`ways ${JSON.stringify(waysOn(mask, x, y, heading))} heading ${heading.toFixed(0)}`);
};

let x = x0!;
let y = y0!;
let heading = h0!;
let stops = 0;
// Not on a road: start from the nearest road cell, facing the way the road runs furthest.
if (!mask.get(x, y)) {
  search: for (let r = 100; r < 20000; r += 100)
    for (let k = 0; k < 64; k++) {
      const v = headingToVector(k * 4);
      if (mask.get(x0! + v.x * r, y0! + v.y * r)) {
        x = x0! + v.x * r;
        y = y0! + v.y * r;
        break search;
      }
    }
  console.log(`nearest road ${x.toFixed(0)}, ${y.toFixed(0)}`);
}
let committed = 0;
for (let i = 0; i < max && stops < 8; i++) {
  const step = followRoad(mask, x, y, heading, committed > 0);
  if (step.kind !== 'steer') {
    console.log(`\n${step.kind} at ${x.toFixed(0)}, ${y.toFixed(0)} after ${i} steps`);
    picture(x, y, heading);
    stops++;
    if (step.kind === 'end') break;
    committed = 800; // carry straight on, as a player holding forward after a tap would
    continue;
  }
  const d = ((step.heading - heading + 384) % 256) - 128;
  heading = (heading + d * 0.5 + 256) % 256;
  const v = headingToVector(heading);
  const nx = x + v.x * 60;
  const ny = y + v.y * 60;
  if (!mask.get(nx, ny)) {
    console.log(`\nstep off road at ${x.toFixed(0)}, ${y.toFixed(0)}`);
    picture(x, y, heading);
    break;
  }
  x = nx;
  y = ny;
  committed = Math.max(0, committed - 60);
}
console.log(`\nfinished at ${x.toFixed(0)}, ${y.toFixed(0)} heading ${heading.toFixed(0)}`);
