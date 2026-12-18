// Renders the road recipes (roadRecipes.ts) side by side: village, highway and path spots in the film zone, at the
// ISOBaK default and close-up zooms, for each of the four recipes. Needs the film server on :5191.
// Usage: node scripts/film/roadvariants.mjs  → shots/pbr/variants/
import { chromium } from 'playwright-core';
import { mkdirSync } from 'node:fs';
const out = 'shots/pbr/variants';
mkdirSync(out, { recursive: true });
const spots = { village: { x: 9843, z: -9927 }, highway: { x: 6875, z: -9495 }, path: { x: 8143, z: -7319 } };
const views = { mid: [35, 40, 25, 0], low: [5, 7.2, 40, 1.05] };
const exe = `${process.env.LOCALAPPDATA}\\ms-playwright\\chromium-1243\\chrome-win64\\chrome.exe`;
const browser = await chromium.launch({
  executablePath: exe,
  headless: true,
  args: ['--enable-unsafe-webgpu', '--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
});
for (let k = 1; k <= 4; k++) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await page.goto(`http://localhost:5191/film.html?pbr=1&village=${k}&highway=${k}&path=${k}`);
  await page.waitForFunction(() => !!window.__film, null, { timeout: 180000 });
  const shots = [];
  for (const [kind, spot] of Object.entries(spots))
    for (const [v, a] of Object.entries(views)) shots.push([kind, spot, v, a]);
  for (const [, spot, , a] of shots) await page.evaluate(([s, a]) => window.__film.isoView(60, s, ...a), [spot, a]);
  await page.waitForTimeout(4000);
  // The first shot after loading sometimes shows the previous view: draw the first one again and settle.
  await page.evaluate(([s, a]) => window.__film.isoView(60, s, ...a), [shots[0][1], shots[0][3]]);
  await page.waitForTimeout(2000);
  for (const [kind, spot, v, a] of shots) {
    await page.evaluate(([s, a]) => window.__film.isoView(60, s, ...a), [spot, a]);
    await page.waitForTimeout(1200);
    await page.evaluate(([s, a]) => window.__film.isoView(60, s, ...a), [spot, a]);
    await page.evaluate(([s, a]) => window.__film.isoView(60, s, ...a), [spot, a]);
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${out}/${kind}_${k}_${v}.png` });
  }
  console.log('variant', k);
  await page.close();
}
await browser.close();
