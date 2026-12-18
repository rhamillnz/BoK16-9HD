/**
 * "Road to town": a one-take drone flyover from the Chapter 1 start to the first town, drawn by the real engine.
 *
 * Everything that moves is a function of film time t (see the clock in film.html), so any frame can be drawn on
 * its own: `?t=12.5` shows one frame, `?play=1` plays in real time, and scripts/film/record.mjs drives
 * `window.__film` to record it frame by frame. No HUD, encounters or input.
 */
import * as THREE from 'three/webgpu';
import { ResourceArchive } from '../formats/archive';
import { loadChapterStart } from '../world/zone';
import { createStage } from '../render/stage';
import { createSky } from '../render/sky';
import { createPost } from '../render/post';
import { installPerf } from '../render/perf';
import { roadMask } from '../render/grassGround';
import { ZoneHost } from '../game/zoneHost';
import { FighterActor, PARTY_SCALE, PARTY_MODEL_HEIGHT, loadPartyModel } from '../render/fighterModels';
import { TILE_SIZE } from '../formats/world';
import { routeToFirstTown } from './route';
import { Polyline, blur, chaikin, clamp01, lerp, runningMax, smoothstep, track, trapezoid, type P2 } from './rail';

declare global {
  interface Window {
    __filmClock: { live: boolean; t: number; real: () => number };
    __film?: FilmApi;
  }
}

export interface FilmApi {
  /** The stage's scene, for probes in test scripts. */
  scene: THREE.Scene;
  /** Ground height under world (x, z), for placing test objects. */
  groundAt(x: number, z: number): number;
  hills?: [number, number, number, string][];
  length: number;
  fps: number;
  /** Draw film time t on the stage. */
  render(t: number): void;
  /** Draw film time t as `samples` instants spread over `shutter` frames, averaged onto the #out canvas. */
  renderBlurred(t: number, samples: number, shutter: number): void;
  route: { lengthWorld: number; first: string; town: number };
  /** Test still from an iso-style orbit camera (see the implementation). */
  isoView(
    t: number,
    spot: 'party' | 'start' | 'town' | { x: number; z: number },
    pitchDeg: number,
    distance: number,
    fovDeg: number,
    lift?: number,
  ): void;
}

const FILM_LENGTH = 70;
const FPS = 60;
/** Late afternoon, drifting toward golden hour over the film (minutes since midnight). */
const CLOCK_START = 16 * 60 + 15;
const CLOCK_END = 17 * 60;
const W = 100; // BaK units per world unit

const statusEl = document.getElementById('status')!;
const status = (s: string) => (statusEl.textContent = s);
const q = new URLSearchParams(location.search);

const { renderer, camera } = await createStage(document.getElementById('stage')!);
camera.near = 0.1;
camera.far = 20_000;
const scene = new THREE.Scene();
const sky = createSky(scene);

status('loading game data…');
const [rmf, dat] = await Promise.all([fetch('/bak/KRONDOR.RMF'), fetch('/bak/KRONDOR.001')]);
const archive = new ResourceArchive(new Uint8Array(await rmf.arrayBuffer()), new Uint8Array(await dat.arrayBuffer()));
const start = loadChapterStart(archive, 1);
status('building the zone…');
const zoneHost = await ZoneHost.create(scene, archive, start.zone);
const zone = zoneHost.current;
const post = createPost(renderer, scene, camera, 'high');
sky.setShadows(true);
zone.grass.setQuality('high');
const tickPerf = installPerf(renderer, scene);

// ---- The route: road cells from the start to the first town ----
let minX = Infinity;
let maxX = -Infinity;
let minY = Infinity;
let maxY = -Infinity;
for (const [tx, ty] of zone.data.tiles) {
  minX = Math.min(minX, tx * TILE_SIZE);
  maxX = Math.max(maxX, (tx + 1) * TILE_SIZE);
  minY = Math.min(minY, ty * TILE_SIZE);
  maxY = Math.max(maxY, (ty + 1) * TILE_SIZE);
}
const route = routeToFirstTown(roadMask(zone.data), zone.data.items, zone.data.table.names, start, {
  minX,
  maxX,
  minY,
  maxY,
});
if (!route) throw new Error('No road from the chapter start to a town');

/** BaK (x east, y north) to world xz. */
const toWorld = (p: { x: number; y: number }): P2 => ({ x: p.x / W, z: -p.y / W });
/** Height of what is drawn at a world xz point (ground or hill top), in world units. */
const groundAt = (x: number, z: number) => zoneHost.surfaceHeight(x * W, -z * W) / W;

// The path starts at the party's own spot, joins the road and follows it, smoothed into a flowing line.
const raw = [toWorld(start), ...route.path.filter((_, i) => i % 3 === 0).map(toWorld), toWorld(route.path.at(-1)!)];
const rail = new Polyline(chaikin(raw, 4));
const L = rail.length;
const townCentre = (() => {
  const c = route.town.reduce((a, b) => ({ x: a.x + b.x, y: a.y + b.y }), { x: 0, y: 0 });
  return toWorld({ x: c.x / route.town.length, y: c.y / route.town.length });
})();
// The party waits where the path meets the edge of town.
const partyS = Math.max(0, L - 28);
const partyAt = rail.at(partyS);

// ---- Camera: a table of positions and look targets at 120 Hz, smoothed, then interpolated ----
const T_HOLD = 2.0; // hold on the opening view
const T_ARRIVE = 52; // camera passes over the party
const T_ORBIT = 58; // rises into the orbit over the town
const TABLE_HZ = 120;

/** Camera height above the ground (world units) by film time: low runs, rises to show the canyon walls. */
const HEIGHT_KEYS: [number, number][] = [
  [T_HOLD, 1.2],
  [5.5, 9],
  [10, 7],
  [13.75, 9], // skimming past the first butte
  [18, 24],
  [23, 32],
  [28, 13], // the second butte
  [33, 30],
  [40, 40], // high over the meadows: the canyon walls on both sides
  [45, 22],
  [49, 5],
  [52, 2.4], // beside the party
  [54.5, 4],
  [57, 15],
];
/** Sideways offset from the road (world units, + to the right of travel) to pass close to a butte. */
const SIDE_KEYS: [number, number][] = [
  [T_HOLD, 0],
  [8.5, 0],
  [13.75, 11],
  [18, 0],
  [23, 0],
  [28, 54],
  [32.5, 0],
  [49, 0],
  [52, 3.2], // pass just beside the party, not through them
  [55, 0],
];
const railFraction = (t: number) => trapezoid(t, T_HOLD, T_ARRIVE + 3, 4, 5) * ((partyS + 14) / L);

function orbitPose(t: number): { pos: THREE.Vector3; look: THREE.Vector3 } {
  const u = clamp01((t - T_ORBIT) / (FILM_LENGTH - T_ORBIT));
  // Start the orbit on the side the camera arrives from, sweep about 110 degrees round the town.
  const arrive = rail.at(partyS);
  const a0 = Math.atan2(arrive.z - townCentre.z, arrive.x - townCentre.x);
  const a = a0 + smoothstep(0, 1, u) * 1.9;
  const r = lerp(38, 62, smoothstep(0, 1, u));
  const x = townCentre.x + Math.cos(a) * r;
  const z = townCentre.z + Math.sin(a) * r;
  const g = groundAt(townCentre.x, townCentre.z);
  const pos = new THREE.Vector3(x, Math.max(groundAt(x, z) + 6, g + lerp(14, 34, smoothstep(0, 1, u))), z);
  const look = new THREE.Vector3(townCentre.x, g + 2, townCentre.z);
  return { pos, look };
}

function railPose(t: number): { pos: THREE.Vector3; look: THREE.Vector3 } {
  const f = railFraction(t);
  const s = f * L;
  const p = rail.at(s);
  if (t < T_HOLD) {
    // At the party's eye, looking down the track they are about to take.
    const ahead = rail.at(60);
    const y = groundAt(p.x, p.z) + 1.2;
    return {
      pos: new THREE.Vector3(p.x, y, p.z),
      look: new THREE.Vector3(ahead.x, groundAt(ahead.x, ahead.z) + 0.6, ahead.z),
    };
  }
  // Right-hand normal of the direction of travel (x east, z south).
  const d = rail.at(s + 3);
  const dl = Math.hypot(d.x - p.x, d.z - p.z) || 1;
  const nx = -(d.z - p.z) / dl;
  const nz = (d.x - p.x) / dl;
  const side = track(SIDE_KEYS, t);
  const h = track(HEIGHT_KEYS, t);
  const cx = p.x + nx * side;
  const cz = p.z + nz * side;
  const ahead = rail.at(s + 60);
  const pos = new THREE.Vector3(cx, groundAt(cx, cz) + h, cz);
  const look = new THREE.Vector3(ahead.x, groundAt(ahead.x, ahead.z) + h * 0.4, ahead.z);
  // Approaching town: first the party waiting on the path, then the town beyond them.
  const partyLook = new THREE.Vector3(partyAt.x, groundAt(partyAt.x, partyAt.z) + 1.4, partyAt.z);
  const town = new THREE.Vector3(townCentre.x, groundAt(townCentre.x, townCentre.z) + 3, townCentre.z);
  look.lerp(partyLook, smoothstep(44, 48.5, t) * (1 - smoothstep(51.2, 53.5, t)));
  look.lerp(town, smoothstep(51.2, 54, t) * 0.85);
  // Ease from the opening eye-level view.
  const lift = smoothstep(T_HOLD, T_HOLD + 3, t);
  pos.y = lerp(groundAt(p.x, p.z) + 1.2, pos.y, lift);
  return { pos, look };
}

const N = Math.ceil(FILM_LENGTH * TABLE_HZ) + 1;
const rawPos: THREE.Vector3[] = [];
const rawLook: THREE.Vector3[] = [];
for (let i = 0; i < N; i++) {
  const t = i / TABLE_HZ;
  const r = railPose(t);
  const o = orbitPose(t);
  const k = smoothstep(T_ORBIT - 2, T_ORBIT + 4, t);
  rawPos.push(r.pos.clone().lerp(o.pos, k));
  rawLook.push(r.look.clone().lerp(o.look, k));
}
// Clearance: the camera keeps above everything drawn within a few units of it, rising early for a hill ahead.
const clear = rawPos.map((p, i) => {
  if (i / TABLE_HZ < T_HOLD) return p.y;
  let m = -Infinity;
  for (const [dx, dz] of [
    [0, 0],
    [3, 0],
    [-3, 0],
    [0, 3],
    [0, -3],
    [2, 2],
    [-2, 2],
    [2, -2],
    [-2, -2],
  ] as const)
    m = Math.max(m, groundAt(p.x + dx, p.z + dz));
  return Math.max(p.y, m + 2.5);
});
const ys = blur(runningMax(clear, Math.round(0.6 * TABLE_HZ)), 0.3 * TABLE_HZ);
// Keep the opening hold exact (eye height), then blend into the smoothed line.
const posTable = rawPos.map((p, i) => {
  const t = i / TABLE_HZ;
  const y = lerp(p.y, ys[i]!, smoothstep(T_HOLD, T_HOLD + 1.5, t));
  return new THREE.Vector3(p.x, y, p.z);
});
const lookX = blur(
  rawLook.map((v) => v.x),
  0.35 * TABLE_HZ,
);
const lookY = blur(
  rawLook.map((v) => v.y),
  0.35 * TABLE_HZ,
);
const lookZ = blur(
  rawLook.map((v) => v.z),
  0.35 * TABLE_HZ,
);

function poseAt(t: number): { pos: THREE.Vector3; look: THREE.Vector3; fov: number } {
  const f = clamp01(t / FILM_LENGTH) * (N - 1);
  const i = Math.min(N - 2, Math.floor(f));
  const u = f - i;
  const pos = posTable[i]!.clone().lerp(posTable[i + 1]!, u);
  const look = new THREE.Vector3(
    lerp(lookX[i]!, lookX[i + 1]!, u),
    lerp(lookY[i]!, lookY[i + 1]!, u),
    lerp(lookZ[i]!, lookZ[i + 1]!, u),
  );
  const fov = track(
    [
      [0, 60],
      [T_HOLD + 3, 66],
      [T_ARRIVE, 62],
      [FILM_LENGTH, 50],
    ],
    t,
  );
  return { pos, look, fov };
}

// ---- The party at the edge of town, looking at it ----
status('loading the party…');
const party: FighterActor[] = [];
{
  const toward = Math.atan2(townCentre.x - partyAt.x, townCentre.z - partyAt.z);
  const side = { x: Math.cos(toward), z: -Math.sin(toward) };
  const names = ['locklear', 'gorath', 'owyn'];
  for (let k = 0; k < names.length; k++) {
    const g = await loadPartyModel(names[k]!);
    if (!g) continue;
    const actor = new FighterActor(g, PARTY_MODEL_HEIGHT * PARTY_SCALE);
    const off = (k - 1) * 1.1;
    const x = partyAt.x + side.x * off;
    const z = partyAt.z + side.z * off;
    actor.object.position.set(x, groundAt(x, z), z);
    actor.object.rotation.y = toward + (k - 1) * 0.15;
    scene.add(actor.object);
    party.push(actor);
  }
}

// ---- Drawing ----
const minutesAt = (t: number) => lerp(CLOCK_START, CLOCK_END, t / FILM_LENGTH);
const nodeFrame = (renderer as unknown as { _nodes: { nodeFrame: { time: number; lastTime?: number } } })._nodes
  .nodeFrame;

/** Fixed camera for test stills (isoView); null follows the film's rail. */
let poseOverride: { pos: THREE.Vector3; look: THREE.Vector3; fov: number } | null = null;

function render(t: number): void {
  window.__filmClock.live = true;
  window.__filmClock.t = t;
  nodeFrame.time = t;
  nodeFrame.lastTime = t * 1000; // the frame's delta is then 0, so TSL time reads exactly t
  const { pos, look, fov } = poseOverride ?? poseAt(t);
  camera.position.copy(pos);
  camera.lookAt(look);
  if (camera.fov !== fov) {
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }
  sky.update(minutesAt(t));
  sky.setOvercast(0);
  sky.followShadow(pos.x, pos.y, pos.z);
  for (const a of party) {
    const mixer = (a as unknown as { mixer: THREE.AnimationMixer }).mixer;
    mixer.setTime(t);
  }
  tickPerf(camera, 1 / FPS);
  post.render();
}

const out = document.getElementById('out') as HTMLCanvasElement;
const ctx = out.getContext('2d')!;
function renderBlurred(t: number, samples: number, shutter: number): void {
  const src = renderer.domElement;
  if (out.width !== src.width || out.height !== src.height) {
    out.width = src.width;
    out.height = src.height;
    out.style.width = src.style.width || `${src.clientWidth}px`;
    out.style.height = src.style.height || `${src.clientHeight}px`;
  }
  out.style.display = 'block';
  for (let k = 0; k < samples; k++) {
    const at = Math.max(0, t + (((k + 0.5) / samples - 0.5) * shutter) / FPS);
    render(at);
    ctx.globalAlpha = 1 / (k + 1);
    ctx.drawImage(src, 0, 0);
  }
  ctx.globalAlpha = 1;
}

window.__film = {
  scene,
  groundAt,
  length: FILM_LENGTH,
  fps: FPS,
  render,
  renderBlurred,
  // Test stills from an ISOBaK-style orbit camera (src/iso/cameraRig.ts there): looks at the party, or at the
  // ground under the film's first camera position, from `distance` away at `pitchDeg` below the horizontal.
  isoView(
    t: number,
    spot: 'party' | 'start' | 'town' | { x: number; z: number },
    pitchDeg: number,
    distance: number,
    fovDeg: number,
    lift = 0,
  ) {
    const at =
      typeof spot === 'object' ? spot : spot === 'party' ? partyAt : spot === 'town' ? townCentre : poseAt(0).pos;
    const target = new THREE.Vector3(at.x, groundAt(at.x, at.z) + lift, at.z);
    const pitch = (pitchDeg * Math.PI) / 180;
    const az = Math.PI / 4;
    const pos = target
      .clone()
      .add(
        new THREE.Vector3(
          Math.sin(az) * Math.cos(pitch) * distance,
          Math.sin(pitch) * distance,
          Math.cos(az) * Math.cos(pitch) * distance,
        ),
      );
    poseOverride = { pos, look: target, fov: fovDeg };
    render(t);
    poseOverride = null;
  },
  route: { lengthWorld: L, first: route.first.name, town: route.town.length },
  // Survey aid: hills near the rail, as [film time, side (+ right), distance from the rail, model].
  hills: (() => {
    const list: [number, number, number, string][] = [];
    const names = zone.data.table.names;
    for (const it of zone.data.items) {
      const n = names[it.type] ?? '';
      if (!/^(zero|one|landscp)/.test(n)) continue;
      const h = toWorld(it);
      let best = { d: Infinity, t: 0, side: 0 };
      for (let t = T_HOLD; t <= T_ARRIVE; t += 0.25) {
        const s = railFraction(t) * L;
        const p = rail.at(s);
        const a = rail.at(s + 2);
        const d = Math.hypot(h.x - p.x, h.z - p.z);
        if (d < best.d) {
          const cross = (a.x - p.x) * (h.z - p.z) - (a.z - p.z) * (h.x - p.x);
          best = { d, t, side: Math.sign(cross) };
        }
      }
      if (best.d < 150) list.push([best.t, best.side, Math.round(best.d), n]);
    }
    return list.sort((a, b) => a[0] - b[0]);
  })(),
};
statusEl.style.display = 'none';

if (q.has('play')) {
  const real = window.__filmClock.real;
  const t0 = real();
  const startAt = Number(q.get('t') ?? 0);
  const loop = () => {
    const t = startAt + (real() - t0) / 1000;
    render(t % FILM_LENGTH);
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
} else {
  render(Number(q.get('t') ?? 0));
}
