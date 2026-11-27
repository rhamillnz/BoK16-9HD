// Side-by-side viewer for the party models: the game's current model, the local Hunyuan/Hi3D build and the Tripo
// build baked to game size (tools/bake). One camera and one orbit control drive every column, so all turn together.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const CHARACTERS = [
  { id: 'locklear', name: 'Locklear', height: 1.8 },
  { id: 'gorath', name: 'Gorath', height: 1.95 },
  { id: 'owyn', name: 'Owyn', height: 1.75 },
  { id: 'james', name: 'James', height: 1.78 },
  { id: 'pug', name: 'Pug', height: 1.7 },
  { id: 'patrus', name: 'Patrus', height: 1.65 },
  { id: 'farmer', name: 'Farmer Holt', height: 1.76 },
  { id: 'farmwife', name: 'Farmwife', height: 1.63 },
  { id: 'farmgirl', name: 'Farmgirl', height: 1.3 },
  { id: 'archer', name: 'Bandit archer', height: 1.78 },
  { id: 'nighthawk', name: 'Nighthawk', height: 1.8 },
  { id: 'deadmoredhel', name: 'Dead moredhel', height: 1.9 },
  { id: 'deadtraveller', name: 'Dead traveller', height: 1.75 },
] as const;
const CLIPS = ['idle', 'walk', 'run', 'sprint', 'attack', 'block', 'cast', 'hit', 'death'] as const;
const VERSIONS = [
  { id: 'current', name: 'Current game model' },
  { id: 'local', name: 'Local build (Hunyuan + Hi3D)' },
  { id: 'tripo', name: 'Tripo H3.1, baked' },
] as const;
/** Files tried per column, first found wins: the Tripo column prefers the rigged model (with the game's clips). */
const FILES: Record<string, string[]> = { current: ['current'], local: ['local'], tripo: ['cloth', 'rigged', 'tripo'] };

const canvas = document.querySelector<HTMLCanvasElement>('#view')!;
const labels = document.querySelector<HTMLDivElement>('#labels')!;
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.shadowMap.enabled = true;
renderer.setScissorTest(true);
const envTex = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;

const camera = new THREE.PerspectiveCamera(28, 1, 0.05, 50);
const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
// The game's current models are Draco-compressed.
const loader = new GLTFLoader().setDRACOLoader(new DRACOLoader().setDecoderPath('/draco/'));

interface Column {
  scene: THREE.Scene;
  model?: THREE.Object3D;
  mixer?: THREE.AnimationMixer;
  clips?: THREE.AnimationClip[];
  key: THREE.DirectionalLight;
  fill: THREE.HemisphereLight;
  label: HTMLDivElement;
}

const makeColumn = (): Column => {
  const scene = new THREE.Scene();
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(2, 4, 3);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  Object.assign(key.shadow.camera, { left: -1.5, right: 1.5, top: 2.5, bottom: -0.5 });
  const fill = new THREE.HemisphereLight(0xdfe6ff, 0x3a3328, 0.6);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(1.4, 48), new THREE.MeshStandardMaterial({ color: 0x5a5a5a }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(key, fill, floor);
  const label = document.createElement('div');
  label.className = 'label';
  labels.appendChild(label);
  return { scene, key, fill, label };
};
const columns = VERSIONS.map(makeColumn);
labels.style.gridTemplateColumns = `repeat(${columns.length}, 1fr)`;

const state = { char: 0, turn: false, game: false, wire: false, animate: true, clip: 'idle' as string };

const fmtMB = (bytes: number) => `${(bytes / 1048576).toFixed(1)} MB`;
const triangles = (o: THREE.Object3D) => {
  let n = 0;
  o.traverse((m) => {
    if ((m as THREE.Mesh).isMesh) {
      const g = (m as THREE.Mesh).geometry;
      n += (g.index ? g.index.count : g.attributes.position!.count) / 3;
    }
  });
  return n;
};

/** Stand the model on the floor at the character's real height, centred, front toward the camera (+z). */
function place(model: THREE.Object3D, height: number) {
  model.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(model);
  const size = box.getSize(new THREE.Vector3());
  const s = height / size.y;
  model.scale.multiplyScalar(s);
  model.updateMatrixWorld(true);
  const b = new THREE.Box3().setFromObject(model);
  const c = b.getCenter(new THREE.Vector3());
  model.position.x -= c.x;
  model.position.z -= c.z;
  model.position.y -= b.min.y;
}

let loadToken = 0;
async function loadCharacter(i: number) {
  const token = ++loadToken;
  const ch = CHARACTERS[i]!;
  await Promise.all(
    VERSIONS.map(async (v, k) => {
      const col = columns[k]!;
      if (col.model) col.scene.remove(col.model);
      col.model = undefined;
      col.mixer = undefined;
      col.label.className = 'label';
      col.label.innerHTML = `<b>${v.name}</b><small>loading…</small>`;
      try {
        let buf: ArrayBuffer | undefined;
        let rigged = false; let cloth = false;
        for (const f of FILES[v.id]!) {
          const res = await fetch(`/models/compare/${ch.id}_${f}.glb`);
          // Vite answers unknown paths with index.html, so check the type as well as the status.
          if (!res.ok || (res.headers.get('content-type') ?? '').includes('text/html')) continue;
          buf = await res.arrayBuffer();
          rigged = f === 'rigged' || f === 'cloth'; cloth = f === 'cloth';
          break;
        }
        if (!buf) throw new Error('missing');
        const gltf = await loader.parseAsync(buf, '');
        if (token !== loadToken) return;
        const model = gltf.scene;
        model.traverse((m) => {
          const mesh = m as THREE.Mesh;
          if (mesh.isMesh) {
            mesh.castShadow = true;
            mesh.frustumCulled = false;
          }
        });
        place(model, ch.height);
        col.scene.add(model);
        col.model = model;
        if (gltf.animations.length > 0) {
          col.mixer = new THREE.AnimationMixer(model);
          col.clips = gltf.animations;
          playClip(col);
        }
        col.label.innerHTML = `<b>${v.name}${rigged ? (cloth ? ', rigged + cloth' : ', rigged') : ''}</b><small>${Math.round(triangles(model)).toLocaleString()} triangles · ${fmtMB(buf.byteLength)}${gltf.animations.length ? ` · ${gltf.animations.length} clips` : ''}</small>`;
        applyLook();
      } catch {
        if (token !== loadToken) return;
        col.label.className = 'label missing';
        col.label.innerHTML = `<b>${v.name}</b><small>not built yet</small>`;
      }
    }),
  );
}

/** Play the selected clip on a column (the clips match by name across the game's party models). */
function playClip(col: Column) {
  if (!col.mixer || !col.clips) return;
  const clip =
    col.clips.find((a) => a.name === state.clip) ?? col.clips.find((a) => /idle/i.test(a.name)) ?? col.clips[0]!;
  col.mixer.stopAllAction();
  col.mixer.clipAction(clip).reset().play();
  col.mixer.update(0); // show the clip's first pose, not the raw T-pose, even when paused
}

function applyLook() {
  for (const col of columns) {
    col.scene.background = new THREE.Color(state.game ? 0x2b2f26 : 0x6b6e74);
    col.scene.environment = state.game ? null : envTex;
    col.key.intensity = state.game ? 1.4 : 2.2;
    col.key.color.set(state.game ? 0xffe2b0 : 0xffffff);
    col.fill.intensity = state.game ? 0.35 : 0.6;
    col.model?.traverse((m) => {
      const mat = (m as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
      if (mat && 'wireframe' in mat) mat.wireframe = state.wire;
    });
  }
}

const VIEWS: Record<string, { pos: [number, number, number]; target: [number, number, number] }> = {
  Full: { pos: [0.9, 1.25, 4.6], target: [0, 0.95, 0] },
  Face: { pos: [0.18, 1.68, 0.85], target: [0, 1.62, 0] },
  Back: { pos: [-0.6, 1.25, -4.6], target: [0, 0.95, 0] },
};
function setView(name: string) {
  const v = VIEWS[name]!;
  const h = CHARACTERS[state.char]!.height / 1.8;
  camera.position.set(v.pos[0], v.pos[1] * h, v.pos[2]);
  controls.target.set(v.target[0], v.target[1] * h, v.target[2]);
  controls.update();
}

function buttons(host: string, items: string[], onPick: (i: number) => void, selected = 0, toggle = false) {
  const el = document.querySelector(host)!;
  const btns = items.map((label, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    b.setAttribute('aria-pressed', String(!toggle && i === selected));
    b.onclick = () => {
      if (toggle) b.setAttribute('aria-pressed', String(b.getAttribute('aria-pressed') !== 'true'));
      else btns.forEach((x, k) => x.setAttribute('aria-pressed', String(k === i)));
      onPick(i);
    };
    el.appendChild(b);
    return b;
  });
}

buttons(
  '#chars',
  CHARACTERS.map((c) => c.name),
  (i) => {
    state.char = i;
    void loadCharacter(i);
    setView('Full');
  },
);
buttons('#views', Object.keys(VIEWS), (i) => setView(Object.keys(VIEWS)[i]!));
buttons('#clips', [...CLIPS], (i) => {
  state.clip = CLIPS[i]!;
  columns.forEach(playClip);
});
buttons(
  '#opts',
  ['Turntable', 'Game lighting', 'Wireframe', 'Pause'],
  (i) => {
    if (i === 3) state.animate = !state.animate;
    else {
      const key = (['turn', 'game', 'wire'] as const)[i]!;
      state[key] = !state[key];
    }
    applyLook();
  },
  0,
  true,
);

function resize() {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / columns.length / h;
  camera.updateProjectionMatrix();
}
addEventListener('resize', resize);

const clock = new THREE.Clock();
renderer.setAnimationLoop(() => {
  const dt = clock.getDelta();
  if (state.turn) {
    const off = camera.position.clone().sub(controls.target);
    off.applyAxisAngle(new THREE.Vector3(0, 1, 0), dt * 0.5);
    camera.position.copy(controls.target).add(off);
  }
  controls.update();
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  const cw = w / columns.length;
  columns.forEach((col, k) => {
    if (state.animate) col.mixer?.update(dt);
    renderer.setViewport(k * cw, 0, cw, h);
    renderer.setScissor(k * cw, 0, cw, h);
    renderer.render(col.scene, camera);
  });
});

resize();
setView('Full');
void loadCharacter(0);
