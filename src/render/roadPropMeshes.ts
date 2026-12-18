import * as THREE from 'three/webgpu';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { float } from 'three/tsl';
import { hash2 } from './grassMath';
import { loadRockMaps, triplanar } from './pbrRock';
import { FENCE_LENGTH, type RoadProp, type RoadPropKind } from './roadProps';

/**
 * Meshes for the road props (roadProps.ts): small procedural models, one instanced mesh per kind and material,
 * with world-space (triplanar) Tatami textures so they need no UV work: old_wood fences and shrine roofs,
 * dressed_stone milestones and shrines, hedge_leaves hedges.
 */

function box(w: number, h: number, d: number, x: number, y: number, z: number, rx = 0): THREE.BufferGeometry {
  const g = new THREE.BoxGeometry(w, h, d);
  if (rx) g.rotateX(rx);
  return g.translate(x, y, z);
}

/** Two rails across three posts, set into the ground; local +x along the road. */
export function fenceGeometry(): THREE.BufferGeometry {
  const half = FENCE_LENGTH / 2;
  const parts = [-half + 0.06, 0, half - 0.06].map((x) => box(0.11, 1.08, 0.11, x, 0.46, 0));
  parts.push(
    box(FENCE_LENGTH + 0.05, 0.075, 0.05, 0, 0.42, 0.075),
    box(FENCE_LENGTH + 0.05, 0.075, 0.05, 0, 0.78, 0.075),
  );
  return mergeGeometries(parts)!;
}

/** A clipped hedge: a subdivided box with a rounded top and lumpy sides (displaced by position, so no cracks). */
export function hedgeGeometry(): THREE.BufferGeometry {
  const w = FENCE_LENGTH + 0.2;
  const h = 1.3;
  const d = 1;
  const g = new THREE.BoxGeometry(w, h, d, 12, 6, 4).translate(0, h / 2 - 0.1, 0);
  const p = g.getAttribute('position');
  const v = new THREE.Vector3();
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i);
    // Round the top edges in towards the middle.
    const top = Math.max(0, (v.y - (h - 0.5)) / 0.4);
    v.z *= 1 - 0.28 * top * top;
    v.x *= 1 - 0.04 * top * top;
    const lump =
      0.06 * Math.sin(v.x * 3.1 + v.y * 1.7) * Math.sin(v.z * 4.3 + v.y * 2.9) +
      0.04 * Math.sin(v.x * 7.7 - v.z * 5.3 + v.y * 6.1);
    const out = new THREE.Vector3(v.x / (w / 2), 0, v.z / (d / 2));
    if (v.y > 0.05) {
      out.y = 0.6;
      out.normalize();
      v.addScaledVector(out, lump);
    }
    p.setXYZ(i, v.x, v.y, v.z);
  }
  g.computeVertexNormals();
  return g;
}

/** A dressed stone post with a rounded head, half sunk. */
export function milestoneGeometry(): THREE.BufferGeometry {
  const head = new THREE.CylinderGeometry(0.18, 0.18, 0.2, 14, 1, false, 0, Math.PI)
    .rotateZ(Math.PI / 2)
    .rotateX(Math.PI / 2);
  return mergeGeometries([box(0.36, 0.62, 0.2, 0, 0.23, 0), head.translate(0, 0.54, 0)])!;
}

/** Wayside shrine: stone plinth, pillar and capstone, and (separately, in wood) a little pitched roof. */
export function shrineGeometry(): { stone: THREE.BufferGeometry; wood: THREE.BufferGeometry } {
  const stone = mergeGeometries([
    box(0.8, 0.35, 0.8, 0, 0.12, 0),
    box(0.34, 1.1, 0.3, 0, 0.85, 0),
    box(0.5, 0.12, 0.44, 0, 1.46, 0),
  ])!;
  const wood = mergeGeometries([
    box(0.6, 0.05, 0.36, 0, 1.66, 0.12, 0.55),
    box(0.6, 0.05, 0.36, 0, 1.66, -0.12, -0.55),
    box(0.3, 0.18, 0.04, 0, 1.08, 0.17),
  ])!;
  return { stone, wood };
}

const mapsCache = new Map<string, THREE.MeshStandardNodeMaterial>();

/** A triplanar material from public/materials/<name>, `tile` world units per repeat, with optional bounce glow. */
function propMaterial(name: string, tile: number, glow = 0): THREE.MeshStandardNodeMaterial {
  const key = `${name}|${tile}|${glow}`;
  let m = mapsCache.get(key);
  if (m) return m;
  const maps = loadRockMaps(name);
  m = new THREE.MeshStandardNodeMaterial({ name: `prop:${name}`, roughness: 0.9, metalness: 0 });
  const colour = triplanar(maps.basecolor, tile);
  m.colorNode = colour;
  m.roughnessNode = triplanar(maps.roughness, tile).r;
  if (glow) m.emissiveNode = colour.rgb.mul(float(glow));
  mapsCache.set(key, m);
  return m;
}

export function propMaterials(): Record<'wood' | 'stone' | 'hedge', THREE.MeshStandardNodeMaterial> {
  return {
    wood: propMaterial('old_wood', 1.4),
    stone: propMaterial('dressed_stone', 1.6),
    hedge: propMaterial('hedge_leaves', 1.2, 0.12),
  };
}

/** Instanced meshes for `props`, each standing on `height` (render units), slightly sunk. */
export function roadPropMeshes(
  props: readonly RoadProp[],
  height: (x: number, z: number) => number,
  mats: Record<'wood' | 'stone' | 'hedge', THREE.Material> = propMaterials(),
): THREE.InstancedMesh[] {
  const shrine = shrineGeometry();
  const parts: Record<RoadPropKind, [THREE.BufferGeometry, THREE.Material][]> = {
    fence: [[fenceGeometry(), mats.wood]],
    hedge: [[hedgeGeometry(), mats.hedge]],
    milestone: [[milestoneGeometry(), mats.stone]],
    shrine: [
      [shrine.stone, mats.stone],
      [shrine.wood, mats.wood],
    ],
  };
  const out: THREE.InstancedMesh[] = [];
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  const pos = new THREE.Vector3();
  const scale = new THREE.Vector3();
  const tint = new THREE.Color();
  for (const kind of Object.keys(parts) as RoadPropKind[]) {
    const list = props.filter((p) => p.kind === kind);
    if (!list.length) continue;
    for (const [geometry, material] of parts[kind]) {
      const mesh = new THREE.InstancedMesh(geometry, material, list.length);
      mesh.name = `roadprop:${kind}`;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      list.forEach((p, i) => {
        const r = (s: number) => hash2(Math.round(p.x * 10), Math.round(p.z * 10), s);
        // A little lean and size variation; milestones and shrines lean more with age.
        const lean = kind === 'fence' || kind === 'hedge' ? 0.02 : 0.05;
        q.setFromAxisAngle(up, p.angle).multiply(
          new THREE.Quaternion().setFromEuler(new THREE.Euler((r(1) - 0.5) * lean * 2, 0, (r(2) - 0.5) * lean * 2)),
        );
        const s = kind === 'hedge' ? 0.9 + r(3) * 0.25 : 0.92 + r(3) * 0.16;
        scale.set(1, s, kind === 'hedge' ? s : 1);
        pos.set(p.x, height(p.x, p.z) - 0.04, p.z);
        mesh.setMatrixAt(i, m.compose(pos, q, scale));
        const tone = 0.85 + r(4) * 0.3;
        mesh.setColorAt(i, tint.setRGB(tone, tone * (0.97 + r(5) * 0.06), tone * 0.97));
      });
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
      out.push(mesh);
    }
  }
  return out;
}
