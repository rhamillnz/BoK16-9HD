import { describe, expect, it } from 'vitest';
import * as THREE from 'three/webgpu';
import { FLIGHT, RELEASE, SpellFx, spellColor } from './spellFx';

describe('spell effects', () => {
  it('fire spells glow orange, heals green', () => {
    expect(spellColor('damage', 'Flamecast')).toBe(0xff7a24);
    expect(spellColor('damage', 'Despair Thy Eyes')).not.toBe(0xff7a24);
    expect(spellColor('heal', 'Mind Melding')).toBe(0x5dff7a);
  });

  it('an orb waits for the release, lands on the target and then everything clears', () => {
    const fx = new SpellFx();
    const from = new THREE.Vector3(0, 0, 0);
    const to = new THREE.Vector3(4, 0, 0);
    fx.gather(from, 0xffffff);
    fx.bolt(from, to, 0xffffff);
    expect(fx.active).toBe(3); // the gathering glow, the orb and its burst
    // children[0] is the shared flash light.
    const orb = fx.group.children[2]!;
    fx.tick(RELEASE / 2);
    expect(orb.visible).toBe(false);
    fx.tick(RELEASE / 2 + FLIGHT - 0.001);
    expect(orb.position.x).toBeCloseTo(4, 1);
    for (let i = 0; i < 20; i++) fx.tick(0.1);
    expect(fx.active).toBe(0);
    expect(fx.group.children).toEqual([fx.light]);
    fx.dispose();
  });
});

describe('hit effects', () => {
  it('each enchantment throws its light and then clears', () => {
    const fx = new SpellFx();
    const at = new THREE.Vector3();
    fx.hit('poison', at, 0);
    fx.hit('flame', at, 0);
    fx.hit('frost', at, 0);
    fx.hit('holy', at, 0);
    expect(fx.active).toBeGreaterThan(20);
    for (let i = 0; i < 20; i++) fx.tick(0.1);
    expect(fx.active).toBe(0);
    fx.dispose();
  });
});

describe('spell casts', () => {
  it('every look travels, lands and then clears, lighting the scene while it plays', async () => {
    const { SPELL_LOOKS } = await import('./spellLooks');
    for (const look of Object.values(SPELL_LOOKS)) {
      const fx = new SpellFx();
      const from = new THREE.Vector3(0, 0, 0);
      fx.cast(look, from, new THREE.Vector3(4, 0, 1), [new THREE.Vector3(5, 0, 3)]);
      expect(fx.active).toBeGreaterThan(3);
      let lit = false;
      for (let i = 0; i < 60; i++) {
        fx.tick(0.1);
        lit ||= fx.light.visible;
      }
      expect(lit || !look.flash).toBe(true);
      expect(fx.active).toBe(0);
      expect(fx.group.children).toEqual([fx.light]);
      fx.dispose();
    }
  });

  it('a missed cast never reaches the target', async () => {
    const { spellLook } = await import('./spellLooks');
    const fx = new SpellFx();
    fx.cast(spellLook('damage', 4), new THREE.Vector3(), new THREE.Vector3(4, 0, 0), [], false);
    const before = fx.active;
    fx.cast(spellLook('damage', 4), new THREE.Vector3(), new THREE.Vector3(4, 0, 0), [], true);
    expect(fx.active - before).toBeGreaterThan(before);
    fx.dispose();
  });
});
