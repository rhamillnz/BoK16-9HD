// Survey for the flyover film: chapter 1 start, zone towns and building placements (BaK units).
import { readFileSync } from 'node:fs';
import { ResourceArchive } from '../../src/formats/archive';
import { loadChapterStart, loadZone } from '../../src/world/zone';
import { parseFMapTowns } from '../../src/formats/fullMap';

const dir = 'C:/Program Files (x86)/GOG Galaxy/Games/Betrayal at Krondor';
const archive = new ResourceArchive(readFileSync(`${dir}/KRONDOR.RMF`), readFileSync(`${dir}/KRONDOR.001`));
const start = loadChapterStart(archive, 1);
console.log('START', JSON.stringify(start));
const towns = parseFMapTowns(archive.get('FMAP_TWN.DAT'));
console.log(
  'TOWNS',
  towns
    .filter((t) => t.name)
    .map((t) => `${t.name}(${t.type})@${t.x},${t.y}`)
    .join('; '),
);
const data = loadZone(archive, start.zone);
const names = data.table.names;
console.log('MODELS', names?.length);
const counts = new Map<string, { n: number; pts: string[] }>();
for (const it of data.items) {
  const name = names?.[it.type] ?? String(it.type);
  const e = counts.get(name) ?? { n: 0, pts: [] };
  e.n++;
  if (e.pts.length < 40) e.pts.push(`${it.x},${it.y}`);
  counts.set(name, e);
}
for (const [k, v] of [...counts].sort((a, b) => b[1].n - a[1].n))
  console.log(k.padEnd(12), String(v.n).padStart(5), v.pts.slice(0, 40).join(' '));

// ---- Road route from the start to the first town, and a top-down survey map ----
import { writeFileSync, mkdirSync } from 'node:fs';
import { roadMask } from '../../src/render/grassGround';
import { encodePNG } from '../png';

const mask = roadMask(data);
const STEP = 400;
let minX = Infinity,
  maxX = -Infinity,
  minY = Infinity,
  maxY = -Infinity;
for (const [tx, ty] of data.tiles) {
  minX = Math.min(minX, tx * 64000);
  maxX = Math.max(maxX, (tx + 1) * 64000);
  minY = Math.min(minY, ty * 64000);
  maxY = Math.max(maxY, (ty + 1) * 64000);
}
const W = Math.ceil((maxX - minX) / STEP),
  H = Math.ceil((maxY - minY) / STEP);
const road = new Uint8Array(W * H);
for (let j = 0; j < H; j++)
  for (let i = 0; i < W; i++) road[j * W + i] = mask.get(minX + (i + 0.5) * STEP, minY + (j + 0.5) * STEP) ? 1 : 0;
const cell = (x: number, y: number) => [Math.floor((x - minX) / STEP), Math.floor((y - minY) / STEP)] as const;
// BFS along the road from the road cell nearest the start
const [si, sj] = cell(start.x, start.y);
let best = -1,
  bd = Infinity;
for (let j = 0; j < H; j++)
  for (let i = 0; i < W; i++)
    if (road[j * W + i]) {
      const d = (i - si) ** 2 + (j - sj) ** 2;
      if (d < bd) {
        bd = d;
        best = j * W + i;
      }
    }
const dist = new Int32Array(W * H).fill(-1),
  prev = new Int32Array(W * H).fill(-1);
const queue = [best];
dist[best] = 0;
for (let h = 0; h < queue.length; h++) {
  const c = queue[h]!,
    i = c % W,
    j = (c / W) | 0;
  for (const [di, dj] of [
    [1, 0],
    [-1, 0],
    [0, 1],
    [0, -1],
    [1, 1],
    [1, -1],
    [-1, 1],
    [-1, -1],
  ] as const) {
    const ni = i + di,
      nj = j + dj;
    if (ni < 0 || nj < 0 || ni >= W || nj >= H) continue;
    const n = nj * W + ni;
    if (!road[n] || dist[n] >= 0) continue;
    dist[n] = dist[c]! + 1;
    prev[n] = c;
    queue.push(n);
  }
}
console.log('START road cell distance from start (units):', Math.sqrt(bd) * STEP);
const BUILDINGS = new Set(['inn', 'house', 'house1', 'blcksmth', 'temple']);
const reach: { name: string; x: number; y: number; d: number; cell: number }[] = [];
for (const it of data.items) {
  const name = names[it.type]!;
  if (!BUILDINGS.has(name)) continue;
  const [ci, cj] = cell(it.x, it.y);
  let bestD = Infinity,
    bc = -1;
  for (let dj = -10; dj <= 10; dj++)
    for (let di = -10; di <= 10; di++) {
      const n = (cj + dj) * W + (ci + di);
      if (n < 0 || n >= W * H || dist[n]! < 0) continue;
      if (dist[n]! < bestD) {
        bestD = dist[n]!;
        bc = n;
      }
    }
  reach.push({ name, x: it.x, y: it.y, d: bestD * STEP, cell: bc });
}
reach.sort((a, b) => a.d - b.d);
console.log('BUILDINGS BY ROAD DISTANCE');
for (const r of reach) console.log(`  ${r.name} @${r.x},${r.y} road ${Math.round(r.d)}`);
// Path to the first reached building
const first = reach[0]!;
const path: [number, number][] = [];
for (let c = first.cell; c >= 0; c = prev[c]!)
  path.push([minX + ((c % W) + 0.5) * STEP, minY + (((c / W) | 0) + 0.5) * STEP]);
path.reverse();
mkdirSync('shots/film', { recursive: true });
writeFileSync(
  'shots/film/route.json',
  JSON.stringify({ start, first, path: path.filter((_, k) => k % 5 === 0 || k === path.length - 1) }, null, 1),
);
// Map PNG: grey ground, brown road, green trees, purple hills, red buildings, yellow route, blue start
const px = new Uint8ClampedArray(W * H * 4);
for (let k = 0; k < W * H; k++) {
  const r = road[k];
  px.set(r ? [170, 130, 80, 255] : [40, 60, 40, 255], k * 4);
}
const dot = (x: number, y: number, c: number[], r = 1) => {
  const [i, j] = cell(x, y);
  for (let b = -r; b <= r; b++)
    for (let a = -r; a <= r; a++) {
      const ii = i + a,
        jj = H - 1 - (j + b);
      if (ii >= 0 && jj >= 0 && ii < W && jj < H) px.set([...c, 255], (jj * W + ii) * 4);
    }
};
// flip y so north is up when writing: rebuild with flip
const flipped = new Uint8ClampedArray(W * H * 4);
for (let j = 0; j < H; j++) flipped.set(px.subarray(j * W * 4, (j + 1) * W * 4), (H - 1 - j) * W * 4);
px.set(flipped);
for (const it of data.items) {
  const n = names[it.type]!;
  if (/^tree/.test(n)) dot(it.x, it.y, [30, 140, 40], 0);
  else if (/^(zero|one|landscp)/.test(n)) dot(it.x, it.y, [150, 90, 170], 3);
  else if (BUILDINGS.has(n)) dot(it.x, it.y, [230, 40, 40], 3);
}
for (const [x, y] of path) dot(x, y, [250, 220, 40], 0);
dot(start.x, start.y, [60, 120, 255], 5);
writeFileSync('shots/film/survey-map.png', encodePNG(W, H, px, 1));
console.log('MAP', W, H, 'bounds', minX, maxX, minY, maxY, 'path pts', path.length);
