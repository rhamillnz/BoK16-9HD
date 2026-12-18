import * as THREE from 'three/webgpu';
import { attribute, cos, diffuseColor, positionLocal, sin, time, vec3 } from 'three/tsl';
import { WIND_DIR, gustNode } from './windField';

/** Sway of a leaf card at full weight and flexibility, in world units. */
export const LEAF_SWAY = 0.14;
/** Extra downwind push of a leaf card at full weight in a full gust (windField.ts). */
export const LEAF_GUST = 0.35;
/** Leaves catch some of the sky through themselves: this share of their colour is added back unlit. */
export const LEAF_GLOW = 0.32;

const converted = new WeakMap<THREE.Material, THREE.Material>();
const convertedColoured = new WeakMap<THREE.Material, THREE.Material>();

/**
 * The material a TreeGen plant (?pbr=1) is drawn with: its own maps, but no metalness (the exported ORM's blue
 * channel is not metal for these) and none of its vertex colours or baked occlusion, which turned crowns near-black
 * under the zone's light. Leaf cards are matte, and (meshes with TreeGen's `_wind` attribute: base-to-tip weight,
 * phase, flexibility) sway in a slow wind whose phase drifts across the world, so neighbouring trees move together.
 */
export function treeGenMaterial(
  src: THREE.MeshStandardMaterial,
  leaves: boolean,
  vertexColors = false,
): THREE.MeshStandardNodeMaterial {
  const m = new THREE.MeshStandardNodeMaterial({
    name: `tg:${src.name}`,
    // Ground flora (TreeGen's close-up plant meshes) carry their colours per vertex; trees and shrubs do not.
    vertexColors,
    map: src.map,
    // Leaf cards stay matte and unbumped: holly's glossy roughness map and the cards' normal maps read black
    // from the game camera's height.
    normalMap: leaves ? null : src.normalMap,
    roughnessMap: leaves ? null : src.roughnessMap,
    roughness: leaves ? 0.85 : 1,
    metalness: 0,
    alphaTest: src.alphaTest,
    side: THREE.DoubleSide,
  });
  if (!leaves) return m;
  const wind = attribute<'vec4'>('_wind', 'vec4');
  const p = positionLocal;
  const phase = wind.y.mul(6.283).add(p.x.add(p.z).mul(0.06));
  const t = time;
  const amp = wind.x.mul(wind.z.mul(0.7).add(0.3)).mul(LEAF_SWAY);
  const sway = vec3(
    sin(t.mul(1.3).add(phase)),
    sin(t.mul(2.1).add(phase.mul(1.7))).mul(0.35),
    cos(t.mul(1.1).add(phase)),
  );
  const gust = gustNode(p.x, p.z, t).mul(wind.x).mul(LEAF_GUST);
  m.positionNode = p.add(sway.mul(amp)).add(vec3(gust.mul(WIND_DIR[0]), gust.mul(-0.15), gust.mul(WIND_DIR[1])));
  m.emissiveNode = diffuseColor.rgb.mul(LEAF_GLOW);
  return m;
}

/**
 * Swaps every mesh of a loaded TreeGen scene to {@link treeGenMaterial} (shared per source material); `vertexColors`
 * for the ground flora, whose colours are per vertex.
 */
export function useTreeGenMaterials(scene: THREE.Object3D, vertexColors = false): void {
  const cache = vertexColors ? convertedColoured : converted;
  scene.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (!mesh.isMesh) return;
    const leaves = !!mesh.geometry.getAttribute('_wind');
    const swap = (mat: THREE.Material): THREE.Material => {
      let out = cache.get(mat);
      if (!out) {
        out = treeGenMaterial(
          mat as THREE.MeshStandardMaterial,
          leaves,
          vertexColors && !!mesh.geometry.getAttribute('color'),
        );
        cache.set(mat, out);
      }
      return out;
    };
    mesh.material = Array.isArray(mesh.material) ? mesh.material.map(swap) : swap(mesh.material);
  });
}
