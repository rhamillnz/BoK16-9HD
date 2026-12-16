// Records the flyover film (film.html) frame by frame on the real GPU and encodes it with ffmpeg.
//
//   node scripts/film/record.mjs stills [t1 t2 ...]        PNG stills to shots/film/stills/
//   node scripts/film/record.mjs film [--from 0 --to 70]   the MP4 at shots/film/road-to-town.mp4
//
// Options: --url (default http://localhost:5190/film.html), --width 2560 --height 1440, --samples 4 (motion-blur
// sub-frames), --shutter 0.8 (frames the shutter stays open), --song 2 (music/bakNN.ogg from the GOG install).
// Frames go to ffmpeg in segments of --segment seconds, so a crash only loses the segment in progress.
import { chromium } from 'playwright-core';
import { spawn, execFileSync } from 'node:child_process';
import { mkdirSync, writeFileSync, existsSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';

const args = process.argv.slice(2);
const mode = args[0] ?? 'stills';
const opt = (k, d) => {
  const i = args.indexOf(`--${k}`);
  return i >= 0 ? args[i + 1] : d;
};
const url = opt('url', 'http://localhost:5190/film.html');
const width = Number(opt('width', 2560));
const height = Number(opt('height', 1440));
const samples = Number(opt('samples', 4));
const shutter = Number(opt('shutter', 0.8));
const song = Number(opt('song', 2));
const segment = Number(opt('segment', 10));
const BAK = process.env.BAK_DIR ?? 'C:/Program Files (x86)/GOG Galaxy/Games/Betrayal at Krondor';
const outDir = 'shots/film';
mkdirSync(`${outDir}/stills`, { recursive: true });
mkdirSync(`${outDir}/segments`, { recursive: true });

const exe =
  process.env.CHROMIUM ?? `${process.env.LOCALAPPDATA}\\ms-playwright\\chromium-1243\\chrome-win64\\chrome.exe`;
const browser = await chromium.launch({
  executablePath: exe,
  headless: true,
  args: ['--enable-unsafe-webgpu', '--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
});
const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
const logs = [];
page.on('console', (m) => logs.push(`${m.type()}: ${m.text()}`));
page.on('pageerror', (e) => logs.push(`pageerror: ${e.message}`));
await page.goto(url);
try {
  await page.waitForFunction(() => !!window.__film, null, { timeout: 180_000 });
} catch (e) {
  console.error(logs.slice(-30).join('\n'));
  throw e;
}
const info = await page.evaluate(() => ({
  length: window.__film.length,
  fps: window.__film.fps,
  route: window.__film.route,
}));
console.log('film', JSON.stringify(info));

// Shaders compile on first use: draw a spread of frames first so the first recorded ones are not stalled.
const warm = async () => {
  for (let t = 0; t < info.length; t += 5) await page.evaluate((t) => window.__film.render(t), t);
  await page.waitForTimeout(3000);
};

const shotFrame = async (t, file) => {
  await page.evaluate(([t, s, sh]) => window.__film.renderBlurred(t, s, sh), [t, samples, shutter]);
  return page.locator('#out').screenshot({ path: file, type: 'png' });
};

if (mode === 'stills') {
  await warm();
  const times = args
    .slice(1)
    .filter((a) => /^\d+(\.\d+)?$/.test(a))
    .map(Number);
  const list = times.length ? times : [0, 3, 8, 14, 20, 26, 32, 38, 44, 50, 54, 58, 63, 69.9];
  for (const t of list) {
    const file = `${outDir}/stills/t${String(t.toFixed(1)).padStart(5, '0')}.png`;
    await shotFrame(t, file);
    console.log('still', file);
  }
} else if (mode === 'film') {
  const from = Number(opt('from', 0));
  const to = Number(opt('to', info.length));
  await warm();
  const total = Math.round((to - from) * info.fps);
  const started = Date.now();
  for (let first = 0; first < total; first += segment * info.fps) {
    const last = Math.min(total, first + segment * info.fps);
    const file = `${outDir}/segments/seg_${String(Math.round(from * info.fps) + first).padStart(5, '0')}.mp4`;
    if (existsSync(file) && statSync(file).size > 0 && !args.includes('--redo')) {
      console.log('skip', file);
      continue;
    }
    const ff = spawn(
      'ffmpeg',
      [
        '-y',
        '-v',
        'error',
        '-f',
        'image2pipe',
        '-framerate',
        String(info.fps),
        '-c:v',
        'png',
        '-i',
        '-',
        '-c:v',
        'h264_nvenc',
        '-preset',
        'p7',
        '-tune',
        'hq',
        '-rc',
        'vbr',
        '-cq',
        '16',
        '-b:v',
        '0',
        '-profile:v',
        'high',
        '-pix_fmt',
        'yuv420p',
        file,
      ],
      { stdio: ['pipe', 'inherit', 'inherit'] },
    );
    const done = new Promise((res, rej) => ff.on('close', (c) => (c === 0 ? res() : rej(new Error(`ffmpeg ${c}`)))));
    for (let i = first; i < last; i++) {
      const t = from + i / info.fps;
      await page.evaluate(([t, s, sh]) => window.__film.renderBlurred(t, s, sh), [t, samples, shutter]);
      const png = await page.locator('#out').screenshot({ type: 'png' });
      if (!ff.stdin.write(png)) await new Promise((r) => ff.stdin.once('drain', r));
      if (i % 60 === 0) {
        const el = (Date.now() - started) / 1000;
        console.log(`frame ${i}/${total}  t=${t.toFixed(2)}  ${(el / 60).toFixed(1)} min elapsed`);
      }
    }
    ff.stdin.end();
    await done;
    console.log('segment', file);
  }
  // Join the segments, add the music with fades.
  const segs = readdirSync(`${outDir}/segments`)
    .filter((f) => f.endsWith('.mp4'))
    .sort();
  writeFileSync(`${outDir}/segments/list.txt`, segs.map((f) => `file '${f}'`).join('\n'));
  const joined = `${outDir}/video-only.mp4`;
  execFileSync(
    'ffmpeg',
    ['-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', `${outDir}/segments/list.txt`, '-c', 'copy', joined],
    { stdio: 'inherit' },
  );
  const music = path.join(BAK, 'music', `bak${String(song).padStart(2, '0')}.ogg`);
  const len = info.length;
  execFileSync(
    'ffmpeg',
    [
      '-y',
      '-v',
      'error',
      '-i',
      joined,
      '-i',
      music,
      '-filter_complex',
      `[1:a]atrim=0:${len},afade=t=in:st=0:d=2,afade=t=out:st=${len - 4}:d=4,volume=0.9[a]`,
      '-map',
      '0:v',
      '-map',
      '[a]',
      '-c:v',
      'copy',
      '-c:a',
      'aac',
      '-b:a',
      '192k',
      '-shortest',
      '-movflags',
      '+faststart',
      `${outDir}/road-to-town.mp4`,
    ],
    { stdio: 'inherit' },
  );
  console.log('film', `${outDir}/road-to-town.mp4`);
}
const errors = logs.filter((l) => /error|warn/i.test(l));
if (errors.length) console.log('page log (errors/warnings):\n' + errors.slice(-20).join('\n'));
await browser.close();
