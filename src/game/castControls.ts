import type { SpellDef } from '../formats/spells';
import { activeCharacters, updateCharacter, type PartyState } from './party';
import { registerSaveExtra } from './saveExtras';
import { formatTime } from './state';
import {
  canCast,
  castHeal,
  GIFT_OF_SUNG,
  STARDUSK,
  currentLight,
  isSpellcaster,
  knownSpells,
  maxPower,
  payCost,
  spellKind,
  spellTicks,
  type ActiveLight,
} from './spells';

/** What casting in the world needs from the running game. */
export interface CastHost {
  spells: readonly SpellDef[];
  getParty(): PartyState;
  setParty(p: PartyState): void;
  /** Current world time in ticks. */
  getTicks(): number;
  /** False while a screen, dialogue, town scene, fight or zone change owns the game. */
  canCast(): boolean;
  /** Show text with choices (or none) and resolve to the picked index, -1 when dismissed. */
  menu(text: string, choices: string[]): Promise<number>;
  /** What sensing spell `spell` finds around the party, as a sentence (Eyes of Ishap, The Unseen, Nacre Cicatrix). */
  sense?(spell: number): string;
  /** The light in force changed (undefined: dark). Lets the renderer brighten the party's surroundings. */
  onLight?(light: ActiveLight | undefined): void;
  /** The party is indoors (a dungeon, mine or sewer): Stardusk does not work there. */
  indoors?(): boolean;
  /** A spell was cast (after its cost was paid): lets the renderer play its effect. */
  onCast?(spell: SpellDef): void;
}

/** What a timed spell does, for the cast message (SPELLDOC). */
const TIMED_EFFECT: Record<number, string> = {
  0: 'The fog',
  2: 'The light',
  26: 'The light',
  35: 'The disguise as a moredhel',
  34: 'The power to read moredhel',
  8: 'The scent of traps',
};

/** Spells that can be cast outside combat. */
const WORLD_KINDS = ['heal', 'light', 'timed', 'sense'];

/** Powers offered for a spell: its cheapest, middle and strongest affordable. */
export function powerChoices(min: number, max: number): number[] {
  return [...new Set([min, Math.round((min + max) / 2), max])].filter((p) => p >= min && p <= max);
}

/**
 * Cast a spell outside combat: pick the caster, the spell, its power and (for healing) the target.
 * Resolves to a message, or undefined when cancelled. Combat spells are not offered here.
 */
export async function runCast(host: CastHost, lights: ActiveLight[]): Promise<string | undefined> {
  const party = host.getParty();
  const casters = activeCharacters(party).filter(
    (c) => isSpellcaster(c) && knownSpells(c, host.spells).some((s) => WORLD_KINDS.includes(spellKind(s))),
  );
  if (casters.length === 0) {
    await host.menu('Nobody in the party knows a spell that works here.', []);
    return undefined;
  }
  const who = casters.length === 1 ? 0 : await host.menu('Who casts?', [...casters.map((c) => c.name), 'Cancel']);
  const caster = casters[who];
  if (!caster) return undefined;

  const options = knownSpells(caster, host.spells).filter(
    (s) => WORLD_KINDS.includes(spellKind(s)) && canCast(caster, s),
  );
  if (options.length === 0) {
    await host.menu(`${caster.name} is too weary to cast.`, []);
    return undefined;
  }
  const si = await host.menu(
    `${caster.name} (${caster.skills.stamina.trueSkill} St, ${caster.skills.health.trueSkill} HP)`,
    [...options.map((s) => `${s.name} (${s.minCost}-${s.maxCost})`), 'Cancel'],
  );
  const spell = options[si];
  if (!spell) return undefined;
  if (spell.index === STARDUSK && host.indoors?.()) {
    await host.menu(`${spell.name} can only be cast outside.`, []);
    return undefined;
  }

  const top = maxPower(caster, spell);
  const powers = powerChoices(spell.minCost, top);
  const pi =
    powers.length === 1
      ? 0
      : await host.menu(`${spell.name}: how much power?`, [...powers.map((p) => `${p} points`), 'Cancel']);
  const power = powers[pi];
  if (power === undefined) return undefined;

  let message: string;
  if (spellKind(spell) === 'heal') {
    // Gift of Sung gives the caster's own health away: anyone but the caster.
    const members = activeCharacters(party).filter((m) => spell.index !== GIFT_OF_SUNG || m.index !== caster.index);
    if (members.length === 0) {
      await host.menu(`${spell.name} can only be cast on another party member.`, []);
      return undefined;
    }
    const ti = await host.menu(`Heal whom?`, [
      ...members.map((m) => `${m.name} (${m.skills.health.trueSkill}/${m.skills.health.max})`),
      'Cancel',
    ]);
    const target = members[ti];
    if (!target) return undefined;
    const r = castHeal(host.getParty(), caster.index, spell, power, target.index);
    host.setParty(r.party);
    message = r.message;
  } else if (spellKind(spell) === 'sense') {
    host.setParty(updateCharacter(host.getParty(), caster.index, (c) => payCost(c, power)));
    message = `${caster.name} casts ${spell.name}. ${host.sense?.(spell.index) ?? 'Nothing stirs.'}`;
  } else {
    host.setParty(updateCharacter(host.getParty(), caster.index, (c) => payCost(c, power)));
    const endTicks = host.getTicks() + spellTicks(spell, power);
    // Casting again renews the spell rather than stacking it.
    const kept = lights.filter((l) => l.spell !== spell.index);
    lights.splice(0, lights.length, ...kept, { spell: spell.index, endTicks });
    host.onLight?.(currentLight(lights, host.getTicks()));
    message = `${caster.name} casts ${spell.name}. ${TIMED_EFFECT[spell.index] ?? 'The spell'} will last until ${formatTime(endTicks)}.`;
  }
  host.onCast?.(spell);
  await host.menu(message, []);
  return message;
}

/** The timed spells of a save's `timedSpells` section; anything malformed is dropped. */
export function parseTimedSpells(data: unknown): ActiveLight[] {
  if (!Array.isArray(data)) return [];
  return data.flatMap((d: unknown) => {
    const l = d as Partial<ActiveLight> | null;
    return l && Number.isInteger(l.spell) && Number.isFinite(l.endTicks)
      ? [{ spell: l.spell!, endTicks: l.endTicks! }]
      : [];
  });
}

/** V casts a spell. The only wiring main.ts needs: one call with the host. `lights` holds every timed spell in force. */
export function installCast(host: CastHost): { lights: readonly ActiveLight[] } {
  const lights: ActiveLight[] = [];
  // Timed spells in force travel with the save; an older save (or a new game) starts with none.
  registerSaveExtra('timedSpells', {
    capture: () => lights.map((l) => ({ ...l })),
    restore: (data) => lights.splice(0, lights.length, ...parseTimedSpells(data)),
  });
  let busy = false;
  window.addEventListener('keydown', (e) => {
    if (e.code !== 'KeyV' || e.repeat || busy || !host.canCast()) return;
    busy = true;
    runCast(host, lights).finally(() => {
      busy = false;
    });
  });
  return { lights };
}
