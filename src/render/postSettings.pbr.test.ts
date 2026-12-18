import { describe, expect, it } from 'vitest';
import { DEFAULT_PBR_GRADE, PBR_GRADES, POST_PRESETS, gradedPreset, pbrGradeFromSearch } from './postSettings';

describe('pbrGradeFromSearch', () => {
  it('applies by default and not with ?pbr=0', () => {
    expect(pbrGradeFromSearch('')).toBe(DEFAULT_PBR_GRADE);
    expect(pbrGradeFromSearch('?grade=c')).toBe('c');
    expect(pbrGradeFromSearch('?pbr=0&grade=b')).toBeUndefined();
  });

  it('takes a valid ?grade= and falls back to the default otherwise', () => {
    expect(pbrGradeFromSearch('?pbr=1&grade=b')).toBe('b');
    expect(pbrGradeFromSearch('?pbr=1&grade=c')).toBe('c');
    expect(pbrGradeFromSearch('?pbr=1&grade=z')).toBe(DEFAULT_PBR_GRADE);
    expect(pbrGradeFromSearch('?pbr=1')).toBe(DEFAULT_PBR_GRADE);
  });
});

describe('gradedPreset', () => {
  it('lays the grade over the quality preset', () => {
    const s = gradedPreset('high', 'b');
    expect(s.contrast).toBe(PBR_GRADES.b.contrast);
    expect(s.aoIntensity).toBe(PBR_GRADES.b.aoIntensity);
    expect(s.ao).toBe(POST_PRESETS.high.ao);
    expect(s.bloomStrength).toBe(POST_PRESETS.high.bloomStrength);
  });

  it('leaves presets alone without a grade, and the low preset always', () => {
    expect(gradedPreset('medium')).toBe(POST_PRESETS.medium);
    expect(gradedPreset('low', 'a')).toBe(POST_PRESETS.low);
  });
});
