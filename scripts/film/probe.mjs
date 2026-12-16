import { chromium } from 'playwright-core';
const exe = `${process.env.LOCALAPPDATA}\\ms-playwright\\chromium-1243\\chrome-win64\\chrome.exe`;
const b = await chromium.launch({
  executablePath: exe,
  headless: true,
  args: ['--enable-unsafe-webgpu', '--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
});
const p = await b.newPage({ viewport: { width: 640, height: 360 } });
await p.goto('http://localhost:5190/film.html');
await p.waitForFunction(() => !!window.__film, null, { timeout: 180000 });
console.log(JSON.stringify(await p.evaluate(() => window.__film.hills)));
await b.close();
