import { execSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const ISOBK_DIR = 'C:/ISOBaK';
const OUT_DIR = 'C:/BoK16-9HD/art/creatures/_review';
const PORT = 5199;
const BASE_URL = `http://127.0.0.1:${PORT}`;

const LOCAL_GLBS = {
  'tro.glb': 'C:/BoK16-9HD/art/creatures/_game/tro.glb',
  'gob.glb': 'C:/BoK16-9HD/art/creatures/_game/gob.glb',
  'rus.glb': 'C:/BoK16-9HD/art/creatures/_game/rus.glb',
  'wyv.glb': 'C:/BoK16-9HD/art/creatures/_game/wyv.glb',
};

const TARGET_CREATURES = [
  { code: 'tro', monsters: [48] },
  { code: 'gob', monsters: [53] },
  { code: 'rus', monsters: [56] },
  { code: 'wyv', monsters: [41, 42, 43] },
];

const { chromium } = await import(
  pathToFileURL(path.join(ISOBK_DIR, 'node_modules/playwright-core/index.mjs')).href
);

async function waitForServer(url, timeoutMs = 30000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`Timed out waiting for Vite server at ${url}`);
}

function killProcessTree(proc) {
  if (!proc || proc.pid == null) return;
  try {
    if (process.platform === 'win32') {
      execSync(`taskkill /PID ${proc.pid} /T /F`, { stdio: 'ignore' });
    } else {
      proc.kill('SIGKILL');
    }
  } catch {
    // already exited
  }
}

async function attachRoutesAndErrors(page, swappedHits, errors) {
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text()}`);
  });
  await page.route('**/models/creatures/*.glb*', async (route) => {
    const url = new URL(route.request().url());
    const base = path.basename(url.pathname);
    const localPath = LOCAL_GLBS[base];
    if (localPath && fs.existsSync(localPath)) {
      const body = fs.readFileSync(localPath);
      swappedHits.push(`${base} (${body.length} bytes)`);
      await route.fulfill({
        status: 200,
        contentType: 'model/gltf-binary',
        body,
      });
      return;
    }
    await route.continue();
  });
}

async function testViewer(browser, errors, swappedHits) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await attachRoutesAndErrors(page, swappedHits, errors);

  const viewerFacts = {};
  for (const { code } of TARGET_CREATURES) {
    console.log(`Opening characters.html?model=/models/creatures/${code}.glb...`);
    await page.goto(`${BASE_URL}/characters.html?model=/models/creatures/${code}.glb`, {
      waitUntil: 'domcontentloaded',
    });
    await page.waitForSelector('#stage canvas', { timeout: 30000 });
    await page.waitForFunction(
      (c) => {
        const st = (document.getElementById('status')?.textContent || '').trim();
        const dd = [...document.querySelectorAll('#facts dd')].map((el) => el.textContent || '');
        const hasFile = dd.some((t) => t.includes(`/models/creatures/${c}.glb`));
        const clips = document.querySelectorAll('#clips button').length;
        return !/loading/i.test(st) && st.includes(c) && hasFile && clips >= 7;
      },
      code,
      { timeout: 30000 }
    );
    await page.waitForTimeout(500);
    if (code === 'wyv') {
      await page.evaluate(() => window.__view?.look([0, 0.7, 0], [3.6, 1.8, 3.6]));
      await page.waitForTimeout(200);
    }

    viewerFacts[code] = await page.evaluate(() => {
      const dts = [...document.querySelectorAll('#facts dt')].map((e) => e.textContent);
      const dds = [...document.querySelectorAll('#facts dd')].map((e) => e.textContent);
      return Object.fromEntries(dts.map((k, i) => [k, dds[i]]));
    });

    for (const [clip, sliderFrac, suffix] of [
      ['idle', 0.25, 'viewer_idle'],
      ['attack', 0.50, 'viewer_attack'],
    ]) {
      const clipBtn = page.locator('#clips button').filter({ hasText: new RegExp(`^${clip}$`, 'i') });
      await clipBtn.first().click();
      await page.waitForTimeout(200);
      await page.evaluate((frac) => {
        const slider = document.getElementById('time');
        slider.value = String(frac);
        slider.dispatchEvent(new Event('input', { bubbles: true }));
      }, sliderFrac);
      await page.waitForTimeout(450);
      const outPath = path.join(OUT_DIR, `ingame_${code}_${suffix}.png`);
      await page.screenshot({ path: outPath });
      console.log(`Saved ${outPath}`);
    }
  }
  await page.close();
  return viewerFacts;
}

async function createCombatPage(browser, swappedHits, errors) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await page.addInitScript(() => {
    localStorage.setItem('bok.introSeen', '1');
    sessionStorage.setItem('bok.skipMenu', '1');
  });
  await attachRoutesAndErrors(page, swappedHits, errors);
  return page;
}

async function discoverFightSpecs(combatPage) {
  await combatPage.goto(`${BASE_URL}/game.html?cam=iso&zone=1&post=low`, { waitUntil: 'domcontentloaded' });
  await combatPage.waitForFunction(() => Boolean(window.__isoDebug && window.__isoProbe), null, { timeout: 60000 });

  const info = await combatPage.evaluate(() => {
    const fights = window.__isoProbe.fights();
    const defs = window.__isoProbe.combatDefs();
    const names = window.__isoProbe.monsterNames();
    return { fights, defs, names };
  });

  const picks = {};
  const z1TableSet = new Set(info.fights.map((f) => f.table));
  for (const { code, monsters } of TARGET_CREATURES) {
    // 1. Prefer a Zone 1 placed fight if present (matched by tableIndex first)
    let chosen = null;
    const z1Hit = info.fights.find((f) => f.monsters.some((m) => monsters.includes(m)));
    if (z1Hit) {
      chosen = { spec: z1Hit.table, source: 'zone1_table', monsters: z1Hit.monsters };
    } else {
      // 2. Pick a raw DEF_COMB entry whose index won't collide with Zone 1 tableIndex or combats[idx]
      const cands = info.defs.filter(
        (d) =>
          d.i >= info.fights.length &&
          !z1TableSet.has(d.i) &&
          d.monsters.some((m) => monsters.includes(m))
      );
      if (cands.length > 0) {
        // Prefer purely matching monsters or smallest group >= 1 so scene stays clean
        cands.sort((a, b) => {
          const aPure = a.monsters.every((m) => monsters.includes(m)) ? 0 : 1;
          const bPure = b.monsters.every((m) => monsters.includes(m)) ? 0 : 1;
          if (aPure !== bPure) return aPure - bPure;
          return a.monsters.length - b.monsters.length;
        });
        chosen = { spec: cands[0].i, source: 'combatDef', monsters: cands[0].monsters };
      }
    }
    if (!chosen) {
      throw new Error(`No fight definition found for creature ${code} (monsters=${monsters.join(',')})`);
    }
    chosen.monsterLabels = chosen.monsters.map((m) => `${m}:${info.names[m] ?? '?'}`);
    picks[code] = chosen;
    console.log(`Picked fight for ${code}: spec=${chosen.spec} (${chosen.source}) -> [${chosen.monsterLabels.join(', ')}]`);
  }
  return picks;
}

async function testCombatFights(browser, picks, errors, swappedHits) {
  for (const { code } of TARGET_CREATURES) {
    const { spec } = picks[code];
    const combatPage = await createCombatPage(browser, swappedHits, errors);
    const markIdx = swappedHits.length;

    console.log(`Starting live fight for ${code} (?zone=1&post=low&fight=${spec})...`);
    await combatPage.goto(`${BASE_URL}/game.html?cam=iso&zone=1&post=low&fight=${spec}`, {
      waitUntil: 'domcontentloaded',
      timeout: 60000,
    });
    await combatPage.waitForFunction(
      () => Boolean(window.__isoDebug && window.__isoDebug.status().combatActive),
      null,
      { timeout: 60000 }
    );

    // Wait briefly for GLB swap and initial combat grid settle
    const glbStart = Date.now();
    while (
      !swappedHits.slice(markIdx).some((s) => s.startsWith(`${code}.glb`)) &&
      Date.now() - glbStart < 20000
    ) {
      await combatPage.waitForTimeout(250);
    }
    await combatPage.waitForTimeout(1500);

    const fightSwaps = swappedHits.slice(markIdx);
    const idleOut = path.join(OUT_DIR, `ingame_${code}_fight_idle.png`);
    await combatPage.screenshot({ path: idleOut, timeout: 90000 });
    console.log(`Saved ${idleOut} (swaps: ${fightSwaps.join(', ')})`);

    // Send the 3 party members into Defend so enemy turn triggers immediately, then capture attack
    for (let step = 0; step < 3; step++) {
      await combatPage.keyboard.press('KeyD');
      await combatPage.waitForTimeout(200);
    }
    await combatPage.waitForTimeout(400);
    const atkOut = path.join(OUT_DIR, `ingame_${code}_fight_attack.png`);
    await combatPage.screenshot({ path: atkOut, timeout: 90000 });
    console.log(`Saved ${atkOut}`);
    await combatPage.close();
  }
}

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const viteJs = path.join(ISOBK_DIR, 'node_modules/vite/bin/vite.js');
  const viteProc = spawn(
    process.execPath,
    [viteJs, '--port', String(PORT), '--strictPort', '--host', '127.0.0.1'],
    { cwd: ISOBK_DIR, stdio: ['ignore', 'pipe', 'pipe'] }
  );

  let browser;
  const errors = [];
  const swappedHits = [];
  try {
    await waitForServer(`${BASE_URL}/characters.html`, 30000);
    console.log(`Temporary Vite server ready on ${BASE_URL}`);

    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM || undefined,
      headless: true,
      args: [
        '--mute-audio',
        '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader',
        '--ignore-gpu-blocklist',
        '--no-sandbox',
      ],
    });

    const viewerFacts = await testViewer(browser, errors, swappedHits);
    const discoverPage = await createCombatPage(browser, swappedHits, errors);
    const picks = await discoverFightSpecs(discoverPage);
    await discoverPage.close();
    await testCombatFights(browser, picks, errors, swappedHits);

    console.log('\n=== SUMMARY ===');
    console.log('VIEWER_FACTS:', JSON.stringify(viewerFacts, null, 2));
    console.log('FIGHT_PICKS:', JSON.stringify(picks, null, 2));
    console.log('SWAPPED_GLB_HITS:', [...new Set(swappedHits)]);
    console.log('ERRORS_COUNT:', errors.length);
    for (const err of errors) console.log('ERROR:', err);
  } finally {
    if (browser) await browser.close().catch(() => {});
    killProcessTree(viteProc);
  }
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
