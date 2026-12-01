// Props and monsters viewer: pick an item, see every version of it side by side (one camera turns them all).
// The list comes from /models/compare_px/manifest.json:
// { groups: [{ name, items: [{ id, name, size, pic?, versions: [{ name, file, note? }] }] }] }
// size = metres for the longest side; each version is scaled to it and stood on the floor.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

interface Version {
  name: string;
  file: string;
  note?: string;
}
interface Item {
  id: string;
  name: string;
  size: number;
  pic?: string;
  versions: Version[];
}
interface Manifest {
  groups: { name: string; items: Item[] }[];
}

const BASE = '/models/compare_px/';
const canvas = document.querySelector<HTMLCanvasElement>('#view')!;
const labels = document.querySelector<HTMLDivElement>('#labels')!;
const pic = document.querySelector<HTMLImageElement>('#pic')!;
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.setScissorTest(true);
const envTex = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
const camera = new THREE.PerspectiveCamera(28, 1, 0.02, 200);
const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
const loader = new GLTFLoader()
  .setDRACOLoader(new DRACOLoader().setDecoderPath('/draco/'))
  .setMeshoptDecoder(MeshoptDecoder);

interface Column {
  scene: THREE.Scene;
  model?: THREE.Object3D;
  label: HTMLDivElement;
}
let columns: Column[] = [];
const state = { turn: false, wire: false };

function makeScene(size: number) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x6b6e74);
  scene.environment = envTex;
  const key = new THREE.DirectionalLight(0xffffff, 2.0);
  key.position.set(2, 4, 3);
  const fill = new THREE.HemisphereLight(0xdfe6ff, 0x3a3328, 0.6);
  const floor = new THREE.Mesh(
    new THREE.CircleGeometry(size * 0.8, 48),
    new THREE.MeshStandardMaterial({ color: 0x5a5a5a }),
  );
  floor.rotation.x = -Math.PI / 2;
  scene.add(key, fill, floor);
  return scene;
}

/** Scale the longest side to `size` metres, centre it, stand it on the floor. */
function place(model: THREE.Object3D, size: number) {
  model.updateMatrixWorld(true);
  const s = new THREE.Box3().setFromObject(model).getSize(new THREE.Vector3());
  model.scale.multiplyScalar(size / Math.max(s.x, s.y, s.z, 1e-6));
  model.updateMatrixWorld(true);
  const b = new THREE.Box3().setFromObject(model);
  const c = b.getCenter(new THREE.Vector3());
  model.position.x -= c.x;
  model.position.z -= c.z;
  model.position.y -= b.min.y;
}

function applyWire() {
  for (const col of columns)
    col.model?.traverse((m) => {
      const mat = (m as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
      if (mat && 'wireframe' in mat) mat.wireframe = state.wire;
    });
}

const fmtMB = (b: number) => `${(b / 1048576).toFixed(1)} MB`;
let token = 0;
async function show(item: Item) {
  const t = ++token;
  labels.innerHTML = '';
  columns = item.versions.map((v) => {
    const label = document.createElement('div');
    label.className = 'label';
    label.innerHTML = `<b>${v.name}</b><small>loading…</small>`;
    labels.appendChild(label);
    return { scene: makeScene(item.size), label };
  });
  labels.style.gridTemplateColumns = `repeat(${columns.length}, 1fr)`;
  document.querySelector('#title')!.textContent = item.name;
  pic.hidden = !item.pic;
  if (item.pic) pic.src = BASE + item.pic;
  resize();
  frame(item.size, item.size);
  await Promise.all(
    item.versions.map(async (v, k) => {
      const col = columns[k]!;
      try {
        const res = await fetch(BASE + v.file);
        if (!res.ok) throw new Error(`${res.status}`);
        const buf = await res.arrayBuffer();
        const gltf = await loader.parseAsync(buf, BASE);
        if (t !== token) return;
        place(gltf.scene, item.size);
        col.scene.add(gltf.scene);
        col.model = gltf.scene;
        let tris = 0;
        gltf.scene.traverse((m) => {
          const g = (m as THREE.Mesh).geometry as THREE.BufferGeometry | undefined;
          if (g) tris += (g.index ? g.index.count : g.attributes.position!.count) / 3;
        });
        col.label.innerHTML = `<b>${v.name}</b><small>${Math.round(tris).toLocaleString()} tris · ${fmtMB(buf.byteLength)}${v.note ? ' · ' + v.note : ''}</small>`;
      } catch (e) {
        if (t === token) col.label.innerHTML = `<b>${v.name}</b><small>missing (${String(e)})</small>`;
      }
    }),
  );
  if (t !== token) return;
  // Re-frame on the real sizes: tallest height and widest footprint over all loaded versions.
  let H = 0;
  let W = 0;
  for (const col of columns) {
    if (!col.model) continue;
    const s = new THREE.Box3().setFromObject(col.model).getSize(new THREE.Vector3());
    H = Math.max(H, s.y);
    W = Math.max(W, s.x, s.z);
  }
  if (H > 0) frame(H, W);
  applyWire();
}

/** Put the camera so an object H tall and W wide fills the column, seen slightly from above. */
function frame(H: number, W: number) {
  const tan = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const dist = Math.max(H / 2 / tan, W / 2 / (tan * camera.aspect)) * 1.25 + W / 2;
  const dir = new THREE.Vector3(0.25, 0.22, 1).normalize();
  controls.target.set(0, H * 0.48, 0);
  camera.position.copy(controls.target).addScaledVector(dir, dist);
  controls.update();
}

function resize() {
  const w = canvas.clientWidth;
  const hgt = canvas.clientHeight;
  renderer.setSize(w, hgt, false);
  camera.aspect = w / Math.max(1, columns.length) / hgt;
  camera.updateProjectionMatrix();
}
addEventListener('resize', resize);

renderer.setAnimationLoop(() => {
  controls.autoRotate = state.turn;
  controls.update();
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  const cw = w / Math.max(1, columns.length);
  columns.forEach((col, k) => {
    renderer.setViewport(k * cw, 0, cw, h);
    renderer.setScissor(k * cw, 0, cw, h);
    renderer.render(col.scene, camera);
  });
});

const toggle = (id: string, key: 'turn' | 'wire', after?: () => void) => {
  const b = document.querySelector<HTMLButtonElement>(id)!;
  b.onclick = () => {
    state[key] = !state[key];
    b.classList.toggle('on', state[key]);
    after?.();
  };
};
toggle('#turn', 'turn');
toggle('#wire', 'wire', applyWire);

const manifest: Manifest = await (await fetch(BASE + 'manifest.json')).json();
const list = document.querySelector<HTMLDivElement>('#list')!;
const links: { a: HTMLAnchorElement; item: Item }[] = [];
let current = 0;
const pick = (i: number) => {
  current = (i + links.length) % links.length;
  links.forEach((l, k) => l.a.classList.toggle('on', k === current));
  links[current]!.a.scrollIntoView({ block: 'nearest' });
  history.replaceState(null, '', '#' + links[current]!.item.id);
  void show(links[current]!.item);
};
for (const g of manifest.groups) {
  const h2 = document.createElement('h2');
  h2.textContent = g.name;
  list.appendChild(h2);
  for (const item of g.items) {
    const a = document.createElement('a');
    a.innerHTML = `${item.name} <small>${item.versions.length > 1 ? item.versions.length + ' versions' : ''}</small>`;
    const i = links.length;
    a.onclick = () => pick(i);
    list.appendChild(a);
    links.push({ a, item });
  }
}
document.querySelector<HTMLInputElement>('#filter')!.oninput = (e) => {
  const q = (e.target as HTMLInputElement).value.toLowerCase();
  for (const l of links) l.a.style.display = l.item.name.toLowerCase().includes(q) ? '' : 'none';
};
addEventListener('keydown', (e) => {
  if ((e.target as HTMLElement).tagName === 'INPUT') return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowRight') pick(current + 1);
  if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') pick(current - 1);
});
const fromHash = () => links.findIndex((l) => l.item.id === location.hash.slice(1));
addEventListener('hashchange', () => {
  const i = fromHash();
  if (i >= 0 && i !== current) pick(i);
});
const start = fromHash();
pick(start >= 0 ? start : 0);
