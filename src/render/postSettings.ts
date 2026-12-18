export type PostQuality = 'low' | 'medium' | 'high';

export const POST_QUALITIES: readonly PostQuality[] = ['low', 'medium', 'high'];

export interface PostSettings {
  /** Route through the PostProcessing pipeline at all; false renders straight to the canvas. */
  enabled: boolean;
  bloom: boolean;
  bloomStrength: number;
  bloomRadius: number;
  bloomThreshold: number;
  ao: boolean;
  /** GTAO runs at this fraction of the output resolution. */
  aoResolutionScale: number;
  aoSamples: number;
  aoRadius: number;
  aoIntensity: number;
  fxaa: boolean;
  grade: boolean;
  /** Colour grade, applied in linear light before tone mapping. */
  saturation: number;
  contrast: number;
  /** Multiplies shadows towards cool, highlights towards warm (0 = neutral). */
  splitTone: number;
  vignette: number;
}

export const POST_PRESETS: Record<PostQuality, PostSettings> = {
  low: {
    enabled: false,
    bloom: false,
    bloomStrength: 0,
    bloomRadius: 0,
    bloomThreshold: 1,
    ao: false,
    aoResolutionScale: 0.5,
    aoSamples: 8,
    aoRadius: 0.5,
    aoIntensity: 1,
    fxaa: false,
    grade: false,
    saturation: 1,
    contrast: 1,
    splitTone: 0,
    vignette: 0,
  },
  medium: {
    enabled: true,
    bloom: true,
    bloomStrength: 0.18,
    bloomRadius: 0.5,
    bloomThreshold: 0.9,
    ao: false,
    aoResolutionScale: 0.5,
    aoSamples: 8,
    aoRadius: 0.5,
    aoIntensity: 1,
    fxaa: true,
    grade: true,
    saturation: 1.1,
    contrast: 1.02,
    splitTone: 0.3,
    vignette: 0.1,
  },
  high: {
    enabled: true,
    bloom: true,
    bloomStrength: 0.22,
    bloomRadius: 0.6,
    bloomThreshold: 0.85,
    ao: true,
    aoResolutionScale: 0.5,
    aoSamples: 12,
    aoRadius: 0.6,
    aoIntensity: 0.8,
    fxaa: true,
    grade: true,
    saturation: 1.1,
    contrast: 1.02,
    splitTone: 0.3,
    vignette: 0.1,
  },
};

export function nextQuality(q: PostQuality): PostQuality {
  return POST_QUALITIES[(POST_QUALITIES.indexOf(q) + 1) % POST_QUALITIES.length]!;
}

/** Parses a ?post= value; anything unrecognised falls back to `fallback`. */
export function parseQuality(value: string | null | undefined, fallback: PostQuality): PostQuality {
  return POST_QUALITIES.find((q) => q === value) ?? fallback;
}

/**
 * Grades for the ?pbr=1 look (an action-RPG feel: deeper contact shadows, warm light against cool shade, firmer
 * contrast, a vignette that holds the eye on the party). They override the medium and high presets; `?grade=a|b|c`
 * picks one to compare, otherwise DEFAULT_PBR_GRADE applies.
 */
export type PbrGrade = 'a' | 'b' | 'c';

export const PBR_GRADES: Record<PbrGrade, Partial<PostSettings>> = {
  /** Warm storybook: gentle AO, warm/cool split, a little more contrast. */
  a: { aoIntensity: 1.25, aoRadius: 0.9, saturation: 1.08, contrast: 1.1, splitTone: 0.55, vignette: 0.22 },
  /** Moody: strong AO and contrast, slightly muted colour, a firm vignette (lightened after the first check). */
  b: { aoIntensity: 1.4, aoRadius: 1.0, saturation: 0.98, contrast: 1.13, splitTone: 0.65, vignette: 0.22 },
  /** Clean and bright: light AO, rich colour, mild contrast. */
  c: { aoIntensity: 1.05, aoRadius: 0.8, saturation: 1.16, contrast: 1.05, splitTone: 0.35, vignette: 0.14 },
};

export const DEFAULT_PBR_GRADE: PbrGrade = 'b';

/** The grade a page asks for: none with ?pbr=0 (the old look), else ?grade= when valid, else the default. */
export function pbrGradeFromSearch(search: string): PbrGrade | undefined {
  const q = new URLSearchParams(search);
  if (q.get('pbr') === '0') return undefined;
  const g = q.get('grade');
  return g === 'a' || g === 'b' || g === 'c' ? g : DEFAULT_PBR_GRADE;
}

/** A quality preset with the pbr grade laid over it (the low preset has no post chain and stays as it is). */
export function gradedPreset(quality: PostQuality, grade?: PbrGrade): PostSettings {
  const base = POST_PRESETS[quality];
  return grade && base.enabled ? { ...base, ...PBR_GRADES[grade] } : base;
}
