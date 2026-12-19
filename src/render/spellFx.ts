import * as THREE from 'three/webgpu';
import { abs, dot, float, materialOpacity, normalView, positionViewDirection, pow } from 'three/tsl';
import type { CastKind } from '../combat/battle';
import type { HitEffect } from '../combat/rules';
import type { SpellLook } from './spellLooks';

/**
 * What a spell looks like in a fight: a glowing orb that leaves the caster's hands and flies to a hostile
 * target, bursting there; a ring of light rising round whoever a friendly spell touches. Colours follow the
 * spell's kind (fire spells by name). Times are seconds after the cast event, matched to the cast clip's
 * release and the target's flinch.
 */

/** Light (candela) per unit of a look's `flash`. */
const FLASH_CANDELA = 12;

/** When the orb leaves the hands, and how long it flies. */
export const RELEASE = 0.35;
export const FLIGHT = 0.35;
/** Height of the hands and of a target's chest above the ground, render units. */
const HAND_HEIGHT = 0.9;
const CHEST_HEIGHT = 0.8;

const KIND_COLORS: Record<CastKind, number> = {
  damage: 0x9a6bff,
  heal: 0x5dff7a,
  hold: 0x9fd8ff,
  ward: 0xffd45a,
  drain: 0xb0204a,
  push: 0xf2f2ff,
  pull: 0xf2f2ff,
  silence: 0x8a7ab8,
  banish: 0xfff2c0,
  mirror: 0xd8e4ff,
  summon: 0x4fe0d0,
};

/** The colour of a spell's light. */
export function spellColor(kind: CastKind, name: string): number {
  if (kind === 'damage' && /flame|fire|dragon|brimstone|skyfire/i.test(name)) return 0xff7a24;
  return KIND_COLORS[kind] ?? 0xffffff;
}

interface Effect {
  object: THREE.Object3D;
  material: THREE.Material | THREE.Material[];
  /** Seconds since spawn (negative while waiting for its delay). */
  t: number;
  duration: number;
  update(e: Effect, k: number): void;
}

function shared<T extends THREE.BufferGeometry>(g: T): T {
  g.userData.shared = true;
  return g;
}

function disposeAll(e: Effect): void {
  for (const m of Array.isArray(e.material) ? e.material : [e.material]) m.dispose();
  // Geometry made for one effect (beams, vines, bolts) goes with it; shared shapes are flagged to stay.
  e.object.traverse((o) => {
    const g = (o as THREE.Mesh).geometry;
    if (g && !g.userData.shared) g.dispose();
  });
}

function glowMaterial(color: number, soft = false, dark = false): THREE.MeshBasicNodeMaterial {
  const m = new THREE.MeshBasicNodeMaterial({ color, transparent: true, depthWrite: false });
  m.blending = dark ? THREE.NormalBlending : THREE.AdditiveBlending;
  m.toneMapped = false;
  // Soft: brightest where the surface faces the eye, fading to nothing at the outline, so a ball of light has no rim.
  if (soft) m.opacityNode = materialOpacity.mul(pow(abs(dot(normalView, positionViewDirection)), float(2)));
  return m;
}

export class SpellFx {
  readonly group = new THREE.Group();
  private effects: Effect[] = [];
  private readonly sphere = shared(new THREE.SphereGeometry(0.14, 16, 12));
  private readonly ring = shared(new THREE.TorusGeometry(0.45, 0.03, 8, 40));
  /** Spark particles: a small low-poly ball, drawn additively so they read as points of light. */
  private readonly mote = shared(new THREE.IcosahedronGeometry(0.075, 1));
  private readonly shard = shared(new THREE.ConeGeometry(0.09, 0.7, 5).translate(0, 0.35, 0));
  private readonly flat = shared(new THREE.RingGeometry(0.85, 1, 64).rotateX(-Math.PI / 2));
  private readonly dome = shared(new THREE.SphereGeometry(1, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2));
  private readonly tube = shared(new THREE.CylinderGeometry(1, 1, 1, 24, 1, true).translate(0, 0.5, 0));
  private readonly lattice = shared(new THREE.SphereGeometry(1, 12, 5, 0, Math.PI * 2, 0, Math.PI / 2));
  private readonly link = shared(new THREE.TorusGeometry(0.11, 0.025, 6, 12));
  private readonly pane = shared(new THREE.BoxGeometry(0.28, 1, 0.02).translate(0, 0.5, 0));
  /** One light the spells share: it takes the colour and place of the brightest flash. */
  readonly light = new THREE.PointLight(0xffffff, 0, 12, 2);
  private flashLevel = 0;
  /** While a dark look is being built: its glows are drawn as smoke (normal blending) instead of light. */
  private darkCast = false;

  constructor() {
    this.group.name = 'spellFx';
    this.light.visible = false;
    this.group.add(this.light);
  }

  /** Effects still playing. */
  get active(): number {
    return this.effects.length;
  }

  private add(
    object: THREE.Object3D,
    material: THREE.Material | THREE.Material[],
    delay: number,
    duration: number,
    update: Effect['update'],
  ): void {
    object.visible = false;
    this.group.add(object);
    this.effects.push({ object, material, t: -delay, duration, update });
  }

  /** An orb from the caster's hands to the target; `burst` flares where it lands (false for a miss). */
  bolt(from: THREE.Vector3, to: THREE.Vector3, color: number, burst = true): void {
    const a = from.clone().add(new THREE.Vector3(0, HAND_HEIGHT, 0));
    const b = to.clone().add(new THREE.Vector3(0, CHEST_HEIGHT, 0));
    const mat = glowMaterial(color);
    const orb = new THREE.Mesh(this.sphere, mat);
    this.add(orb, mat, RELEASE, FLIGHT, (e, k) => {
      e.object.position.lerpVectors(a, b, k);
      // A low arc, and a pulse as it flies.
      e.object.position.y += Math.sin(k * Math.PI) * 0.25;
      e.object.scale.setScalar(1 + 0.3 * Math.sin(k * Math.PI * 6));
      // A miss fades as it goes.
      mat.opacity = burst ? 1 : 1 - k;
    });
    if (burst) this.burst(to, color, RELEASE + FLIGHT);
  }

  /** A flare of light at a fighter. */
  burst(at: THREE.Vector3, color: number, delay = RELEASE + FLIGHT): void {
    const p = at.clone().add(new THREE.Vector3(0, CHEST_HEIGHT, 0));
    const mat = glowMaterial(color);
    const flare = new THREE.Mesh(this.sphere, mat);
    flare.position.copy(p);
    this.add(flare, mat, delay, 0.35, (e, k) => {
      e.object.scale.setScalar(1 + 4 * k);
      mat.opacity = 1 - k;
    });
  }

  /**
   * Sparks thrown off a struck fighter: `fall` pulls them down (embers); without it they hang and twinkle (frost).
   */
  sparks(at: THREE.Vector3, color: number, delay: number, fall: boolean, count = 14): void {
    const p = at.clone().add(new THREE.Vector3(0, CHEST_HEIGHT, 0));
    for (let i = 0; i < count; i++) {
      const mat = glowMaterial(color);
      const spark = new THREE.Mesh(this.sphere, mat);
      const a = (i / count) * Math.PI * 2 + i * 0.7;
      const v = new THREE.Vector3(Math.cos(a), 0.6 + (0.8 * ((i * 37) % 10)) / 10, Math.sin(a)).multiplyScalar(
        fall ? 1.6 : 0.7,
      );
      this.add(spark, mat, delay, fall ? 0.5 : 0.8, (e, k) => {
        const t = k * (fall ? 0.5 : 0.8);
        e.object.position.set(p.x + v.x * t, p.y + v.y * t - (fall ? 4.5 * t * t : 0), p.z + v.z * t);
        e.object.scale.setScalar(fall ? 0.25 * (1 - k) : 0.2 * (0.5 + 0.5 * Math.sin(k * 30 + i)));
        mat.opacity = 1 - k;
      });
    }
  }

  /** A soft glow swelling round a struck fighter (a blessed blade). */
  glow(at: THREE.Vector3, color: number, delay: number): void {
    const p = at.clone().add(new THREE.Vector3(0, CHEST_HEIGHT, 0));
    const mat = glowMaterial(color);
    const g = new THREE.Mesh(this.sphere, mat);
    g.position.copy(p);
    this.add(g, mat, delay, 0.6, (e, k) => {
      e.object.scale.setScalar(2 + 4 * Math.sin(k * Math.PI));
      mat.opacity = 0.45 * Math.sin(k * Math.PI);
    });
  }

  /** What a landed enchanted or poisoned blow shows (manual): a green flash, red sparks, a blue sparkle, a glow. */
  hit(effect: HitEffect, at: THREE.Vector3, delay: number): void {
    if (effect === 'poison') this.burst(at, 0x3dff4a, delay);
    else if (effect === 'flame') this.sparks(at, 0xff4a1a, delay, true);
    else if (effect === 'frost') this.sparks(at, 0x8fd0ff, delay, false);
    else this.glow(at, effect === 'holy' ? 0x6fa8ff : 0xffffff, delay);
  }

  /** A ring of light rising round a fighter (a friendly spell). */
  aura(at: THREE.Vector3, color: number, delay = RELEASE): void {
    const mat = glowMaterial(color);
    const ring = new THREE.Mesh(this.ring, mat);
    ring.rotation.x = -Math.PI / 2;
    this.add(ring, mat, delay, 0.8, (e, k) => {
      e.object.position.set(at.x, at.y + 0.1 + 1.3 * k, at.z);
      e.object.scale.setScalar(1 - 0.4 * k);
      mat.opacity = Math.sin(k * Math.PI);
    });
  }

  /** Light gathering at the caster's hands while the spell is spoken. */
  gather(at: THREE.Vector3, color: number): void {
    const p = at.clone().add(new THREE.Vector3(0, HAND_HEIGHT, 0));
    const mat = glowMaterial(color);
    const glow = new THREE.Mesh(this.sphere, mat);
    glow.position.copy(p);
    this.add(glow, mat, 0, RELEASE, (e, k) => {
      e.object.scale.setScalar(0.3 + 0.9 * k);
      mat.opacity = 0.4 + 0.6 * k;
    });
  }

  /** Lights the scene round `at` with the spell's colour for a moment (the brightest flash this frame wins). */
  private flash(at: THREE.Vector3, color: number, peak: number, delay: number, duration: number): void {
    if (peak <= 0) return;
    const holder = new THREE.Object3D();
    this.add(holder, [], delay, duration, (_e, k) => {
      const level = peak * (k < 0.12 ? k / 0.12 : Math.pow(1 - (k - 0.12) / 0.88, 2));
      if (level > this.flashLevel) {
        this.flashLevel = level;
        this.light.color.setHex(color);
        // Physical units: a few candela per unit of `flash` reads as a lit patch of ground at combat distance.
        this.light.intensity = level * FLASH_CANDELA;
        this.light.position.set(at.x, at.y + 1.2, at.z);
      }
    });
  }

  /**
   * `count` glowing motes, placed each frame by `place(i, k, out)` (which also returns the mote's size; 0 hides it).
   * One instanced mesh, so a shower of hundreds costs one draw.
   */
  private motes(
    count: number,
    color: number,
    core: number,
    delay: number,
    duration: number,
    place: (i: number, k: number, out: THREE.Vector3) => number,
  ): void {
    // Soft-edged, so a cloud of motes reads as glowing haze and sparks rather than beads.
    const mat = glowMaterial(0xffffff, true, this.darkCast);
    if (this.darkCast) mat.opacity = 0.75;
    const mesh = new THREE.InstancedMesh(this.mote, mat, count);
    mesh.frustumCulled = false;
    const a = new THREE.Color(color);
    const b = new THREE.Color(core);
    const c = new THREE.Color();
    for (let i = 0; i < count; i++) mesh.setColorAt(i, c.copy(a).lerp(b, ((i * 0.618) % 1) * 0.7));
    const m = new THREE.Matrix4();
    const p = new THREE.Vector3();
    this.add(mesh, mat, delay, duration, (_e, k) => {
      for (let i = 0; i < count; i++) {
        // Sizes vary from mote to mote (0.45 to 1.35 of what `place` asks for).
        const size = Math.max(0, place(i, k, p)) * (0.45 + ((i * 0.7548) % 1) * 0.9);
        m.makeScale(size, size, size).setPosition(p);
        mesh.setMatrixAt(i, m);
      }
      mesh.instanceMatrix.needsUpdate = true;
    });
  }

  /** A mesh of one of the shared shapes, glowing in `color`, animated by `update`. */
  private shape(
    geometry: THREE.BufferGeometry,
    color: number,
    delay: number,
    duration: number,
    update: (o: THREE.Mesh, k: number, mat: THREE.MeshBasicNodeMaterial) => void,
    side: THREE.Side = THREE.FrontSide,
  ): void {
    const soft = geometry === this.sphere || geometry === this.dome || geometry === this.tube;
    const mat = glowMaterial(color, soft, this.darkCast);
    mat.side = side;
    if (geometry === this.lattice) mat.wireframe = true;
    const mesh = new THREE.Mesh(geometry, mat);
    this.add(mesh, mat, delay, duration, (e, k) => update(e.object as THREE.Mesh, k, mat));
  }

  /**
   * A whole cast in the look of `look`: the gathering at the caster's hands, the way the magic travels and what it
   * does where it lands (on `to` and on every other fighter in `also`). `landed` false: the spell fizzles out.
   */
  cast(
    look: SpellLook,
    from: THREE.Vector3,
    to: THREE.Vector3,
    also: readonly THREE.Vector3[] = [],
    landed = true,
  ): void {
    this.darkCast = !!look.dark;
    try {
      this.castParts(look, from, to, also, landed);
    } finally {
      this.darkCast = false;
    }
  }

  private castParts(
    look: SpellLook,
    from: THREE.Vector3,
    to: THREE.Vector3,
    also: readonly THREE.Vector3[],
    landed: boolean,
  ): void {
    const core = look.core ?? new THREE.Color(look.color).lerp(new THREE.Color(0xffffff), 0.6).getHex();
    const n = look.intensity ?? 1;
    const size = look.size ?? 1;
    const hand = from.clone().add(new THREE.Vector3(0, HAND_HEIGHT, 0));
    const chest = to.clone().add(new THREE.Vector3(0, CHEST_HEIGHT, 0));
    const land = RELEASE + FLIGHT;
    this.gather(from, look.color);
    // Motes drawn in to the hands while the spell is spoken.
    this.motes(Math.round(18 * n), look.color, core, 0, RELEASE, (i, k, p) => {
      const a = i * 2.4;
      const r = 0.7 * (1 - k);
      p.set(hand.x + Math.cos(a + k * 4) * r, hand.y + Math.sin(i * 1.7) * r * 0.6, hand.z + Math.sin(a + k * 4) * r);
      return 0.6 + k;
    });
    const targets = [to, ...also];
    this.travel(look, hand, chest, targets, core, n, size, landed);
    if (!landed) return;
    for (const [i, t] of targets.entries()) {
      const delay = land + (look.travel === 'meteors' ? i * 0.12 : look.travel === 'homing' ? i * 0.08 : 0);
      this.impact(look, t, core, n * (i === 0 ? 1 : 0.6), size * (i === 0 ? 1 : 0.75), delay);
      if (!look.dark) this.flash(t, look.color, (look.flash ?? 1.5) * (i === 0 ? 1 : 0.5), delay, 0.6);
    }
  }

  private travel(
    look: SpellLook,
    hand: THREE.Vector3,
    chest: THREE.Vector3,
    targets: readonly THREE.Vector3[],
    core: number,
    n: number,
    size: number,
    landed: boolean,
  ): void {
    const { color } = look;
    const dir = chest.clone().sub(hand);
    const len = dir.length();
    const along = (k: number, out: THREE.Vector3) => out.copy(hand).addScaledVector(dir, k);
    switch (look.travel) {
      case 'orb': {
        // A bigger, hotter orb than the plain bolt, shedding a trail of sparks.
        this.shape(this.sphere, color, RELEASE, FLIGHT, (o, k, mat) => {
          along(k, o.position);
          o.position.y += Math.sin(k * Math.PI) * 0.3;
          o.scale.setScalar(size * (1.6 + 0.4 * Math.sin(k * 30)));
          mat.opacity = landed ? 1 : 1 - k;
        });
        this.shape(this.sphere, core, RELEASE, FLIGHT, (o, k) => {
          along(k, o.position);
          o.position.y += Math.sin(k * Math.PI) * 0.3;
          o.scale.setScalar(size * 0.8);
        });
        this.motes(Math.round(40 * n), color, core, RELEASE, FLIGHT + 0.35, (i, k, p) => {
          const born = (i / 40) * (FLIGHT / (FLIGHT + 0.35));
          if (k < born) return 0;
          const age = (k - born) * (FLIGHT + 0.35);
          along(Math.min(1, born * ((FLIGHT + 0.35) / FLIGHT)), p);
          p.x += Math.sin(i * 3.1) * age * 0.8;
          p.z += Math.cos(i * 2.3) * age * 0.8;
          p.y += Math.sin(born * Math.PI) * 0.3 - age * 0.6;
          return size * 1.2 * Math.max(0, 1 - age / 0.35);
        });
        break;
      }
      case 'homing': {
        // One seeker per target, each on its own looping curve.
        targets.forEach((t, j) => {
          const end = t.clone().add(new THREE.Vector3(0, CHEST_HEIGHT, 0));
          const side = new THREE.Vector3(-(end.z - hand.z), 0, end.x - hand.x)
            .normalize()
            .multiplyScalar(j % 2 ? 1.2 : -1.2);
          const curve = new THREE.QuadraticBezierCurve3(
            hand,
            hand
              .clone()
              .lerp(end, 0.5)
              .add(side)
              .setY(hand.y + 1.4),
            end,
          );
          const q = new THREE.Vector3();
          this.shape(this.sphere, color, RELEASE + j * 0.08, FLIGHT, (o, k) => {
            curve.getPoint(k, o.position);
            o.scale.setScalar(size * 1.4);
          });
          this.motes(Math.round(26 * n), color, core, RELEASE + j * 0.08, FLIGHT + 0.3, (i, k, p) => {
            const kk = Math.max(0, k * 1.85 - (i / 26) * 0.85);
            if (kk <= 0 || kk >= 1) return 0;
            curve.getPoint(Math.min(1, kk), q);
            p.copy(q).add(new THREE.Vector3(Math.sin(i * 7) * 0.08, Math.cos(i * 5) * 0.08, 0));
            return size * (1 - i / 26) * 1.3;
          });
        });
        break;
      }
      case 'sky':
      case 'meteors': {
        targets.forEach((t, j) => {
          const top = t
            .clone()
            .add(new THREE.Vector3(look.travel === 'sky' ? 0.4 : -2.5, 9, look.travel === 'sky' ? 0 : -1.5));
          const end = t.clone().add(new THREE.Vector3(0, 0.2, 0));
          const delay = RELEASE + (look.travel === 'meteors' ? j * 0.12 : 0);
          if (look.travel === 'sky') {
            // Two jagged bolts flickering in turn.
            for (let b = 0; b < 2; b++) {
              const pts: THREE.Vector3[] = [];
              for (let s = 0; s <= 10; s++) {
                const p = top.clone().lerp(end, s / 10);
                if (s > 0 && s < 10)
                  p.add(new THREE.Vector3(Math.sin(s * 9.1 + b * 4) * 0.55, 0, Math.cos(s * 7.3 + b * 3) * 0.55));
                pts.push(p);
              }
              // Straight segments between the kinks, so the bolt is jagged rather than a smooth curve.
              const path = new THREE.CurvePath<THREE.Vector3>();
              for (let s = 1; s < pts.length; s++) path.add(new THREE.LineCurve3(pts[s - 1]!, pts[s]!));
              const geo = new THREE.TubeGeometry(path, 60, 0.035 * size, 5);
              const mat = glowMaterial(b ? color : core);
              const mesh = new THREE.Mesh(geo, mat);
              this.add(mesh, mat, delay + FLIGHT * 0.6, 0.45, (_e, k) => {
                mat.opacity = Math.floor(k * 9 + b) % 2 ? 1 - k * 0.6 : 0.15;
              });
            }
          } else {
            this.shape(this.sphere, color, delay, FLIGHT, (o, k) => {
              o.position.copy(top).lerp(end, k);
              o.scale.setScalar(size * 2.2);
            });
            this.motes(Math.round(30 * n), color, core, delay, FLIGHT + 0.3, (i, k, p) => {
              const kk = Math.max(0, k * 1.85 - (i / 30) * 0.85);
              if (kk <= 0 || kk >= 1) return 0;
              p.copy(top)
                .lerp(end, kk)
                .add(new THREE.Vector3(Math.sin(i * 5) * 0.15, 0, Math.cos(i * 3) * 0.15));
              return size * 1.6 * (1 - i / 30);
            });
          }
        });
        break;
      }
      case 'stream':
      case 'reverse':
      case 'tether': {
        const width = look.travel === 'tether' ? 0.025 : 0.06;
        const beam = new THREE.CylinderGeometry(width * size, width * size, 1, 8, 1, true).rotateX(Math.PI / 2);
        const mat = glowMaterial(look.travel === 'tether' ? core : color);
        const mesh = new THREE.Mesh(beam, mat);
        const mid = new THREE.Vector3();
        this.add(mesh, mat, RELEASE, FLIGHT + 0.35, (e, k) => {
          // The tether reaches out; beams appear at once.
          const reach = look.travel === 'tether' ? Math.min(1, k * 2.5) : 1;
          mid.copy(hand).addScaledVector(dir, reach / 2);
          e.object.position.copy(mid);
          e.object.lookAt(chest);
          e.object.scale.set(1 + 0.3 * Math.sin(k * 40), 1 + 0.3 * Math.sin(k * 40), len * reach);
          mat.opacity = Math.sin(Math.min(1, k * 1.3) * Math.PI) * (landed ? 1 : 0.5);
        });
        const back = look.travel === 'reverse';
        this.motes(Math.round(45 * n), color, core, RELEASE, FLIGHT + 0.35, (i, k, p) => {
          const f = (k * 2.2 + i / 45) % 1;
          along(back ? 1 - f : f, p);
          const spin = i * 1.3 + k * 12;
          const helix = (look.helix ?? 0.12) * size;
          p.x += Math.cos(spin) * helix;
          p.y += Math.sin(spin) * helix;
          return size * (0.7 + 0.6 * Math.sin(f * Math.PI)) * Math.sin(Math.min(1, k * 1.3) * Math.PI);
        });
        break;
      }
      case 'gust': {
        // Streaks blowing from the caster past the target, widening as they go.
        const flat = new THREE.Vector3(dir.x, 0, dir.z).normalize();
        const side = new THREE.Vector3(-flat.z, 0, flat.x);
        this.motes(Math.round(90 * n), color, core, RELEASE * 0.6, FLIGHT + 0.5, (i, k, p) => {
          const f = Math.min(1, k * 1.6 - (i % 9) * 0.05);
          if (f <= 0) return 0;
          const spread = (((i * 0.618) % 1) - 0.5) * 1.8 * f;
          p.copy(hand)
            .addScaledVector(flat, f * (len + 1.5))
            .addScaledVector(side, spread);
          p.y += Math.sin(i * 2.7) * 0.5 * f;
          return size * 1.1 * (1 - f * 0.6);
        });
        break;
      }
      case 'none':
        break;
    }
  }

  private impact(look: SpellLook, at: THREE.Vector3, core: number, n: number, size: number, delay: number): void {
    const { color } = look;
    const chest = at.clone().add(new THREE.Vector3(0, CHEST_HEIGHT, 0));
    const ground = at.clone().add(new THREE.Vector3(0, 0.04, 0));
    switch (look.impact) {
      case 'explode': {
        // A hot core and a wider, fainter fireball round it.
        this.shape(this.sphere, core, delay, 0.25, (o, k, mat) => {
          o.position.copy(chest);
          o.scale.setScalar(size * (1.5 + 4 * k));
          mat.opacity = (1 - k) * (1 - k);
        });
        this.shape(this.sphere, color, delay, 0.5, (o, k, mat) => {
          o.position.copy(chest);
          o.position.y += k * 0.5;
          o.scale.setScalar(size * (2.5 + 6 * k));
          mat.opacity = 0.6 * (1 - k) * (1 - k);
        });
        this.shape(
          this.flat,
          color,
          delay,
          0.55,
          (o, k, mat) => {
            o.position.copy(ground);
            o.scale.setScalar(size * (0.3 + 2.4 * k));
            mat.opacity = 1 - k;
          },
          THREE.DoubleSide,
        );
        this.motes(Math.round(60 * n), color, core, delay, 0.9, (i, k, p) => {
          const a = i * 2.39996;
          const up = 0.4 + ((i * 0.37) % 1) * 1.4;
          const speed = (1.2 + ((i * 0.71) % 1) * 2) * size;
          const t = k * 0.9;
          p.set(
            chest.x + Math.cos(a) * speed * t,
            chest.y + up * speed * t - 4 * t * t,
            chest.z + Math.sin(a) * speed * t,
          );
          if (p.y < at.y) p.y = at.y + 0.02;
          return size * 1.3 * (1 - k);
        });
        break;
      }
      case 'column': {
        this.shape(
          this.tube,
          core,
          delay - 0.15,
          0.9,
          (o, k, mat) => {
            o.position.copy(at);
            const grow = Math.min(1, k * 4);
            o.position.y = at.y + 6 * (1 - grow);
            o.scale.set(0.45 * size * (1 - k * 0.5), 6 * grow, 0.45 * size * (1 - k * 0.5));
            mat.opacity = Math.sin(k * Math.PI) * 0.8;
          },
          THREE.DoubleSide,
        );
        this.shape(
          this.flat,
          color,
          delay,
          0.9,
          (o, k, mat) => {
            o.position.copy(ground);
            o.scale.setScalar(size * (0.5 + 0.6 * k));
            mat.opacity = Math.sin(k * Math.PI);
          },
          THREE.DoubleSide,
        );
        this.motes(Math.round(50 * n), color, core, delay, 1.1, (i, k, p) => {
          const a = i * 2.39996 + k * 3;
          const r = 0.4 * size * ((i * 0.37) % 1);
          p.set(at.x + Math.cos(a) * r, at.y + ((k * 3 + ((i * 0.61) % 1)) % 1) * 3, at.z + Math.sin(a) * r);
          return size * Math.sin(k * Math.PI) * 1.2;
        });
        break;
      }
      case 'vines':
      case 'claws': {
        const vines = look.impact === 'vines';
        const count = vines ? 7 : 5;
        for (let v = 0; v < count; v++) {
          const a = (v / count) * Math.PI * 2 + 0.4;
          const r0 = vines ? 0.9 * size : 0.7 * size;
          const pts = [0, 0.33, 0.66, 1].map((f) => {
            const r = r0 * (1 - f * 0.85);
            const twist = vines ? f * 2.2 : 0;
            return new THREE.Vector3(
              at.x + Math.cos(a + twist) * r,
              at.y + f * (vines ? 1.7 : 1.3) * size,
              at.z + Math.sin(a + twist) * r,
            );
          });
          const geo = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 24, (vines ? 0.045 : 0.06) * size, 6);
          const total = geo.index ? geo.index.count : 0;
          const mat = glowMaterial(v % 2 ? color : core);
          const mesh = new THREE.Mesh(geo, mat);
          this.add(mesh, mat, delay + v * 0.03, 1.0, (_e, k) => {
            // Grow out of the ground (draw range), then whip and fade.
            geo.setDrawRange(0, Math.floor(total * Math.min(1, k * 3)) - (Math.floor(total * Math.min(1, k * 3)) % 3));
            mat.opacity = k < 0.7 ? 1 : (1 - k) / 0.3;
          });
        }
        this.motes(Math.round(30 * n), color, core, delay, 1.0, (i, k, p) => {
          const a = i * 2.39996;
          p.set(
            at.x + Math.cos(a) * size * (0.3 + k),
            at.y + k * 1.2 * ((i * 0.5) % 1),
            at.z + Math.sin(a) * size * (0.3 + k),
          );
          return size * (1 - k);
        });
        break;
      }
      case 'ice': {
        const mats: THREE.Material[] = [];
        const group = new THREE.Group();
        for (let s = 0; s < 9; s++) {
          const mat = glowMaterial(s % 3 ? color : core);
          mats.push(mat);
          const m = new THREE.Mesh(this.shard, mat);
          const a = (s / 9) * Math.PI * 2;
          m.position.set(at.x + Math.cos(a) * 0.55 * size, at.y, at.z + Math.sin(a) * 0.55 * size);
          m.lookAt(at.x, at.y + 3, at.z);
          m.rotateX(Math.PI / 2);
          group.add(m);
        }
        for (let l = 0; l < 12; l++) {
          const mat = glowMaterial(core);
          mats.push(mat);
          const m = new THREE.Mesh(this.link, mat);
          const a = (l / 12) * Math.PI * 2;
          m.position.set(at.x + Math.cos(a) * 0.42 * size, at.y + 0.9, at.z + Math.sin(a) * 0.42 * size);
          m.rotation.set(l % 2 ? Math.PI / 2 : 0, -a, 0);
          group.add(m);
        }
        this.add(group, mats, delay, 1.3, (_e, k) => {
          const grow = Math.min(1, k * 5);
          group.children.forEach((c, i) => {
            if (i < 9) c.scale.set(size, size * grow * (0.8 + (i % 3) * 0.3), size);
            else c.scale.setScalar(k > 0.15 ? size : 0.001);
          });
          for (const m of mats) (m as THREE.MeshBasicNodeMaterial).opacity = k < 0.75 ? 0.9 : (1 - k) / 0.25;
        });
        this.motes(Math.round(40 * n), 0xffffff, core, delay, 1.3, (i, k, p) => {
          const a = i * 2.39996;
          const r = size * (0.3 + 0.6 * ((i * 0.37) % 1));
          p.set(at.x + Math.cos(a) * r, at.y + 0.2 + 1.6 * ((i * 0.61) % 1), at.z + Math.sin(a) * r);
          return size * 0.8 * (0.5 + 0.5 * Math.sin(k * 25 + i));
        });
        break;
      }
      case 'swirl': {
        this.motes(Math.round(70 * n), color, core, delay, 1.4, (i, k, p) => {
          const a = i * 0.9 + k * 9 * (i % 2 ? 1 : -1);
          const r = size * (0.35 + 0.25 * Math.sin(i * 1.3 + k * 6));
          const h = chest.y + 0.35 + 0.5 * Math.sin(i * 0.7 + k * 4) * size;
          p.set(at.x + Math.cos(a) * r, h, at.z + Math.sin(a) * r);
          return size * (this.darkCast ? 3.2 : 1.5) * Math.sin(Math.min(1, k * 1.2) * Math.PI);
        });
        if (this.darkCast) {
          // Smoke alone vanishes against dusk grass: a few cold embers glint through it.
          this.darkCast = false;
          this.motes(Math.round(24 * n), core, core, delay, 1.4, (i, k, p) => {
            const a = i * 1.7 - k * 7;
            const r = size * (0.5 + 0.2 * Math.sin(i * 2.1 + k * 5));
            p.set(at.x + Math.cos(a) * r, chest.y + 0.2 + ((i * 0.61 + k) % 1) * 1.1 * size, at.z + Math.sin(a) * r);
            return size * 0.9 * Math.sin(k * Math.PI);
          });
          this.darkCast = true;
        }
        this.shape(this.sphere, color, delay, 1.4, (o, k, mat) => {
          o.position.set(at.x, chest.y + 0.4, at.z);
          o.scale.setScalar(size * 4.5 * (0.8 + 0.2 * Math.sin(k * 20)));
          mat.opacity = 0.35 * Math.sin(k * Math.PI);
        });
        break;
      }
      case 'dome': {
        this.shape(
          this.dome,
          color,
          delay,
          1.4,
          (o, k, mat) => {
            o.position.copy(at);
            o.scale.setScalar(size * 1.1 * Math.min(1, k * 4));
            mat.opacity = 0.35 * Math.sin(k * Math.PI) * (0.8 + 0.2 * Math.sin(k * 30));
          },
          THREE.DoubleSide,
        );
        // A rune lattice over the dome.
        this.shape(this.lattice, core, delay, 1.4, (o, k, mat) => {
          o.position.copy(at);
          o.rotation.y = k * 0.6;
          o.scale.setScalar(size * 1.13 * Math.min(1, k * 4));
          mat.opacity = 0.7 * Math.sin(k * Math.PI);
        });
        this.shape(
          this.flat,
          core,
          delay,
          1.4,
          (o, k, mat) => {
            o.position.copy(ground);
            o.rotation.y = k * 2;
            o.scale.setScalar(size * 1.1);
            mat.opacity = Math.sin(k * Math.PI);
          },
          THREE.DoubleSide,
        );
        this.motes(Math.round(40 * n), color, core, delay, 1.4, (i, k, p) => {
          const a = i * 2.39996 + k;
          const e = ((i * 0.37) % 1) * Math.PI * 0.5;
          p.set(
            at.x + Math.cos(a) * Math.cos(e) * size * 1.1,
            at.y + Math.sin(e) * size * 1.1,
            at.z + Math.sin(a) * Math.cos(e) * size * 1.1,
          );
          return size * Math.sin(k * Math.PI);
        });
        break;
      }
      case 'scales': {
        this.motes(Math.round(90 * n), color, core, delay, 1.5, (i, k, p) => {
          const a = i * 2.39996;
          const h = ((i * 0.618) % 1) * 1.7;
          const settle = Math.min(1, k * 2.5 + ((i * 0.37) % 1) * 0.3);
          const r = 0.32 + (1 - settle) * 1.2;
          p.set(at.x + Math.cos(a) * r, at.y + h + (1 - settle) * 0.8, at.z + Math.sin(a) * r);
          return size * 1.2 * (k < 0.8 ? 1 : (1 - k) / 0.2);
        });
        this.shape(
          this.tube,
          color,
          delay + 0.3,
          1.2,
          (o, k, mat) => {
            o.position.copy(at);
            o.scale.set(0.36 * size, 1.8, 0.36 * size);
            mat.opacity = 0.25 * Math.sin(k * Math.PI);
          },
          THREE.DoubleSide,
        );
        break;
      }
      case 'mirror': {
        const group = new THREE.Group();
        const mats: THREE.Material[] = [];
        for (let s = 0; s < 7; s++) {
          const mat = glowMaterial(s % 2 ? color : core);
          mat.side = THREE.DoubleSide;
          mats.push(mat);
          const m = new THREE.Mesh(this.pane, mat);
          const a = ((s - 3) / 7) * Math.PI * 0.8;
          m.position.set(at.x + Math.sin(a) * 0.9 * size, at.y, at.z + Math.cos(a) * 0.9 * size);
          m.lookAt(at.x, at.y, at.z);
          m.rotateZ(Math.sin(s * 3.1) * 0.15);
          group.add(m);
        }
        this.add(group, mats, delay, 1.5, (_e, k) => {
          group.children.forEach((c, i) =>
            c.scale.set(size, size * (1.4 + (i % 3) * 0.3) * Math.min(1, k * 4 - i * 0.08), size),
          );
          for (const m of mats)
            (m as THREE.MeshBasicNodeMaterial).opacity = 0.55 * Math.sin(k * Math.PI) * (0.7 + 0.3 * Math.sin(k * 40));
        });
        break;
      }
      case 'summon': {
        this.shape(
          this.tube,
          color,
          delay,
          1.6,
          (o, k, mat) => {
            o.position.copy(at);
            o.scale.set(0.6 * size * (1 + k * 0.4), 2.6 * Math.min(1, k * 3), 0.6 * size * (1 + k * 0.4));
            mat.opacity = 0.5 * Math.sin(k * Math.PI);
          },
          THREE.DoubleSide,
        );
        this.motes(Math.round(80 * n), color, core, delay, 1.6, (i, k, p) => {
          const a = i * 0.7 + k * 8;
          const h = ((i / 80 + k * 1.2) % 1) * 2.6;
          const r = size * (0.7 - h * 0.15);
          p.set(at.x + Math.cos(a) * r, at.y + h, at.z + Math.sin(a) * r);
          return size * 1.3 * Math.sin(k * Math.PI);
        });
        this.shape(
          this.flat,
          core,
          delay,
          1.6,
          (o, k, mat) => {
            o.position.copy(ground);
            o.scale.setScalar(size * (0.4 + 1.2 * k));
            mat.opacity = 1 - k;
          },
          THREE.DoubleSide,
        );
        break;
      }
      case 'wave': {
        for (let w = 0; w < 3; w++)
          this.shape(
            this.flat,
            w ? color : core,
            delay + w * 0.25,
            1.4,
            (o, k, mat) => {
              // Just above the grass tips, so blades don't cut the ring into dark bands.
              o.position.copy(ground).setY(ground.y + 0.25);
              o.scale.setScalar(size * (0.3 + 6 * Math.sqrt(k)));
              mat.opacity = (1 - k) ** 2 * 0.55;
            },
            THREE.DoubleSide,
          );
        this.motes(Math.round(60 * n), color, core, delay, 1.6, (i, k, p) => {
          const a = i * 2.39996;
          const r = size * 7 * Math.min(1, k * 1.3) * (0.4 + 0.6 * ((i * 0.37) % 1));
          p.set(at.x + Math.cos(a) * r, at.y + 0.1 + k * 0.8 * ((i * 0.61) % 1), at.z + Math.sin(a) * r);
          return size * (1 - k);
        });
        break;
      }
      case 'lamp': {
        // A lamp rises over the caster and hangs there while the light spell lasts (the world keeps its own light).
        const top = at.clone().add(new THREE.Vector3(0, 2.4, 0));
        this.shape(this.sphere, color, delay, 3, (o, k, mat) => {
          o.position.copy(at).lerp(top, Math.min(1, k * 3));
          o.position.y += Math.sin(k * 20) * 0.04;
          o.scale.setScalar(size * 2.2 * (0.9 + 0.1 * Math.sin(k * 37)));
          mat.opacity = k < 0.85 ? 1 : (1 - k) / 0.15;
        });
        this.shape(this.sphere, core, delay, 3, (o, k) => {
          o.position.copy(at).lerp(top, Math.min(1, k * 3));
          o.scale.setScalar(size * 1.1);
        });
        this.motes(Math.round(45 * n), color, core, delay, 3, (i, k, p) => {
          const a = i * 2.39996 + k * 2;
          const r = size * (0.3 + 1.6 * ((i * 0.37) % 1));
          p.copy(at).lerp(top, Math.min(1, k * 3));
          p.add(new THREE.Vector3(Math.cos(a) * r, Math.sin(i * 1.9 + k * 3) * 0.6, Math.sin(a) * r));
          return size * 0.9 * Math.sin(k * Math.PI) * (0.6 + 0.4 * Math.sin(k * 30 + i));
        });
        // A helix of flame or light spiralling up from the hands into the lamp as it rises.
        this.motes(Math.round(60 * n), color, core, delay, 1.2, (i, k, p) => {
          const f = Math.min(1, k * 1.6) - (i / 60) * 0.5;
          if (f <= 0) return 0;
          const a = f * 14 + (i % 2) * Math.PI;
          const r = 0.35 * size * (1 - f * 0.6);
          p.set(at.x + Math.cos(a) * r, at.y + 0.6 + f * 1.8, at.z + Math.sin(a) * r);
          return size * 1.4 * (1 - i / 60) * (k < 0.8 ? 1 : (1 - k) / 0.2);
        });
        this.flash(top, color, (look.flash ?? 2) * 0.7, delay + 0.3, 2.6);
        break;
      }
      case 'rise': {
        for (let r = 0; r < 3; r++) this.aura(at, r === 1 ? core : color, delay + r * 0.15);
        this.motes(Math.round(50 * n), color, core, delay, 1.3, (i, k, p) => {
          const a = i * 2.39996 + k * 4;
          const r = size * 0.5;
          p.set(at.x + Math.cos(a) * r, at.y + ((k * 1.5 + ((i * 0.61) % 1)) % 1) * 2, at.z + Math.sin(a) * r);
          return size * Math.sin(k * Math.PI);
        });
        break;
      }
    }
  }

  tick(dt: number): void {
    this.flashLevel = 0;
    for (const e of this.effects) {
      e.t += dt;
      if (e.t < 0) continue;
      const k = Math.min(1, e.t / e.duration);
      e.object.visible = true;
      e.update(e, k);
    }
    this.light.visible = this.flashLevel > 0.01;
    if (!this.light.visible) this.light.intensity = 0;
    const done = this.effects.filter((e) => e.t >= e.duration);
    if (done.length === 0) return;
    for (const e of done) {
      this.group.remove(e.object);
      disposeAll(e);
    }
    this.effects = this.effects.filter((e) => e.t < e.duration);
  }

  dispose(): void {
    for (const e of this.effects) disposeAll(e);
    this.effects = [];
    this.group.clear();
    for (const g of [
      this.sphere,
      this.ring,
      this.mote,
      this.shard,
      this.flat,
      this.dome,
      this.tube,
      this.link,
      this.pane,
      this.lattice,
    ])
      g.dispose();
  }
}
