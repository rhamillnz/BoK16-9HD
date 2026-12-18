// Renders ISOBaK-style camera poses on film.html, with and without ?pbr=1. Usage: node scripts/film/isoshots.mjs (film server on :5191)
import { chromium } from 'playwright-core';
import { mkdirSync } from 'node:fs';
const out = 'shots/pbr/iso';
mkdirSync(out, { recursive: true });
// ISOBaK cameraRig: max zoom 130 @35° fov25, default 40 @35° fov25, full close-up 7.2 @5° fov40 lifted 1.05.
const views = [
  ['high', 35, 130, 25, 0],
  ['mid', 35, 40, 25, 0],
  ['low', 5, 7.2, 40, 1.05],
];
const exe = `${process.env.LOCALAPPDATA}\\ms-playwright\\chromium-1243\\chrome-win64\\chrome.exe`;
const browser = await chromium.launch({
  executablePath: exe,
  headless: true,
  args: ['--enable-unsafe-webgpu', '--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=d3d11', '--mute-audio'],
});
const modes = process.argv.includes('--pbr-only')
  ? [['pbr', '?pbr=1']]
  : [
      ['before', ''],
      ['pbr', '?pbr=1'],
    ];
for (const [tag, query] of modes) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  await page.goto(`http://localhost:5191/film.html${query}`);
  await page.waitForFunction(() => !!window.__film, null, { timeout: 180_000 });
  // Warm up: compile shaders and load textures from every view first.
  for (const spot of ['party', 'start', 'town'])
    for (const v of views)
      await page.evaluate(([s, v]) => window.__film.isoView(60, s, v[1], v[2], v[3], v[4]), [spot, v]);
  await page.waitForTimeout(4000);
  for (const spot of ['party', 'start', 'town'])
    for (const v of views) {
      await page.evaluate(([s, v]) => window.__film.isoView(60, s, v[1], v[2], v[3], v[4]), [spot, v]);
      await page.evaluate(
        () => new Promise((r) => window.requestAnimationFrame(() => window.requestAnimationFrame(r))),
      );
      await page.evaluate(([s, v]) => window.__film.isoView(60, s, v[1], v[2], v[3], v[4]), [spot, v]);
      await page.screenshot({ path: `${out}/${spot}_${v[0]}_${tag}.png` });
      console.log(spot, v[0], tag);
    }
  await page.close();
}
await browser.close();
