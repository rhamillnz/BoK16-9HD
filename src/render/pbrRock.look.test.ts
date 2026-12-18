import { describe, expect, it } from 'vitest';
import { pbrLookFromSearch, pbrRockRequested } from './pbrRock';

describe('pbrLookFromSearch', () => {
  it('is the default, and off only with ?pbr=0', () => {
    expect(pbrLookFromSearch('')).toBe(true);
    expect(pbrLookFromSearch('?pbr=1')).toBe(true);
    expect(pbrLookFromSearch('?zone=3&pbr=0')).toBe(false);
  });

  it('stays off outside a browser, so tests build the plain scene', () => {
    expect(pbrRockRequested()).toBe(false);
  });
});
