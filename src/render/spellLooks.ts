import type { CastKind } from '../combat/battle';

/**
 * How each spell looks when cast, keyed by its index in SPELLS.DAT. Every spell the game can cast has its own
 * entry: how the magic travels from the caster, what happens at the target, and its colours. Designed from
 * concept sheets generated for the purpose (kept out of the repository); the shapes are drawn by SpellFx.cast.
 */

/** How the spell gets from the caster to the target. */
export type SpellTravel =
  /** A glowing orb with a sparking trail, in a low arc. */
  | 'orb'
  /** Several homing orbs that curve to each target (seeking spells). */
  | 'homing'
  /** A jagged bolt from the sky onto the target. */
  | 'sky'
  /** Fireballs falling from the sky onto the target and every other enemy struck. */
  | 'meteors'
  /** A steady beam from the hands to the target, motes flowing along it. */
  | 'stream'
  /** A beam whose motes flow back from the target into the caster (drains). */
  | 'reverse'
  /** A thin tether that reaches out to the target (pulls). */
  | 'tether'
  /** A blast of streaking wind from the caster towards the target. */
  | 'gust'
  /** Nothing travels: the effect appears at the target. */
  | 'none';

/** What happens where the spell lands. */
export type SpellImpact =
  /** A flash, a shock ring and thrown embers. */
  | 'explode'
  /** A column of light descending on the target, motes rising in it. */
  | 'column'
  /** Thorny vines lashing up out of the ground round the target. */
  | 'vines'
  /** Ice shards bursting from the ground and a ring of ice links locking round the target. */
  | 'ice'
  /** Grey claws rising from the ground and closing on the target. */
  | 'claws'
  /** Particles spiralling round the target's head. */
  | 'swirl'
  /** A translucent dome round the target, with a rune ring at its foot. */
  | 'dome'
  /** Glittering scales settling over the target's body. */
  | 'scales'
  /** A wall of upright mirror shards rising in front of the target. */
  | 'mirror'
  /** A rising column of mist and a spiral of motes where a fighter appears. */
  | 'summon'
  /** A wide ring rippling out over the ground (sensing). */
  | 'wave'
  /** A lamp of light that rises over the caster and hangs there, shedding motes. */
  | 'lamp'
  /** A ring of light rising round the target (healing). */
  | 'rise';

export interface SpellLook {
  travel: SpellTravel;
  impact: SpellImpact;
  /** Main colour, and the hot core colour (defaults to a whitened main colour). */
  color: number;
  core?: number;
  /** Particle count multiplier and overall size (1 = normal). */
  intensity?: number;
  size?: number;
  /** Peak brightness of the light the spell throws on its surroundings (0 = none). */
  flash?: number;
  /** Smoke and shadow: drawn dark over the scene instead of as added light. */
  dark?: boolean;
  /** Radius of the spiral the motes of a stream wind along (render units; default a tight 0.12). */
  helix?: number;
}

/**
 * Looks by spell index. Spells the game cannot cast yet are left out and fall back to their kind's look.
 * Names are given only as the spell number's role, so this table holds no game text.
 */
export const SPELL_LOOKS: Readonly<Record<number, SpellLook>> = {
  // World lights: a hovering ember of dragon fire, a candle flame, a cloud of stars.
  0: { travel: 'none', impact: 'lamp', color: 0xff7a24, core: 0xffd080, size: 1.5, intensity: 1.5, flash: 3 },
  2: { travel: 'none', impact: 'lamp', color: 0xffd27a, core: 0xfff3d0, size: 1.2, flash: 2 },
  26: { travel: 'none', impact: 'lamp', color: 0x9fb8ff, core: 0xffffff, intensity: 2.5, flash: 2 },
  // An illusory double stepping out of violet mist.
  1: { travel: 'none', impact: 'summon', color: 0xb07aff, core: 0xe8d8ff, flash: 1.5 },
  // Blinding smoke round the eyes.
  3: { travel: 'stream', impact: 'swirl', color: 0x1a1424, core: 0xb080ff, intensity: 1.6, size: 1.2, dark: true },
  // A fireball that bursts and splashes flame round the target.
  4: { travel: 'orb', impact: 'explode', color: 0xff6a18, core: 0xffd890, intensity: 1.6, size: 1.4, flash: 6 },
  // Lightning from the sky.
  5: { travel: 'sky', impact: 'explode', color: 0x8fc8ff, core: 0xffffff, size: 1.1, flash: 9 },
  // A golden rune dome.
  6: { travel: 'none', impact: 'dome', color: 0xffc94a, core: 0xfff0b0, flash: 2 },
  // Healing light and petals flowing into an ally.
  7: { travel: 'stream', impact: 'rise', color: 0x7dffa8, core: 0xf0fff0, flash: 2, helix: 0.35 },
  // A drifting trail of ghostly green vapour.
  8: { travel: 'none', impact: 'swirl', color: 0x6fdc9a, core: 0xd8ffe8, intensity: 0.8 },
  // A lance of holy white light.
  9: { travel: 'stream', impact: 'column', color: 0xfff2c0, core: 0xffffff, size: 0.9, flash: 5 },
  // A revealing sweep: a great eye's ring of light.
  11: { travel: 'none', impact: 'wave', color: 0xffe08a, core: 0xffffff, flash: 1.5 },
  // A cold shroud of sorrow that pins the target.
  13: { travel: 'orb', impact: 'swirl', color: 0x101830, core: 0x7aa8ff, intensity: 1.8, size: 1.2, dark: true },
  // A wall of mirror shards.
  14: { travel: 'none', impact: 'mirror', color: 0xd8e8ff, core: 0xffffff, flash: 2 },
  // Death's grey hand closing from the ground.
  15: { travel: 'none', impact: 'claws', color: 0x9aa3a0, core: 0xe0ffe8, flash: 2 },
  // A water spirit rising from blue mist.
  16: { travel: 'none', impact: 'summon', color: 0x3fb8ff, core: 0xd8f4ff, intensity: 1.4, flash: 2.5 },
  // A silver ripple outlining hidden things.
  17: { travel: 'none', impact: 'wave', color: 0xc8d4e8, core: 0xffffff },
  // Pearly light seeping out over the ground.
  18: { travel: 'none', impact: 'wave', color: 0xf0d8f0, core: 0xffffff, size: 0.7 },
  // Thorny vines of wild nature.
  19: { travel: 'none', impact: 'vines', color: 0x4fd040, core: 0xd8ff90, intensity: 1.3, flash: 3 },
  // Unstable purple-green chaos twisting round the target.
  20: { travel: 'orb', impact: 'swirl', color: 0x9a3aff, core: 0x8aff60, intensity: 1.8, size: 1.1, flash: 4 },
  // A violent storm of red sparks.
  21: { travel: 'homing', impact: 'explode', color: 0xff2a2a, core: 0xffb080, intensity: 2, flash: 6 },
  // A pulsing psychic wave into the target's head.
  22: { travel: 'stream', impact: 'swirl', color: 0xff3ad0, core: 0xffd0f4, intensity: 1.2, flash: 3, helix: 0.25 },
  // Bronze dragon scales over an ally.
  23: { travel: 'none', impact: 'scales', color: 0xd09030, core: 0xffe0a0, flash: 2 },
  // A howling sea wind.
  27: { travel: 'gust', impact: 'explode', color: 0xd8f0ff, core: 0xffffff, size: 0.8, intensity: 1.2 },
  // Fire raining from the sky on every enemy.
  28: { travel: 'meteors', impact: 'explode', color: 0xff5a10, core: 0xffd070, intensity: 1.4, size: 1.2, flash: 7 },
  // A golden tether that drags the enemy in.
  30: { travel: 'tether', impact: 'rise', color: 0xffcf40, core: 0xfff4c0, flash: 2 },
  // Grey fog round an enemy caster's head.
  31: { travel: 'orb', impact: 'swirl', color: 0x8a909c, core: 0xe8ecf4, intensity: 1.4, dark: true },
  // A column of pure light that unmakes the dead.
  32: { travel: 'none', impact: 'column', color: 0xfffbe8, core: 0xffffff, size: 1.3, flash: 8 },
  // Ribbons of blue light binding the party.
  34: { travel: 'none', impact: 'rise', color: 0x4a8aff, core: 0xd0e4ff, size: 1.6, flash: 2 },
  // Bent light: a mirage veil.
  35: { travel: 'none', impact: 'mirror', color: 0xffe8c8, core: 0xffffff, size: 0.8 },
  // Chains of ice.
  36: { travel: 'orb', impact: 'ice', color: 0x8fdcff, core: 0xf0fcff, intensity: 1.3, flash: 4 },
  // A commanding violet sigil that drives a creature off.
  41: { travel: 'none', impact: 'column', color: 0xa050ff, core: 0xf0d8ff, flash: 4 },
  // Crimson life pulled out of the enemy into the caster.
  42: { travel: 'reverse', impact: 'swirl', color: 0xc0102a, core: 0xff9090, intensity: 1.3, flash: 3, helix: 0.3 },
  // Homing skulls of sickly green fire.
  44: { travel: 'homing', impact: 'explode', color: 0x7aff3a, core: 0xeaffc0, intensity: 1.2, flash: 4 },
};

/** Looks for spells without an entry, by what they do. */
const KIND_LOOKS: Record<CastKind, SpellLook> = {
  damage: { travel: 'orb', impact: 'explode', color: 0x9a6bff },
  heal: { travel: 'stream', impact: 'rise', color: 0x5dff7a },
  hold: { travel: 'orb', impact: 'swirl', color: 0x9fd8ff },
  ward: { travel: 'none', impact: 'dome', color: 0xffd45a },
  drain: { travel: 'reverse', impact: 'swirl', color: 0xb0204a },
  push: { travel: 'gust', impact: 'explode', color: 0xf2f2ff },
  pull: { travel: 'tether', impact: 'rise', color: 0xf2f2ff },
  silence: { travel: 'orb', impact: 'swirl', color: 0x8a7ab8 },
  banish: { travel: 'none', impact: 'column', color: 0xfff2c0 },
  mirror: { travel: 'none', impact: 'mirror', color: 0xd8e4ff },
  summon: { travel: 'none', impact: 'summon', color: 0x4fe0d0 },
};

/** The look of a cast: its own entry, else its kind's. */
export function spellLook(kind: CastKind, index?: number): SpellLook {
  return (index !== undefined ? SPELL_LOOKS[index] : undefined) ?? KIND_LOOKS[kind];
}
