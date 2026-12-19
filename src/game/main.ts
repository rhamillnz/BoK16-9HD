import { makeDialogEnv } from './dialogEnv';
import * as THREE from 'three/webgpu';
import { SpellFx } from '../render/spellFx';
import { spellLook } from '../render/spellLooks';
import { createStage } from '../render/stage';
import { FlyCamera } from '../render/flyCamera';
import { createSky, DOME_RADIUS } from '../render/sky';
import { PartyController, NO_INPUT, WORLD_SCALE } from '../world/partyController';
import { DEBUG_TIME_STEP, GameClock } from './clock';
import { ResourceArchive } from '../formats/archive';
import { parseFNT } from '../formats/fnt';
import { parseFMapTowns, parseFMapXY, generateZoneNames } from '../formats/fullMap';
import { parseBMX } from '../formats/bmx';
import { parsePalette } from '../formats/palette';
import { parseGam } from '../formats/gam';
import { parseObjInfo } from '../formats/objinfo';
import { loadItemIcons } from '../data/itemIcons';
import {
  EncounterDriver,
  dialogFileName,
  encounterResourceNames,
  loadEncounterRunner,
  prefetchResources,
} from './encounterDriver';
import { mountHud } from '../ui/hud';
import { SONG_TITLE, songFromSoundIndex, SOUND_INDEX_BASE } from '../audio/songs';
import { installSfx } from '../audio/sfxWiring';
import { portraitCanvases } from '../ui/partyBar';
import { speakerPortraitLoader } from '../ui/speakerPortraits';
import { actorCharacter, loadPartyPortraits, withPartyHeads } from '../ui/partyPortraits';
import { clothingColors } from './npcLook';
import { roadEdgePoints } from '../render/grassGround';
import { Weather } from '../render/weather';
import { updateFigureFill } from '../render/fighterModels';
import { skyLight } from '../render/skyUniforms';
import { parseWeatherParam, WEATHER_KINDS, type WeatherKind } from '../render/weatherPlan';
import { TICKS_PER_DAY, hourOfDay } from './state';
import { isUndergroundZone } from '../world/underground';
import { NpcFigures } from '../render/npcFigures';
import { EnemyFigures } from '../render/enemyFigures';
import { BagFigures } from '../render/bagFigures';
import { loadChapterStart } from '../world/zone';
import { warnIfOffMap } from './chapterStartCheck';
import { CELL_SIZE, TILE_SIZE } from '../formats/world';
import { loadZoneMap } from '../formats/zoneMap';
import { ZoneHost } from './zoneHost';
import { CombatEncounters } from './combatEncounter';
import { scriptedState } from './dialogState';
import { hideInstancesWhere } from '../render/hideInstances';
import { loadCombatSupport } from './combatController';
import { EncounterType } from '../formats/encounters';
import { giveItem, partyFromSave } from './party';
import { resolveDialogOutcome } from './dialogOutcome';
import {
  entryPointForZone,
  parseTeleports,
  planTransition,
  type Destination,
  type ZoneTransition,
} from './transitions';
import {
  QUERY_YES,
  applySetFlag,
  runDialogSession,
  type DialogSession,
  type DialogStore,
  type ShowDialog,
} from './encounterRunner';
import { ActionType } from '../formats/ddx';
import { AFTER_NAGO_KEY, NAGO_COMBAT, postCombatFlags } from './postCombat';
import { HotspotAction, gdsLetter, type TownEntry } from '../formats/gds';
import { createTownHost, townExit } from './townHost';
import type { PlacedEncounter } from '../world/encounters';
import type { WorldState } from './state';
import { installSaveControls } from './saveControls';
import { createInnHost } from './inn';
import { findShop, parseShopContainers } from '../formats/gdsContainers';
import { ruleFor } from './dialogEffects';
import { applyTimeReport } from './rest';
import { createNotice } from '../ui/notice';
import { installMapExtras } from './mapControls';
import { followRoad, onRoadCentre } from '../world/followRoad';
import { roadMask } from '../render/grassGround';
import { installCamp } from './campControls';
import { installChestAmbushes } from './ambushes';
import { installContainers } from './containerControls';
import { townStashSource } from './containers';
import { parseSaveZoneContainers } from '../formats/containers';
import { installItemControls } from './itemControls';
import { installTempleControls } from './templeControls';
import { installCast } from './castControls';
import { parseSpells } from '../formats/spells';
import { createShops } from './shopControls';
import { installChapters, loadDialogStore } from './chapterControls';
import { LAST_CHAPTER } from './chapters';
import { installJournal } from './journalControls';
import { addNote } from './journal';
import { TextVariables } from './textVariables';
import { senseNearby } from './senseSpells';
import { installPerf } from '../render/perf';
import { installBookPlayer } from './bookControls';
import { cutsceneMusic, installCutscenes } from './cutsceneControls';
import { overheadPolygons } from '../world/overheadMap';
import { installUnderground } from './undergroundMode';
import { pointInPolygon } from '../world/collision';
import { currentLight, spellActive, staticSpellActive } from './spells';
import { installMainMenu } from './mainMenuControls';
import { installGraphics } from './graphicsControls';
import { installMusic } from './musicControls';
import { loadTitleArt } from './titleArt';
import { ensureGameData } from '../ui/dataPicker';
import { GameDataError, installBootScreen } from '../ui/bootScreen';
import { drawTitleScreen, layoutTitle } from '../ui/titleScreen';
import { loadTownViews } from '../ui/loadingArt';
import { installInput } from './inputControls';
import { loadZone } from '../world/zone';
import type { JumpMapScreen } from '../ui/jumpMapScreen';

const stageEl = document.getElementById('stage')!;
const hud = document.getElementById('hud')!;
const boot = installBootScreen(); // loading and error screens
// The loading screen shows the upscaled town views (when this machine has them) with the title logo over them.
const townViews: HTMLImageElement[] = [];
void loadTownViews(townViews);
const loading: { logo?: CanvasImageSource } = {};
boot.slideshow(townViews, () => loading.logo);
boot.loading('Starting graphics…');

const { renderer, camera, backend } = await createStage(stageEl);
boot.backend(backend);
const scene = new THREE.Scene();
const sky = createSky(scene);

// World units: 1 unit = 100 game units.
camera.near = 0.1;
camera.far = DOME_RADIUS * 4;
camera.updateProjectionMatrix();

// Original game data, served by the dev server from the local install (see vite.config.ts).
await ensureGameData(); // standalone build: folder picker + OPFS cache
boot.loading('Loading game data…', 0.2);
const [rmf, data] = await Promise.all([fetch('/bak/KRONDOR.RMF'), fetch('/bak/KRONDOR.001')]);
if (!rmf.ok || !data.ok) throw new GameDataError(rmf.ok ? 'KRONDOR.001' : 'KRONDOR.RMF', (rmf.ok ? data : rmf).status);
const archive = new ResourceArchive(new Uint8Array(await rmf.arrayBuffer()), new Uint8Array(await data.arrayBuffer()));
// Debug: ?zone=N starts in zone N at the centre of its first tile; ?x=&y=&h= (BaK units,
// 8-bit heading) override the start position.
const q = new URLSearchParams(location.search);
const num = (k: string, d: number) => (q.has(k) ? Number(q.get(k)) : d);
// ?chapter=N loads that chapter's start up front, so the party spawns at the real start position and no
// teleport races the scene load; the chapter transition (flags, items, start script) runs once the game is wired.
const debugChapter = Math.min(LAST_CHAPTER, Math.max(1, Math.trunc(num('chapter', 1)) || 1));
const chapterStart = {
  ...loadChapterStart(archive, debugChapter),
  timeElapsed: loadChapterStart(archive, 1).timeElapsed,
};
const startZone = num('zone', chapterStart.zone);
// The title screen's art behind the loading bar while the world is built.
const titleArt = loadTitleArt(archive);
// The party's own portraits (public/portraits/) stand in for the original's heads and dialogue busts.
const ownPortraits = await loadPartyPortraits();
titleArt.heads = withPartyHeads(titleArt.heads, ownPortraits.heads);
loading.logo = titleArt.logo;
try {
  const titleFont = parseFNT(archive.get('GAME.FNT'));
  boot.backdrop((ctx, width, height) => {
    const layout = layoutTitle(width, height);
    drawTitleScreen(ctx, titleFont, titleArt, layout, 10, width, height);
    return layout.menuTop / height;
  });
} catch (err) {
  console.warn('Loading screen art unavailable:', err);
}
boot.loading('Building the world…', 0.5);
await boot.painted(); // building the zone holds the page up, so get the art on screen first
const zoneHost = await ZoneHost.create(scene, archive, startZone);
// Graphics quality: P cycles low/medium/high (post-processing, shadows, grass). Set up before anything can
// change zone (a ?chapter= start in another zone travels while the rest of the game is still being wired).
const { post, applyGraphics } = installGraphics({
  renderer,
  scene,
  camera,
  setShadows: (on) => sky.setShadows(on),
  setGrass: (q) => zoneHost.current.grass.setQuality(q),
});
const [firstTileX, firstTileY] = zoneHost.current.data.tiles[0] ?? [0, 0];
const entry =
  startZone === chapterStart.zone || !archive.has('TELEPORT.DAT')
    ? undefined
    : entryPointForZone(startZone, parseTeleports(archive.get('TELEPORT.DAT')));
const start =
  startZone === chapterStart.zone
    ? chapterStart
    : entry
      ? { ...chapterStart, zone: startZone, x: entry.x, y: entry.y, heading: entry.heading }
      : { ...chapterStart, zone: startZone, x: (firstTileX + 0.5) * TILE_SIZE, y: (firstTileY + 0.5) * TILE_SIZE };

// Game clock: the world state starts at the chapter's CHAP time; [ and ] step it by 30 minutes.
const startup = await fetch('/bak/STARTUP.GAM');
if (!startup.ok) throw new GameDataError('STARTUP.GAM', startup.status);
const save = parseGam(new Uint8Array(await startup.arrayBuffer()));
const clock = GameClock.forChapter(save, 1, start.timeElapsed);
sky.update(clock.minutes);
window.addEventListener('keydown', (e) => {
  if (e.code !== 'BracketLeft' && e.code !== 'BracketRight') return;
  clock.shift(e.code === 'BracketLeft' ? -DEBUG_TIME_STEP : DEBUG_TIME_STEP);
  sky.update(clock.minutes);
});

// Party controller drives the camera; F toggles the debug fly camera.
const party = new PartyController(num('x', start.x), num('y', start.y), num('h', start.heading), zoneHost.getHeight);
party.polygons = zoneHost.current.scene.collision;
const tickPerf = installPerf(renderer, scene);

// Weather: a seeded schedule per zone and time (mostly clear); ?weather=rain|drizzle|mist|clear or F8 forces one.
const weather = new Weather(scene);
weather.force(parseWeatherParam(new URLSearchParams(location.search).get('weather')));
window.addEventListener('keydown', (e) => {
  if (e.code !== 'F8' || e.repeat) return;
  e.preventDefault();
  const order: (WeatherKind | undefined)[] = [undefined, ...WEATHER_KINDS];
  weather.force(order[(order.indexOf(weather.forcedKind) + 1) % order.length]);
});
const updateUnderground = installUnderground(sky, party);
const fly = new FlyCamera(camera, renderer.domElement);
fly.speed = 20; // world units per second
let flyMode = false;
// Rebindable keys, gamepad, mouse-look, field of view and UI scale (Options in the main menu).
/** The map screen is open: the party may still walk (manual p. 20), but the map owns its keys. */
const mapOpen = () => screens.openScreen === 'map';
/** A screen that stops the party walking (anything but the map). */
const worldBlocked = () => screens.blocking && !mapOpen();
const partyKeys = installInput({
  party,
  camera,
  canvas: renderer.domElement,
  blocking: () => screens.blocking,
  combatActive: () => combat.active,
  flyMode: () => flyMode,
});
party.applyToCamera(camera);
window.addEventListener('keydown', (e) => {
  if (e.code !== 'KeyF' || e.repeat || mapOpen()) return;
  flyMode = !flyMode;
  fly.enabled = flyMode;
  if (flyMode) {
    fly.setHeading(camera.rotation.y);
  } else {
    document.exitPointerLock();
  }
  partyKeys.clear();
});

// Testing aid: G toggles 10x walking speed (`?speed=N` starts with N).
const SPRINT = 10;
party.sprint = Math.max(1, num('speed', 1)) || 1;
/** Brief messages near the top of the screen (one element, shared). */
const notify = createNotice();
// Follow Road (H): walking forward keeps the party on the road and stops it at forks (manual p. 16).
let followingRoad = false;
/** Distance the party may still walk after picking a branch at a fork before it stops at forks again. */
let committedToBranch = 0;
let roadNoticeShown = '';
window.addEventListener('keydown', (e) => {
  if (e.code !== 'KeyH' || e.repeat || screens.blocking || combat.active || flyMode) return;
  if (followingRoad) {
    followingRoad = false;
    notify('Follow Road off.');
    return;
  }
  const mask = roadMask(zoneHost.current.data);
  if (!onRoadCentre(mask, party.x, party.y, party.heading)) {
    notify('Stand in the middle of a road to follow it.');
    return;
  }
  followingRoad = true;
  committedToBranch = 0;
  notify('Follow Road on: hold forward to follow it (H to stop).');
});
window.addEventListener('keydown', (e) => {
  if (e.code !== 'KeyG' || e.repeat || screens.blocking || combat.active) return;
  party.sprint = party.sprint > 1 ? 1 : SPRINT;
});

const originalSpeakerPortrait = speakerPortraitLoader(archive);
// HUD screens: I inventory, C character sheet, Esc closes; movement is ignored while one is open.
const screens = mountHud(document.body, {
  font: parseFNT(archive.get('GAME.FNT')),
  save,
  items: parseObjInfo(archive.get('OBJINFO.DAT')).items,
  icons: loadItemIcons(archive),
  portraits: withPartyHeads(
    portraitCanvases(parseBMX(archive.get('HEADS.BMX')), parsePalette(archive.get('OPTIONS.PAL'))),
    ownPortraits.heads,
  ),
  speakerPortrait: (actor) => ownPortraits.talk[actorCharacter(actor) ?? -1] ?? originalSpeakerPortrait(actor),
});

screens.setMap(
  loadZoneMap(archive, start.zone, zoneHost.current.data.tiles),
  start.zone,
  overheadPolygons(zoneHost.current.data),
); // Tab: map screen + compass
// The map's roads, explored dungeon cells and the full kingdom map (manual pp. 20, 21).
const mapExtras = installMapExtras({ archive, setExtras: (e) => screens.setMapExtras(e) });
mapExtras.zoneChanged(start.zone, zoneHost.current.data);

// Jump map screen (F7): debug tool to teleport to any zone/tile
const jumpMapScreen = screens.screenHandler<JumpMapScreen>('jumpmap');
let zoneNamesCache: string[] | undefined;
jumpMapScreen.setCallbacks(
  async (zone: number) => {
    const zoneData = loadZone(archive, zone);
    return { map: loadZoneMap(archive, zone, zoneData.tiles), tiles: zoneData.tiles };
  },
  (d: Destination) => void travelTo(d),
  async () => {
    if (!zoneNamesCache) {
      const towns = parseFMapTowns(archive.get('FMAP_TWN.DAT'));
      const zones = parseFMapXY(archive.get('FMAP_XY.DAT'));
      zoneNamesCache = generateZoneNames(towns, zones);
    }
    return zoneNamesCache;
  },
);

// Zone music and fight music, weather ambience; M mutes both.
const { music, ambience, zoneMusic, updateCombatMusic } = installMusic(start.zone);
installSfx({ onSong: (song) => void music.play(song, true).catch((err) => console.warn('Song unavailable:', err)) }); // sound effects from frp.sx; other modules play through src/audio/sfxBus.ts
installJournal({ hud: screens, zone: () => zoneHost.current.zone }); // J: dialogue lines seen

let prevX = party.x;
let prevY = party.y;

// Encounters: dialogue and other triggers fire as the party walks into their rectangles.
// A finished dialogue applies its actions to the world and party, and may send the party elsewhere.
const objectItems = parseObjInfo(archive.get('OBJINFO.DAT')).items;
let partyState = partyFromSave(save);
let teleports: Destination[] = [];
let travelling = false;

const showView: ShowDialog = (view, done) =>
  screens.showDialog(
    { ...view.snippet, speaker: view.speaker },
    view.options.map((o) => o.label),
    (r) => r.kind !== 'none' && done(r),
  );

// A finished dialogue (from the world or a town scene): apply its effects and move the party if it asks.
const applyDialog = (session: DialogSession, transition: ZoneTransition | undefined, cancelled: boolean) => {
  const out = resolveDialogOutcome({
    session,
    transition,
    cancelled,
    teleports,
    items: objectItems,
    party: partyState,
    world: encounters.runner.world,
  });
  partyState = out.party;
  clock.state = out.world;
  encounters.runner.setWorld(out.world);
  screens.setParty(partyState);
  if (out.ticksElapsed > 0) sky.update(clock.minutes);
  if (out.unhandled.length)
    console.log(
      'dialogue actions with no effect yet:',
      out.unhandled.map((a) => a.name ?? a.type),
    );
  if (out.warnings.length) console.warn(out.warnings);
  if (out.destination) {
    town.dismiss();
    void travelTo(out.destination);
  }
  void chapters.afterDialog();
};

// Shops: buy, sell and haggle at shop hotspots of town scenes.
const shops = createShops({
  items: objectItems,
  scrollValues: parseObjInfo(archive.get('OBJINFO.DAT')).scrollValues,
  saveBytes: save.bytes,
  hud: screens,
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  getWorld: () => clock.state,
  zone: () => zoneHost.current.zone,
  playDialog: (key, done) => town.playDialog(key, done),
  chapter: () => start.chapter,
  playSong: (song) => {
    const tune = cutsceneMusic(music);
    tune.change(SOUND_INDEX_BASE + song - 1);
    return () => tune.restore();
  },
});

// Inns: the innkeeper's offer, then nights of rest (see docs/formats/inns.md).
const gdsContainers = parseShopContainers(save.bytes);
const inns = createInnHost({
  stats: (ref) => findShop(gdsContainers, ref)?.stats,
  chapter: () => start.chapter,
  world: () => clock.state,
  setWorld: (w) => {
    clock.state = w;
    encounters.runner.setWorld(w);
    sky.update(clock.minutes);
  },
  party: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  playDialog: (key, done) => town.playDialog(key, done),
  itemRule: (i) => ruleFor(objectItems, i),
  notify,
});

// Town and temple scenes: a 2D screen on the HUD whose hotspots open dialogues.
const town = createTownHost({
  shop: (ref) => shops.open(ref),
  fetch: (names) => prefetchResources(archive, names),
  hud: screens,
  get chapter() {
    return start.chapter;
  },
  world: () => clock.state,
  playDialog: (key, done) => {
    encounters.runner.setWorld(clock.state);
    const session = encounters.runner.startDialog(key);
    runDialogSession(session, showView, (cancelled) => {
      encounters.runner.finish(session);
      applyDialog(session, undefined, cancelled);
      done({ cancelled, endState: session.endOfDialogState, choice: session.lastChoice });
    });
  },
  inn: (ref) => inns.enter(ref),
  // Towns, temples, taverns and shops play the song their scene names (KRONDOR, TEMPLE, MDHAPPY, ...).
  song: (index) => {
    const song = songFromSoundIndex(index);
    if (song !== null) void music.play(song).catch((err) => console.warn('Music unavailable:', err));
  },
  closed: () => zoneMusic(zoneHost.current.zone),
  text: async (key) => {
    const raw = (await loadStore()).byKey(key)?.snippet.text;
    return raw && new TextVariables({ party: partyState, chapter: clock.state.chapter }).substitute(raw);
  },
});

// Entering a town: the party stands at the entry's exit position outside the door, then the scene opens.
const enterTown = async (e: PlacedEncounter, t: TownEntry) => {
  await town.enter(t.ref, t.exitDialog);
  if (!town.active) return;
  const exit = townExit(t, e.tileX, e.tileY);
  party.setPosition(exit.x, exit.y, exit.heading);
  prevX = exit.x;
  prevY = exit.y;
  encounters.runner.enterAt(exit.x, exit.y);
};

const spellDefs = archive.has('SPELLS.DAT') ? parseSpells(archive.get('SPELLS.DAT')) : [];

// Combat encounters: a fight on the combat grid, then wounds applied and the encounter marked done (or a retreat).
/** The dialogue files, read once when first needed (chapter scripts, flag-only snippets). */
let dialogStore: Promise<DialogStore> | undefined;
const loadStore = (): Promise<DialogStore> =>
  (dialogStore ??= prefetchResources(
    archive,
    Array.from({ length: 32 }, (_, n) => dialogFileName(n)),
  ).then(loadDialogStore));
/** Text variables for a combat's scouting or entry dialogue (the monster's name). */
let combatText: { monsterName?: string } = {};
const combatSupport = await loadCombatSupport(archive, save.bytes);
const combat = new CombatEncounters({
  scene,
  camera,
  canvas: renderer.domElement,
  getHeight: zoneHost.getHeight,
  blocked: (x, y) =>
    zoneHost.current.scene.collision.some(
      (p) => x >= p.minX && x <= p.maxX && y >= p.minY && y <= p.maxY && pointInPolygon(p, x, y),
    ),
  surface: zoneHost.surfaceHeight,
  hideProps: (area) => hideInstancesWhere(zoneHost.current.scene.group, area),
  support: combatSupport,
  items: objectItems,
  spells: spellDefs,
  position: () => ({ x: party.x, y: party.y, heading: party.heading8 }),
  placeParty: (x, y, h) => {
    party.setPosition(x, y, h);
    prevX = x;
    prevY = y;
    encounters.runner.enterAt(x, y);
  },
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  markDone: (e) => {
    encounters.runner.setWorld(clock.state);
    encounters.runner.complete(e);
    clock.state = encounters.runner.world;
  },
  now: () => clock.state.ticks,
  dragonsBreath: () => spellActive(cast.lights, 0, clock.state.ticks),
  searchBodies: (items) => containers.searchBodies(items),
  afterWin: (combatIndex) => {
    clock.state = postCombatFlags(clock.state, combatIndex);
    if (combatIndex === NAGO_COMBAT)
      void loadStore().then((store) => {
        for (const a of store.byKey(AFTER_NAGO_KEY)?.snippet.actions ?? [])
          if (a.type === ActionType.SetFlag) clock.state = applySetFlag(clock.state, a);
        encounters.runner.setWorld(clock.state);
      });
    encounters.runner.setWorld(clock.state);
  },
  playDialog: (key, text) =>
    new Promise<void>((done) => {
      scriptedState.context = text.context;
      combatText = { monsterName: text.monster };
      encounters.runner.setWorld(clock.state);
      const session = encounters.runner.startDialog(key);
      runDialogSession(session, showView, (cancelled) => {
        encounters.runner.finish(session);
        applyDialog(session, undefined, cancelled);
        combatText = {};
        scriptedState.context = 0;
        done();
      });
    }),
});

const makeEncounters = async (zoneNumber: number, tiles: readonly (readonly [number, number])[], world: WorldState) => {
  // Tiles without encounters have no T*.DAT at all: only ask for the ones the archive holds (no 404s).
  const names = encounterResourceNames(zoneNumber, tiles).filter((n) => !/^T\d+\.DAT$/.test(n) || archive.has(n));
  const read = await prefetchResources(archive, names);
  const table = read('TELEPORT.DAT');
  teleports = table ? parseTeleports(table) : [];
  return new EncounterDriver(
    loadEncounterRunner({
      read,
      zone: zoneNumber,
      tiles,
      chapter: start.chapter,
      world,
      env: makeDialogEnv({
        getParty: () => partyState,
        zone: zoneNumber,
        chapter: start.chapter,
        extras: () => ({ ...shops.textExtras(), ...combatText }),
        castSpell: (n) => staticSpellActive(cast.lights, n, clock.state.ticks),
      }),
    }),
    showView,
    {
      other: (e) => {
        if (e.encounter.record.typeId === EncounterType.Combat) void combat.start(e.encounter);
        else console.log('encounter (not run yet):', e.encounter.record.action, e.encounter.record);
      },
      zone: (e) => void travelTo(e.transition),
      town: (e) => void enterTown(e.encounter, e.town),
      blocked: () => party.setPosition(prevX, prevY),
      // Whoever speaks at this encounter walks over to the party, however far along the trigger line it crossed.
      started: (ev) => npcFigures.approach(ev.encounter, party.x, party.y, party.heading8),
      finished: (ev, cancelled) => {
        applyDialog(ev.session, ev.transition, cancelled);
        if (!ev.town) return;
        if (!cancelled && ev.session.lastChoice === QUERY_YES) void enterTown(ev.encounter, ev.town);
        else party.setPosition(prevX, prevY);
      },
    },
  );
};

// Zone transitions and teleports: reload the zone scene when the zone changes, then place the party.
async function travelTo(d: Destination): Promise<void> {
  if (travelling) return;
  travelling = true;
  try {
    const plan = planTransition(zoneHost.current.zone, d, { x: party.x, y: party.y, heading: party.heading });
    if (plan.reload) {
      boot.loading(`Loading zone ${plan.zone}…`);
      await boot.painted(500);
      const next = await zoneHost.switchTo(plan.zone);
      party.polygons = next.scene.collision;
      next.grass.setQuality(post.quality);
      screens.setMap(loadZoneMap(archive, plan.zone, next.data.tiles), plan.zone, overheadPolygons(next.data));
      mapExtras.zoneChanged(plan.zone, next.data);
      encounters = await makeEncounters(plan.zone, next.data.tiles, clock.state);
      zoneMusic(plan.zone);
    }
    party.setPosition(plan.x, plan.y, plan.heading);
    prevX = plan.x;
    prevY = plan.y;
    encounters.runner.enterAt(plan.x, plan.y);
    if (plan.hotspot !== undefined) void town.enter({ number: plan.hotspot, letter: gdsLetter(plan.hotspotChar ?? 0) });
  } finally {
    boot.done();
    travelling = false;
  }
  if (d.zone !== undefined) autosave();
}
let autosave = (): void => {}; // set once the save controls are installed

let encounters = await makeEncounters(start.zone, zoneHost.current.data.tiles, clock.state);

// Standing figures at NPC dialogue encounters, tinted from the actor's portrait.
const npcPortrait = speakerPortraitLoader(archive);
const npcRoadPoints = () => roadEdgePoints(zoneHost.current.data).map(([x, z]) => [x * 100, -z * 100] as const);
const npcFigures = new NpcFigures(scene, (actor) => {
  const c = npcPortrait(actor);
  const ctx = c?.getContext('2d');
  if (!c || !ctx) return undefined;
  return clothingColors(ctx.getImageData(0, 0, c.width, c.height).data, c.width, c.height);
});

// In a fight, the inventory opens only on a party member's own turn, on that character, and closing it spends
// the turn (manual): Health, Stamina and poison changed by items carry into the battle.
let combatInventoryOf: number | undefined;
window.addEventListener(
  'keydown',
  (e) => {
    if (e.code !== 'KeyI' || e.repeat || !combat.active || screens.openScreen === 'inventory') return;
    e.preventDefault();
    e.stopImmediatePropagation();
    const who = combat.inventoryCharacter();
    if (who === undefined) {
      notify('The pack can be opened only on your own turn.');
      return;
    }
    combatInventoryOf = who;
    screens.open('inventory', who);
  },
  { capture: true },
);
const afterCombatInventory = () => {
  if (combatInventoryOf === undefined || screens.openScreen === 'inventory') return;
  const c = partyState.characters.find((x) => x.index === combatInventoryOf);
  combatInventoryOf = undefined;
  combat.inventoryClosed(
    c
      ? { health: c.skills.health.trueSkill, stamina: c.skills.stamina.trueSkill, poisoned: c.conditions.poisoned > 0 }
      : {},
  );
};

// The enemies of combat encounters, standing and pacing in the world before the fight.
const enemyFigures = new EnemyFigures(scene, (e) => combatSupport.defs[e.record.tableIndex]);
// Bags the party dropped (drawn as sacks; containers are installed further down).
const bagFigures = new BagFigures(scene);

// Save and load: F5 quick-save, F9 quick-load, F6 slot screen, and the autosave.
let cutsceneActive = () => false; // the cutscene player is installed further down
const saves = await installSaveControls({
  capture: () => ({
    savedAt: Date.now(),
    zone: zoneHost.current.zone,
    x: party.x,
    y: party.y,
    heading: party.heading,
    world: clock.state,
    party: partyState,
    shops: shops.snapshot(),
  }),
  restore: async (d) => {
    shops.restore(d.shops);
    clock.state = d.world;
    partyState = d.party;
    screens.setParty(partyState);
    sky.update(clock.minutes);
    await travelTo({ zone: d.zone, tileX: 0, tileY: 0, x: d.x, y: d.y, heading: d.heading });
  },
  canQuickSave: () => !screens.blocking && !encounters.busy && !travelling && !combat.active && !cutsceneActive(),
  setSaveHandler: (h) => {
    screens.saveHandler = h;
  },
});
autosave = () => void saves.autosave();

// Camping: R rests with healing, rations and time passing.
installCamp({
  items: objectItems,
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  getWorld: () => clock.state,
  setWorld: (w) => {
    clock.state = w;
    encounters.runner.setWorld(w);
  },
  canCamp: () => !screens.blocking && !encounters.busy && !travelling && !combat.active && !town.active && !flyMode,
  // Two cells around any combat still waiting to happen.
  enemiesNear: () => encounters.runner.enemiesNear(party.x, party.y, 2 * CELL_SIZE),
  menu: (text, choices) =>
    new Promise((resolve) =>
      screens.showDialog({ text, displayStyle3: 0 }, choices, (r) => resolve(r.kind === 'choose' ? r.index : -1)),
    ),
  onTimePassed: () => sky.update(clock.minutes),
});
installItemControls({
  items: objectItems,
  spells: spellDefs,
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  setItemHandler: (h) => {
    screens.itemHandler = h;
  },
  // Dropped items go in a bag on the ground (the containers are installed further down).
  drop: (character, slot) =>
    town.active || combat.active ? 'There is nowhere to leave it here.' : containers.drop(character, slot),
});

// ?screen=inventory (or sheet, map...) opens a HUD screen once the game is up; used by screenshot scripts.
const openScreen = q.get('screen');
if (openScreen) setTimeout(() => screens.open(openScreen), 4000);

// Spells: V casts healing and light spells outside combat (combat casting lives in the fight panel, C).
/** Effects of spells cast outside fights (lights, heals, sensing). */
const worldFx = new SpellFx();
scene.add(worldFx.group);
const cast = installCast({
  spells: spellDefs,
  indoors: () => isUndergroundZone(zoneHost.current.zone),
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  getTicks: () => clock.state.ticks,
  sense: (n) =>
    senseNearby(
      n,
      containers.store.zone(zoneHost.current.zone),
      party.x,
      party.y,
      start.chapter,
      clock.state,
      objectItems,
    ),
  canCast: () => !screens.blocking && !encounters.busy && !travelling && !combat.active && !town.active && !flyMode,
  // The spell's look plays a few steps ahead of the party, where the first-person camera sees it.
  onCast: (spell) => {
    const ahead = new THREE.Vector3();
    camera.getWorldDirection(ahead);
    ahead.setY(0).normalize().multiplyScalar(3).add(camera.position);
    ahead.y = zoneHost.surfaceHeight(ahead.x * WORLD_SCALE, -ahead.z * WORLD_SCALE) / WORLD_SCALE;
    worldFx.cast(spellLook('heal', spell.index), ahead, ahead);
  },
  menu: (text, choices) =>
    new Promise((resolve) =>
      screens.showDialog({ text, displayStyle3: 0 }, choices, (r) => resolve(r.kind === 'choose' ? r.index : -1)),
    ),
});

// Temples: cure, bless and teleport at temple hotspots.
installTempleControls({
  town: town.controller,
  screens,
  items: objectItems,
  saveBytes: save.bytes,
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  getWorld: () => clock.state,
  setWorld: (w) => {
    clock.state = w;
    encounters.runner.setWorld(w);
  },
  playDialog: (key, done) => town.playDialog(key, done),
  teleportLayout: archive.has('REQ_TELE.DAT') ? archive.get('REQ_TELE.DAT') : undefined,
  travel: (i) => {
    const d = teleports[i];
    if (d) void travelTo(d);
  },
});

// Chests and containers: E opens the one the party stands next to (locks, riddles, traps, take and put).
// Remake-only fights at chests (ambushes.ts): the first chest near the start is watched by moredhel.
const chestAmbush = installChestAmbushes({
  menu: (text, choices) =>
    new Promise((resolve) =>
      screens.showDialog({ text, displayStyle3: 0 }, choices, (r) => resolve(r.kind === 'choose' ? r.index : -1)),
    ),
  fight: (n) => combat.ambush(n),
  give: (item, quantity) => {
    const r = giveItem(partyState, item, quantity, ruleFor(objectItems, item));
    if (r.lost) return false;
    partyState = r.party;
    screens.setParty(partyState);
    return true;
  },
});
const containers = await installContainers({
  beforeOpen: chestAmbush,
  // Only Scent of Sarig (timed slot 5) shows a chest is trapped.
  sensesTraps: () => staticSpellActive(cast.lights, 5, clock.state.ticks),
  underground: () => isUndergroundZone(zoneHost.current.zone),
  fight: (n) => combat.ambush(n),
  archive,
  items: objectItems,
  get chapter() {
    return start.chapter;
  },
  saveBytes: save.bytes,
  hud: screens,
  zone: () => zoneHost.current.zone,
  position: () => ({ x: party.x, y: party.y }),
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  getWorld: () => clock.state,
  setWorld: (w) => {
    clock.state = w;
    encounters.runner.setWorld(w);
  },
  canInteract: () => !screens.blocking && !encounters.busy && !travelling && !combat.active && !town.active && !flyMode,
  modelName: (model) => zoneHost.current.data.table.names[model],
  playDialog: (key) =>
    new Promise<void>((done) => {
      encounters.runner.setWorld(clock.state);
      const session = encounters.runner.startDialog(key);
      runDialogSession(session, showView, (cancelled) => {
        encounters.runner.finish(session);
        applyDialog(session, undefined, cancelled);
        done();
      });
    }),
});

// Cutscenes: ADS/TTM animations full screen (?cutscene=CHAPTER1.ADS,CHAPTER1.TTM plays one at start).
const cutscenes = installCutscenes({
  fetch: (names) => prefetchResources(archive, names),
  hud: screens,
  chapter: () => start.chapter,
  music,
  ...installBookPlayer({ fetch: (names) => prefetchResources(archive, names), hud: screens }),
});
cutsceneActive = () => cutscenes.active;

// Chapter transitions: a dialogue or chapter-end hotspot ends the chapter (cutscenes, reset, start script, new start).
const chapters = installChapters({
  items: objectItems,
  containers: containers.store,
  towns: townStashSource(containers.store, shops, (zone) => parseSaveZoneContainers(save.bytes, zone)),
  getParty: () => partyState,
  setParty: (p) => {
    partyState = p;
    screens.setParty(p);
  },
  getWorld: () => clock.state,
  setWorld: (w) => {
    clock.state = w;
    encounters.runner.setWorld(w);
  },
  playCutscenes: async (from, to) => {
    await cutscenes.playChapterFinish(from);
    await cutscenes.playChapterStart(to);
  },
  loadStart: (n) => loadChapterStart(archive, n),
  loadStore,
  showText: (key) =>
    new Promise<void>((done) => {
      const session = encounters.runner.startDialog(key);
      runDialogSession(session, showView, () => done());
    }),
  arrive: async (c, teleport) => {
    town.dismiss();
    while (travelling) await new Promise((r) => setTimeout(r, 16)); // travelTo ignores calls while one runs
    start.chapter = c.chapter;
    encounters = await makeEncounters(zoneHost.current.zone, zoneHost.current.data.tiles, clock.state);
    await travelTo({ zone: c.zone, tileX: c.tileX, tileY: c.tileY, x: c.x, y: c.y, heading: c.heading });
    warnIfOffMap(c, zoneHost.current.data.tiles, teleport);
    if (teleport !== undefined && teleports[teleport]) await travelTo(teleports[teleport]!);
  },
  onTransitioned: () => sky.update(clock.minutes),
  onRecap: (text, zone) => addNote(text, zone),
});
// Shop dialogues offer repairs by the shop's repair types (game state 0x7542), as the original sets on entering.
town.controller.onEnter((scene) => {
  scriptedState.shopType = shops.stats(scene.ref)?.repairTypes ?? 0;
});
town.controller.handle(HotspotAction.ChapterEnd, ({ done }) => void chapters.begin().finally(done));
// An inn's Lute hotspot: the best bard plays for the purse; a failed performance gets the party thrown out.
town.controller.handle(HotspotAction.Lute, ({ scene, done }) => {
  void shops
    .bard(scene.ref)
    .then((r) => {
      done();
      if (r === 'thrownOut') town.controller.leave();
    })
    .catch((err) => {
      console.error('barding:', err);
      done();
    });
});
// Menders: a Repair hotspot, or a shop dialogue that ends in repairs (the controller turns that into Repair2).
for (const action of [HotspotAction.Repair, HotspotAction.Repair2])
  town.controller.handle(action, ({ scene, done }) => {
    shops.repair(scene.ref);
    done();
  });
// A town scene's plain container (Locklear's room, a well, a pile of leaves), after the hotspot's text.
town.controller.handle(HotspotAction.Container, ({ scene, done }) => {
  void containers
    .openTown(scene.ref.number, scene.ref.letter)
    .catch((err) => console.error('town container:', err))
    .finally(done);
});
if (debugChapter > 1) {
  await new Promise<void>(
    (placed) =>
      void chapters
        .begin(debugChapter, { cutscenes: false, arriveFirst: true, onArrived: placed })
        .then((ok) => ok || placed()),
  );
}
// Debug: ?scene=9A opens that town scene on load.
const debugScene = /^(\d+)([A-Z])$/.exec(q.get('scene') ?? '');
if (debugScene) void town.controller.enter({ number: Number(debugScene[1]), letter: debugScene[2]! });

// Main menu: shown at start and on Escape (new game, continue, load, options).
const menuShown = installMainMenu({
  screens,
  music,
  post,
  applyGraphics,
  titleArt,
  canOpen: () => !encounters.busy && !travelling && !combat.active && !flyMode && !cutscenes.active,
  titleSong: SONG_TITLE,
  startGameMusic: () => zoneMusic(zoneHost.current.zone),
  playIntro: (storyOnly) => cutscenes.playIntro(storyOnly),
});

let last = performance.now();
let frames = 0;
let fpsTime = 0;
let fps = 0;
// Keep the loading art up until the title menu (or the introduction) is ready to take over the screen.
await Promise.race([menuShown, new Promise((r) => setTimeout(r, 3000))]);
boot.done();
renderer.setAnimationLoop(() => {
  const now = performance.now();
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  worldFx.tick(dt);
  updateUnderground(zoneHost.current.zone, currentLight(cast.lights, clock.state.ticks) !== undefined);
  if (flyMode) {
    fly.update(dt);
  } else {
    const px = party.x;
    const py = party.y;
    prevX = px;
    prevY = py;
    let input = worldBlocked() || combat.active ? NO_INPUT : partyKeys.read();
    if (followingRoad && !worldBlocked() && !combat.active) {
      const mask = roadMask(zoneHost.current.data);
      // Turning at a fork picks the branch the party then faces.
      if (input.turnLeft || input.turnRight || Math.abs(input.turnAxis ?? 0) > 0.3) committedToBranch = 800;
      if (input.forward || (input.moveAxis ?? 0) > 0.3) {
        const step = followRoad(mask, party.x, party.y, party.heading, committedToBranch > 0);
        if (step.kind === 'steer') {
          // Ease towards the road's line rather than snapping to it.
          const d = ((step.heading - party.heading + 384) % 256) - 128;
          party.heading = (party.heading + d * Math.min(1, dt * 6) + 256) % 256;
          roadNoticeShown = '';
        } else {
          input = { ...input, forward: false, moveAxis: 0 };
          const text = step.kind === 'fork' ? 'The road divides: turn to choose a way.' : 'The road ends here.';
          if (roadNoticeShown !== text) notify(text);
          roadNoticeShown = text;
        }
      }
    }
    party.update(dt, input);
    if (followingRoad) {
      // Follow Road keeps the party on the road (manual p. 16): a step off it is taken back.
      if (!roadMask(zoneHost.current.data).get(party.x, party.y)) party.setPosition(px, py);
      else committedToBranch = Math.max(0, committedToBranch - Math.hypot(party.x - px, party.y - py));
    }
    if (party.x !== px || party.y !== py) {
      const report = clock.walk(dt);
      if (report) {
        sky.update(clock.minutes);
        // Days and hours pass on the road too: the daily meal, hunger, poison and sickness (manual p. 38).
        if (report.consumeRations || report.hourChanged || report.improveNearDeath || report.improveHealthStamina) {
          partyState = applyTimeReport(partyState, report, (i) => ruleFor(objectItems, i));
          screens.setParty(partyState);
        }
      }
    }
    combat.update(dt);
    updateCombatMusic(combat.active, zoneHost.current.zone);
    if (combat.active) combat.applyCamera();
    else party.applyToCamera(camera);
    screens.setPose({ x: party.x, y: party.y, heading: party.heading });
    mapExtras.moved(party.x, party.y);
    if (!worldBlocked() && !encounters.busy && !travelling && !combat.active) {
      // The clock owns the shared world state: hand it over for the check, take back the flags it set.
      encounters.runner.setWorld(clock.state);
      encounters.update(party.x, party.y);
      clock.state = encounters.runner.world;
    }
    npcFigures.update(encounters.runner, zoneHost.getHeight, npcRoadPoints, party.x, party.y);
    enemyFigures.update(
      encounters.runner,
      () => encounters.runner.combatEncounters(),
      (e) => encounters.runner.isPending(e),
      zoneHost.getHeight,
      party.x,
      party.y,
      combat.active || encounters.busy,
    );
    afterCombatInventory();
    bagFigures.update(
      containers.store.zone(zoneHost.current.zone).filter((c) => c.id.startsWith('bag:')),
      zoneHost.getHeight,
    );
  }
  weather.schedule(
    zoneHost.current.zone,
    Math.floor(clock.state.ticks / TICKS_PER_DAY),
    hourOfDay(clock.state.ticks),
    isUndergroundZone(zoneHost.current.zone),
  );
  weather.update(dt);
  // Mist veils the sun too, a little less than cloud.
  sky.setOvercast(Math.max(weather.overcast, weather.amounts.mist * 0.75));
  // Figures' fill light follows the daylight (fighterModels.ts).
  updateFigureFill(skyLight.sunVis.value, isUndergroundZone(zoneHost.current.zone));
  ambience.update(weather.amounts, isUndergroundZone(zoneHost.current.zone));
  tickPerf(camera, dt);
  sky.followShadow(camera.position.x, camera.position.y, camera.position.z);
  // Full-screen cutscenes and books cover the world: don't draw it underneath (it stalled the intro while the
  // world's shaders compiled on its first frames).
  if (!cutscenes.active) post.render();

  frames++;
  fpsTime += dt;
  if (fpsTime >= 0.5) {
    fps = frames / fpsTime;
    frames = 0;
    fpsTime = 0;
  }
  const s = renderer.getDrawingBufferSize(new THREE.Vector2());
  hud.textContent = `${clock.label}  [ ] ±30 min  M: music ${music.isMuted ? 'off' : `on (${music.songId ?? '-'})`}  F: ${flyMode ? 'fly' : 'party'} cam  G: speed x${party.sprint}  heading ${party.heading8}\n${zoneHost.current.info}\n${backend}  post ${post.quality} (P)  ${s.x}×${s.y}  ${fps.toFixed(0)} fps\npos ${camera.position
    .toArray()
    .map((v) => v.toFixed(1))
    .join(', ')}`;
});
