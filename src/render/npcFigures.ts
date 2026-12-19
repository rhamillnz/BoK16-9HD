import * as THREE from 'three/webgpu';
import { positionLocal, sin, smoothstep, time, vec3 } from 'three/tsl';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { clone as cloneSkinned } from 'three/addons/utils/SkeletonUtils.js';
import { figureFill, loadPartyModel, namedModelName, PARTY_SCALE } from './fighterModels';
import { pbrRockRequested } from './pbrRock';
import { npcPlacement, npcVariant, type ClothingColors, type NpcVariant } from '../game/npcLook';
import type { EncounterRunner } from '../game/encounterRunner';
import type { PlacedEncounter } from '../world/encounters';
import { WORLD_SCALE } from './zoneScene';
import { EYE_HEIGHT } from '../world/partyController';

/**
 * Standing figures for the NPCs of dialogue encounters, so there is someone to look at when they talk.
 * A figure appears while its encounter can still fire and stays while the party is near after it
 * fired (the dialogue is open), then goes. Models: public/models/npc/npc_<variant>.glb, built by
 * tools/blender/build_bodies.py from art/jobs/npcs.json; the clothing parts are materials named
 * `tint_*` that are multiplied with colours taken from the actor's portrait. Named characters (Brother Marc ...)
 * use their own rigged model instead (public/models/named/), playing its idle animation at their true size.
 */

/** Figures further away than this (BaK units) are hidden. */
export const NPC_SHOW_DISTANCE = 22000;
/** Height of the human figure models (npc_man, npc_guard...) in model units. */
export const NPC_MODEL_HEIGHT = 3.2;
/**
 * Scale from model units to render units: a human's eyes (about 93% of their height) meet the party's eye
 * height. The models were built about 2.5x too tall, which left the party looking at their knees.
 */
export const NPC_SCALE = EYE_HEIGHT / WORLD_SCALE / (0.93 * NPC_MODEL_HEIGHT);
/** A figure whose encounter has fired stays while the party is this close (BaK units). */
export const NPC_LINGER_DISTANCE = 4000;

interface Figure {
  encounter: PlacedEncounter;
  /** BaK position the figure stands at. */
  x: number;
  y: number;
  object: THREE.Object3D;
  /** The encounter fired and the party is still near: keep the figure until it walks away. */
  lingering: boolean;
  gone: boolean;
  /** Plays a named character's idle animation. */
  mixer?: THREE.AnimationMixer;
  idle?: THREE.AnimationAction;
  walk?: THREE.AnimationAction;
  /** Where the figure is walking to (BaK units) after its dialogue fired; cleared on arrival. */
  goal?: { x: number; y: number };
}

/** A figure whose dialogue fired walks to this far in front of the party (BaK units)... */
export const NPC_APPROACH_STOP = 550;
/** ...starting from no further away than this, so it arrives while its first lines are still up... */
export const NPC_APPROACH_START = 5000;
/** ...at this speed (BaK units a second). */
export const NPC_APPROACH_SPEED = 2000;

/**
 * Where a figure standing at (`fx`, `fy`) walks from and to when its dialogue fires with the party at
 * (`px`, `py`) facing `heading8` (0 = north, counter-clockwise, 256 to the turn): to a spot just in front of
 * the party, from where it stood or, when that is far off, from `NPC_APPROACH_START` away on the same line.
 */
export function npcApproach(
  fx: number,
  fy: number,
  px: number,
  py: number,
  heading8: number,
): { from: { x: number; y: number }; to: { x: number; y: number } } {
  const a = (heading8 * Math.PI * 2) / 256;
  const to = { x: px - Math.sin(a) * NPC_APPROACH_STOP, y: py + Math.cos(a) * NPC_APPROACH_STOP };
  const dx = fx - to.x;
  const dy = fy - to.y;
  const d = Math.hypot(dx, dy);
  if (d <= NPC_APPROACH_START) return { from: { x: fx, y: fy }, to };
  const k = NPC_APPROACH_START / d;
  return { from: { x: to.x + dx * k, y: to.y + dy * k }, to };
}

/**
 * A node copy of a model material with a gentle idle: the body leans from side to side (weight shift)
 * and the chest breathes, both growing with height so the feet stay put. `phase` desynchronises figures.
 */
function idleMaterial(
  m: THREE.MeshStandardMaterial,
  rgb: readonly [number, number, number] | undefined,
  phase: number,
  height: number,
): THREE.MeshStandardNodeMaterial {
  const out = new THREE.MeshStandardNodeMaterial({
    map: m.map,
    color: m.color,
    roughness: 0.85,
    metalness: 0,
    side: m.side,
    transparent: m.transparent,
    alphaTest: m.alphaTest,
  });
  out.name = m.name;
  if (rgb) out.color.setRGB(rgb[0], rgb[1], rgb[2], THREE.SRGBColorSpace);
  if (pbrRockRequested()) figureFill(out);
  const h = positionLocal.y.div(height).clamp(0, 1);
  const lean = h.mul(h);
  const breath = sin(time.mul(1.6).add(phase))
    .mul(0.012)
    .mul(smoothstep(0.35, 0.7, h))
    .add(1);
  out.positionNode = vec3(
    positionLocal.x.add(sin(time.mul(0.7).add(phase)).mul(0.05).mul(lean)),
    positionLocal.y.mul(breath),
    positionLocal.z.add(
      sin(time.mul(0.5).add(phase * 1.7))
        .mul(0.025)
        .mul(lean),
    ),
  );
  return out;
}

const PRIMARY_PARTS = new Set(['tint_body', 'tint_arms', 'tint_head_hood']);

export class NpcFigures {
  readonly group = new THREE.Group();
  private readonly models = new Map<NpcVariant, Promise<THREE.Object3D | undefined>>();
  private runner: EncounterRunner | undefined;
  private figures: Figure[] = [];
  private generation = 0;
  private lastTime: number | undefined;

  constructor(
    scene: THREE.Scene,
    private readonly colors: (actor: number) => ClothingColors | undefined,
    private readonly baseUrl = '/models/npc/',
  ) {
    this.group.name = 'npcFigures';
    scene.add(this.group);
  }

  /** Number of figures currently drawn. */
  get visibleCount(): number {
    return this.figures.filter((f) => f.object.visible).length;
  }

  private model(variant: NpcVariant): Promise<THREE.Object3D | undefined> {
    let p = this.models.get(variant);
    if (!p) {
      p = new GLTFLoader()
        .loadAsync(`${this.baseUrl}npc_${variant}.glb`)
        .then((g) => g.scene)
        .catch((err) => {
          console.warn(`NPC model ${variant} failed:`, err);
          return undefined;
        });
      this.models.set(variant, p);
    }
    return p;
  }

  private clear(): void {
    this.generation++;
    for (const f of this.figures) {
      // A named model's clone shares its materials with the cached model: keep them.
      if (f.mixer) f.mixer.stopAllAction();
      else
        f.object.traverse((o) => {
          const mat = (o as THREE.Mesh).material;
          for (const m of Array.isArray(mat) ? mat : mat ? [mat] : []) m.dispose();
        });
      this.group.remove(f.object);
    }
    this.figures = [];
  }

  private async build(
    runner: EncounterRunner,
    getHeight: (x: number, y: number) => number,
    roads: () => readonly (readonly [number, number])[],
  ): Promise<void> {
    const gen = this.generation;
    const roadPoints = roads();
    for (const npc of runner.npcEncounters()) {
      const named = namedModelName(npc.actor);
      if (named) {
        const gltf = await loadPartyModel(named, `${this.baseUrl}../named/`);
        if (gen !== this.generation) return;
        if (gltf) {
          const object = cloneSkinned(gltf.scene);
          object.traverse((o) => {
            if ((o as THREE.Mesh).isMesh) {
              o.castShadow = true;
              o.frustumCulled = false;
            }
          });
          const mixer = new THREE.AnimationMixer(object);
          const idle = gltf.animations.find((c) => c.name === 'idle');
          const walk = gltf.animations.find((c) => c.name === 'walk');
          if (idle) mixer.clipAction(idle).play();
          mixer.update(((npc.actor * 0.37) % 1) * (idle?.duration ?? 1));
          const at = npcPlacement(npc.encounter, roadPoints);
          object.position.set(at.x / WORLD_SCALE, getHeight(at.x, at.y) / WORLD_SCALE, -at.y / WORLD_SCALE);
          object.scale.setScalar(PARTY_SCALE);
          object.visible = false;
          this.group.add(object);
          this.figures.push({
            encounter: npc.encounter,
            x: at.x,
            y: at.y,
            object,
            lingering: false,
            gone: false,
            mixer,
            idle: idle && mixer.clipAction(idle),
            walk: walk && mixer.clipAction(walk),
          });
          continue;
        }
      }
      const template = await this.model(npcVariant(npc.name));
      if (!template || gen !== this.generation) return;
      const object = template.clone(true);
      const palette = this.colors(npc.actor);
      const phase = (npc.actor * 2.399) % (Math.PI * 2);
      const height = new THREE.Box3().setFromObject(object).max.y || 3;
      object.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        mesh.castShadow = true;
        const convert = (m: THREE.Material): THREE.Material => {
          const rgb = PRIMARY_PARTS.has(m.name)
            ? palette?.primary
            : m.name === 'tint_legs'
              ? palette?.secondary
              : undefined;
          return idleMaterial(m as THREE.MeshStandardMaterial, rgb, phase, height);
        };
        mesh.material = Array.isArray(mesh.material) ? mesh.material.map(convert) : convert(mesh.material);
      });
      const at = npcPlacement(npc.encounter, roadPoints);
      object.position.set(at.x / WORLD_SCALE, getHeight(at.x, at.y) / WORLD_SCALE, -at.y / WORLD_SCALE);
      object.scale.setScalar(NPC_SCALE);
      object.visible = false;
      this.group.add(object);
      this.figures.push({ encounter: npc.encounter, x: at.x, y: at.y, object, lingering: false, gone: false });
    }
  }

  /**
   * The dialogue of `encounter` has just fired with the party at (`partyX`, `partyY`) facing `heading8`: its
   * figure comes over to stand in front of the party, wherever on the trigger line the party crossed it.
   */
  approach(encounter: PlacedEncounter, partyX: number, partyY: number, heading8: number): void {
    const f = this.figures.find((x) => x.encounter === encounter && !x.gone);
    if (!f) return;
    const { from, to } = npcApproach(f.x, f.y, partyX, partyY, heading8);
    f.x = from.x;
    f.y = from.y;
    f.goal = to;
    f.lingering = true;
    if (f.walk && f.idle) {
      f.idle.stop();
      f.walk.reset().play();
    }
  }

  /** Call every frame with the zone's encounter runner (a new one means a new zone or chapter). */
  update(
    runner: EncounterRunner,
    getHeight: (x: number, y: number) => number,
    roads: () => readonly (readonly [number, number])[],
    partyX: number,
    partyY: number,
  ): void {
    if (runner !== this.runner) {
      this.runner = runner;
      this.clear();
      void this.build(runner, getHeight, roads);
    }
    const now = performance.now() / 1000;
    const dt = this.lastTime === undefined ? 0 : Math.min(0.1, now - this.lastTime);
    this.lastTime = now;
    for (const f of this.figures) {
      if (f.gone) continue;
      let walking = false;
      if (f.goal) {
        // Walking over to the party: a step towards the goal, feet on the ground.
        const gx = f.goal.x - f.x;
        const gy = f.goal.y - f.y;
        const left = Math.hypot(gx, gy);
        const step = NPC_APPROACH_SPEED * dt;
        if (left <= step) {
          f.x = f.goal.x;
          f.y = f.goal.y;
          f.goal = undefined;
          if (f.walk && f.idle) {
            f.walk.stop();
            f.idle.reset().play();
          }
        } else {
          f.x += (gx / left) * step;
          f.y += (gy / left) * step;
          walking = true;
          f.object.rotation.y = Math.atan2(gx, -gy);
        }
        // Models without a walk clip bob along instead of gliding.
        const bob = walking && !f.walk ? Math.abs(Math.sin(now * 9)) * 0.05 : 0;
        f.object.position.set(f.x / WORLD_SCALE, getHeight(f.x, f.y) / WORLD_SCALE + bob, -f.y / WORLD_SCALE);
      }
      const dx = partyX - f.x;
      const dy = partyY - f.y;
      const dist = Math.hypot(dx, dy);
      const pending = runner.isPending(f.encounter);
      if (!pending && f.object.visible) f.lingering = true;
      if (f.lingering && !f.goal && dist > NPC_LINGER_DISTANCE) {
        f.gone = true;
        f.object.visible = false;
        continue;
      }
      f.object.visible = (pending || f.lingering) && dist < NPC_SHOW_DISTANCE;
      // The models face +Z (south); turn towards the party, in render space z = -y.
      if (f.object.visible) {
        if (!walking) f.object.rotation.y = Math.atan2(dx, -dy);
        f.mixer?.update(dt);
      }
    }
  }
}
