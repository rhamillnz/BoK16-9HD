import * as THREE from 'three/webgpu';
import { GLTFLoader, type GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { clone as cloneSkinned } from 'three/addons/utils/SkeletonUtils.js';

/**
 * Character viewer (characters.html): the rigged party, named and creature models from public/models, shown
 * on the game's WebGPU renderer with their clips, in metres, beside the Gemini sheet they were built from.
 * Dev only for the sheets: vite.config.ts serves art/characters at /character-sheets/.
 */

interface Entry {
  label: string;
  url: string;
  /** Sheet image under /character-sheets/ for the models built from one. */
  sheet?: string;
}

const SHEET = 'Character turnaround sheet with head.jpg';
const HUNYUAN: Entry[] = ['locklear', 'gorath', 'owyn'].map((n) => ({
  label: n[0]!.toUpperCase() + n.slice(1),
  url: `/models/party/${n}.glb`,
  sheet: `/character-sheets/${n}/${encodeURIComponent(SHEET)}`,
}));
const GROUPS: [string, Entry[]][] = [
  ['Hunyuan3D party', HUNYUAN],
  [
    'Other party',
    ['pug', 'james', 'patrus', 'gorath_chained'].map((n) => ({
      label: n.replace('_', ' '),
      url: `/models/party/${n}.glb`,
    })),
  ],
  [
    'Named',
    ['aglaranna', 'delekhan', 'dubal', 'katala', 'marc', 'martin', 'sumani', 'tomas'].map((n) => ({
      label: n,
      url: `/models/named/${n}.glb`,
    })),
  ],
  [
    'Creatures',
    'air brk bsy dog dre gnt gob mak mor mor_caster nhk nth ogr pai pan que rog rog_mage rus scp ser sha spi spl tro wit wyv'
      .split(' ')
      .map((n) => ({ label: n, url: `/models/creatures/${n}.glb` })),
  ],
];

const VIEWS: [string, string, number][] = [
  // label, key, azimuth (radians; the models face +Z)
  ['Front', 'front', 0],
  ['¾', 'tq', Math.PI / 4],
  ['Side', 'side', Math.PI / 2],
  ['Back', 'back', Math.PI],
  ['Face', 'face', Math.PI / 8],
  ['Feet', 'feet', Math.PI / 3],
  ['Right hand', 'hand_r', -Math.PI / 3],
  ['Left hand', 'hand_l', Math.PI / 3],
];

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const status = $('status');

// ------------------------------------------------------------------ renderer, scene, lights
const stageEl = $('stage');
const renderer = new THREE.WebGPURenderer({ antialias: true });
await renderer.init();
const backend = (renderer.backend as { isWebGPUBackend?: boolean }).isWebGPUBackend ? 'WebGPU' : 'WebGL2 fallback';
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
stageEl.append(renderer.domElement);

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
const roomEnv = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 200);
const controls = new OrbitControls(camera, renderer.domElement);
// for scripted screenshots: window.__view.look([x,y,z] target, [x,y,z] camera position)
(window as unknown as { __view: unknown }).__view = {
  look(t: number[], p: number[]) {
    controls.target.set(t[0]!, t[1]!, t[2]!);
    camera.position.set(p[0]!, p[1]!, p[2]!);
    controls.update();
  },
};
controls.enableDamping = true;
controls.target.set(0, 1, 0);
camera.position.set(0, 1.2, 6);

const hemi = new THREE.HemisphereLight(0xffffff, 0x444444, 1);
const key = new THREE.DirectionalLight(0xffffff, 2.5);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
key.shadow.bias = -0.0005;
Object.assign(key.shadow.camera, { left: -4, right: 4, top: 4, bottom: -1, near: 0.5, far: 30 });
const fill = new THREE.DirectionalLight(0xbfd2ff, 0.6);
const rim = new THREE.DirectionalLight(0xffe2b8, 1.4);
scene.add(hemi, key, fill, rim);

const ground = new THREE.Mesh(
  new THREE.CircleGeometry(6, 64).rotateX(-Math.PI / 2),
  new THREE.MeshStandardMaterial({ color: 0x5a5d62, roughness: 0.95 }),
);
ground.receiveShadow = true;
scene.add(ground);
const grid = new THREE.GridHelper(12, 24, 0x777777, 0x484b50);
(grid.material as THREE.Material).transparent = true;
(grid.material as THREE.Material).opacity = 0.35;
grid.position.y = 0.002;
scene.add(grid);

function setLight(mode: string): void {
  const flat = mode === 'flat';
  scene.environment = flat ? null : roomEnv;
  scene.environmentIntensity = mode === 'studio' ? 0.6 : 0.35;
  hemi.intensity = flat ? 3 : 0.6;
  key.visible = fill.visible = rim.visible = !flat;
  ground.visible = !flat;
  if (mode === 'studio') {
    scene.background = new THREE.Color(0x2b2e33);
    key.position.set(2.5, 4, 3.5);
    key.color.set(0xffffff);
    key.intensity = 2.5;
    fill.position.set(-3, 2, 2);
    rim.position.set(-1.5, 3, -4);
  } else if (mode === 'day') {
    scene.background = new THREE.Color(0x8fb4d8);
    hemi.color.set(0xcfe3ff);
    hemi.groundColor.set(0x4a5a30);
    key.position.set(4, 7, 3);
    key.color.set(0xfff4e0);
    key.intensity = 3.2;
    fill.position.set(-3, 2, 2);
    rim.position.set(-2, 2, -4);
  } else if (mode === 'dusk') {
    scene.background = new THREE.Color(0x3a2c3a);
    hemi.color.set(0x8a7aa8);
    hemi.groundColor.set(0x2a2020);
    key.position.set(-5, 1.6, 2);
    key.color.set(0xffa860);
    key.intensity = 2.6;
    fill.position.set(3, 2, 2);
    rim.position.set(2, 3, -4);
  } else {
    scene.background = new THREE.Color(0x2b2e33);
  }
}

// ------------------------------------------------------------------ height ruler (metres)
const ruler = new THREE.Group();
{
  const m = new THREE.LineBasicMaterial({ color: 0xd0a259 });
  const pts: THREE.Vector3[] = [new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 2.5, 0)];
  for (let i = 0; i <= 25; i++) {
    const w = i % 10 === 0 ? 0.12 : i % 5 === 0 ? 0.08 : 0.04;
    pts.push(new THREE.Vector3(0, i / 10, 0), new THREE.Vector3(w, i / 10, 0));
  }
  ruler.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), m));
}
scene.add(ruler);

// ------------------------------------------------------------------ models
const loader = new GLTFLoader().setDRACOLoader(new DRACOLoader().setDecoderPath('/draco/'));
const gltfCache = new Map<string, Promise<GLTF>>();
function loadGltf(url: string): Promise<GLTF> {
  let p = gltfCache.get(url);
  if (!p) {
    p = loader.loadAsync(url);
    gltfCache.set(url, p);
  }
  return p;
}

interface Shown {
  entry: Entry;
  root: THREE.Object3D;
  mixer: THREE.AnimationMixer;
  clips: THREE.AnimationClip[];
  action?: THREE.AnimationAction;
  skeleton: THREE.SkeletonHelper;
  height: number;
  /** The rig's own height extra (what the game scales by), when the build wrote one. */
  rigHeight?: number;
}

let shown: Shown[] = [];
let clipName = 'idle';
let playing = true;
let speed = 1;

function makeShown(entry: Entry, gltf: GLTF): Shown {
  const root = cloneSkinned(gltf.scene);
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (mesh.isMesh) {
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.frustumCulled = false;
    }
  });
  const skeleton = new THREE.SkeletonHelper(root);
  skeleton.visible = $<HTMLInputElement>('skeleton').checked;
  const box = new THREE.Box3().setFromObject(root, true);
  let rigHeight: number | undefined;
  root.traverse((o) => {
    const h = (o.userData as { height?: unknown }).height;
    if (rigHeight === undefined && typeof h === 'number' && h > 0) rigHeight = h;
  });
  return {
    entry,
    root,
    mixer: new THREE.AnimationMixer(root),
    clips: gltf.animations,
    skeleton,
    height: box.max.y - box.min.y,
    rigHeight,
  };
}

function clear(): void {
  for (const s of shown) {
    s.mixer.stopAllAction();
    scene.remove(s.root, s.skeleton);
  }
  shown = [];
}

async function show(entries: Entry[]): Promise<void> {
  status.textContent = `Loading ${entries.map((e) => e.label).join(', ')}…`;
  let gltfs: GLTF[];
  try {
    gltfs = await Promise.all(entries.map((e) => loadGltf(e.url)));
  } catch (err) {
    status.textContent = `Could not load: ${String(err)}`;
    return;
  }
  clear();
  const gap = 1.1;
  entries.forEach((e, i) => {
    const s = makeShown(e, gltfs[i]!);
    s.root.position.x = (i - (entries.length - 1) / 2) * gap;
    scene.add(s.root, s.skeleton);
    shown.push(s);
  });
  ruler.position.set(-((entries.length - 1) / 2) * gap - 0.7, 0, 0);
  applyToggles();
  buildClipButtons();
  playClip(shown[0]?.clips.some((c) => c.name === clipName) ? clipName : (shown[0]?.clips[0]?.name ?? ''));
  updateFacts();
  updateSheet();
  // Frame once the first pose has been applied and drawn, so the skinned bounds are the posed ones.
  for (const s of shown) s.mixer.update(0);
  requestAnimationFrame(() => requestAnimationFrame(() => frame(currentView)));
  status.textContent = `${backend} · ${entries.map((e) => e.label).join(', ')}`;
}

function playClip(name: string): void {
  clipName = name;
  for (const s of shown) {
    s.mixer.stopAllAction();
    const clip = s.clips.find((c) => c.name === name);
    s.action = clip ? s.mixer.clipAction(clip).play() : undefined;
    if (s.action) s.action.paused = !playing;
  }
  for (const b of $('clips').querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.textContent === name));
}

function buildClipButtons(): void {
  const box = $('clips');
  box.replaceChildren();
  const names = shown[0]?.clips.map((c) => c.name) ?? [];
  if (!names.length) box.textContent = 'No clips (static model)';
  for (const n of names) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = n;
    b.addEventListener('click', () => playClip(n));
    box.append(b);
  }
}

/** The rig height the game scales by, then the full bounds in the rest pose (gear such as a crossbow included). */
function heightText(s: Shown): string {
  const all = `${s.height.toFixed(2)} m with gear`;
  return s.rigHeight ? `${s.rigHeight.toFixed(2)} m (${all})` : all;
}

function updateFacts(): void {
  const s = shown[0];
  const dl = $('facts');
  dl.replaceChildren();
  if (!s) return;
  let tris = 0;
  let verts = 0;
  let bones = 0;
  const textures = new Set<string>();
  s.root.traverse((o) => {
    const mesh = o as THREE.SkinnedMesh;
    if (mesh.isMesh) {
      const g = mesh.geometry;
      verts += g.attributes.position?.count ?? 0;
      tris += (g.index ? g.index.count : (g.attributes.position?.count ?? 0)) / 3;
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const m of mats) {
        const map = (m as THREE.MeshStandardMaterial).map;
        const img = map?.image as { width?: number; height?: number } | undefined;
        if (img?.width) textures.add(`${img.width}×${img.height}`);
      }
    }
    if (mesh.isSkinnedMesh) bones = Math.max(bones, mesh.skeleton.bones.length);
  });
  const facts: [string, string][] = [
    ['Height', heightText(s)],
    ['Triangles', Math.round(tris).toLocaleString()],
    ['Vertices', verts.toLocaleString()],
    ['Bones', String(bones)],
    ['Textures', [...textures].join(', ') || 'none'],
    ['Clips', s.clips.map((c) => `${c.name} ${c.duration.toFixed(1)}s`).join(', ') || 'none'],
    ['File', s.entry.url],
  ];
  if (shown.length > 1) facts[0] = ['Heights', shown.map((x) => `${x.entry.label} ${heightText(x)}`).join('; ')];
  for (const [k, v] of facts) {
    const dt = document.createElement('dt');
    dt.textContent = k;
    const dd = document.createElement('dd');
    dd.textContent = v;
    dl.append(dt, dd);
  }
}

function updateSheet(): void {
  const on = $<HTMLInputElement>('sheet').checked;
  const url = shown.length === 1 ? shown[0]!.entry.sheet : undefined;
  $('sheetPanel').hidden = !on || !url;
  if (on && url) $<HTMLImageElement>('sheetImg').src = url;
  resize();
}

function applyToggles(): void {
  const wire = $<HTMLInputElement>('wire').checked;
  const weapon = $<HTMLInputElement>('weapon').checked;
  for (const s of shown) {
    s.skeleton.visible = $<HTMLInputElement>('skeleton').checked;
    s.root.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (/^weapon/i.test(o.name)) o.visible = weapon;
      if (!mesh.isMesh) return;
      for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material])
        (m as THREE.MeshStandardMaterial).wireframe = wire;
    });
  }
  ruler.visible = $<HTMLInputElement>('ruler').checked;
}

// ------------------------------------------------------------------ camera framing
let currentView = 'tq';
const headPos = new THREE.Vector3();

function frame(view: string): void {
  currentView = view;
  for (const b of $('views').querySelectorAll('button'))
    b.setAttribute('aria-pressed', String(b.dataset.view === view));
  const az = VIEWS.find((v) => v[1] === view)?.[2] ?? 0;
  const tallest = Math.max(1, ...shown.map((s) => s.height));
  const width = Math.max(1, shown.length * 1.1);
  let target = new THREE.Vector3(0, tallest * 0.5, 0);
  let dist = (Math.max(tallest, width * 0.75) / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)))) * 1.45;
  if (view === 'face' && shown[0]) {
    // The head bone where there is one and it sits near the top of the posed model, else the top of the model.
    const s = shown[0];
    s.root.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(s.root, true);
    const h = box.max.y - box.min.y;
    let head: THREE.Object3D | undefined;
    s.root.traverse((o) => {
      if (!head && /^head$/i.test(o.name)) head = o;
    });
    const p = head?.getWorldPosition(headPos);
    target =
      p && p.y > box.min.y + 0.6 * h
        ? p.clone().add(new THREE.Vector3(0, 0.08 * h, 0))
        : box.getCenter(new THREE.Vector3()).setY(box.max.y - 0.1 * h);
    dist = Math.max(0.9, 0.5 * h);
  }
  if (view.startsWith('hand_') && shown[0]) {
    // Close on one hand bone, to see whether the hand and its weapon sit on it.
    const s = shown[0];
    s.root.updateMatrixWorld(true);
    let hand: THREE.Object3D | undefined;
    s.root.traverse((o) => {
      if (!hand && o.name.toLowerCase() === view) hand = o;
    });
    if (hand) {
      target = hand.getWorldPosition(new THREE.Vector3());
      dist = 0.8;
    }
  }
  if (view === 'feet' && shown[0]) {
    // Low and close on the soles, to see where they meet the ground.
    target = new THREE.Vector3(shown[0].root.position.x, 0.12, 0);
    dist = 1.1;
  }
  controls.target.copy(target);
  camera.position.set(
    target.x + Math.sin(az) * dist,
    target.y + dist * (view === 'feet' ? 0.15 : 0.06),
    target.z + Math.cos(az) * dist,
  );
  controls.update();
}

for (const [label, keyName] of VIEWS) {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = label;
  b.dataset.view = keyName;
  b.addEventListener('click', () => frame(keyName));
  $('views').append(b);
}

// ------------------------------------------------------------------ model list
let selected: Entry = HUNYUAN[0]!;
function markSelected(): void {
  const lineup = $<HTMLInputElement>('lineup').checked;
  for (const b of $('models').querySelectorAll<HTMLButtonElement>('button'))
    b.setAttribute('aria-pressed', String(!lineup && b.dataset.url === selected.url));
}
for (const [title, entries] of GROUPS) {
  const h = document.createElement('h3');
  h.textContent = title;
  const g = document.createElement('div');
  g.className = 'group';
  for (const e of entries) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = e.label;
    b.dataset.url = e.url;
    b.addEventListener('click', () => {
      selected = e;
      $<HTMLInputElement>('lineup').checked = false;
      markSelected();
      void show([e]);
    });
    g.append(b);
  }
  $('models').append(h, g);
}

// ------------------------------------------------------------------ controls
$('play').addEventListener('click', () => {
  playing = !playing;
  $('play').textContent = playing ? 'Pause' : 'Play';
  $('play').setAttribute('aria-pressed', String(playing));
  for (const s of shown) if (s.action) s.action.paused = !playing;
});
$<HTMLSelectElement>('speed').addEventListener(
  'change',
  (e) => (speed = Number((e.target as HTMLSelectElement).value)),
);
$<HTMLInputElement>('time').addEventListener('input', (e) => {
  const f = Number((e.target as HTMLInputElement).value);
  if (playing) $('play').click();
  for (const s of shown) {
    if (!s.action) continue;
    s.action.paused = false;
    s.action.time = f * s.action.getClip().duration;
    s.mixer.update(0);
    s.action.paused = true;
  }
});
for (const id of ['skeleton', 'wire', 'ruler', 'weapon']) $(id).addEventListener('change', applyToggles);
$('sheet').addEventListener('change', updateSheet);
$('lineup').addEventListener('change', () => {
  markSelected();
  void show($<HTMLInputElement>('lineup').checked ? HUNYUAN : [selected]);
});
$<HTMLSelectElement>('light').addEventListener('change', (e) => setLight((e.target as HTMLSelectElement).value));

// Drop a .glb from disk (e.g. art/characters/<name>/rig/<name>.glb or an experiment) to view it.
const mainEl = $('main');
mainEl.addEventListener('dragover', (e) => {
  e.preventDefault();
  mainEl.classList.add('drop');
});
mainEl.addEventListener('dragleave', () => mainEl.classList.remove('drop'));
mainEl.addEventListener('drop', (e) => {
  e.preventDefault();
  mainEl.classList.remove('drop');
  const file = e.dataTransfer?.files[0];
  if (!file || !/\.glb$/i.test(file.name)) {
    status.textContent = 'Drop a .glb file';
    return;
  }
  const entry: Entry = { label: file.name, url: URL.createObjectURL(file) };
  selected = entry;
  $<HTMLInputElement>('lineup').checked = false;
  markSelected();
  void show([entry]);
});

// ------------------------------------------------------------------ loop
function resize(): void {
  const w = stageEl.clientWidth;
  const h = stageEl.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stageEl);

const timer = new THREE.Timer();
renderer.setAnimationLoop(() => {
  timer.update();
  const dt = timer.getDelta();
  if ($<HTMLInputElement>('spin').checked) {
    const off = camera.position.clone().sub(controls.target);
    off.applyAxisAngle(new THREE.Vector3(0, 1, 0), dt * 0.5);
    camera.position.copy(controls.target).add(off);
  }
  controls.update();
  for (const s of shown) s.mixer.update(playing ? dt * speed : 0);
  const a = shown[0]?.action;
  if (a) {
    const d = a.getClip().duration;
    const t = a.time % d;
    if (playing) $<HTMLInputElement>('time').value = String(t / d);
    $('clock').textContent = `${clipName} ${t.toFixed(2)} / ${d.toFixed(2)} s`;
  }
  renderer.render(scene, camera);
});

// ?model=/path/to.glb opens any model the dev server can reach; ?view=feet (or front, side, face...) picks the camera.
const params = new URLSearchParams(location.search);
const modelParam = params.get('model');
if (modelParam) selected = { label: modelParam.split('/').pop() ?? modelParam, url: modelParam };
const viewParam = params.get('view');
if (viewParam && VIEWS.some((v) => v[1] === viewParam)) currentView = viewParam;
setLight('studio');
markSelected();
resize();
await show([selected]);
