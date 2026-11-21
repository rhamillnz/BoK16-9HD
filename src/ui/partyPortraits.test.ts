import { describe, expect, it } from 'vitest';
import { actorCharacter, partyPortraitsEnabled, withPartyHeads } from './partyPortraits';

describe('party portraits', () => {
  it('are on unless the address asks for the original', () => {
    expect(partyPortraitsEnabled('')).toBe(true);
    expect(partyPortraitsEnabled('?portraits=original')).toBe(false);
  });

  it('maps dialogue actors 1 to 6 to characters 0 to 5', () => {
    expect([0, 1, 3, 6, 7, 24].map(actorCharacter)).toEqual([undefined, 0, 2, 5, undefined, undefined]);
  });

  it('replaces only the heads we have', () => {
    expect(withPartyHeads(['L', 'G', 'O', 'P'], ['l', undefined, 'o'])).toEqual(['l', 'G', 'o', 'P']);
  });
});
