import crypto from 'node:crypto';

export interface StressPresetConfig {
  name: string;
  preset_xml?: string;
  preset_name?: string;
  base_preset?: string;
  stack_preset_xml?: string;
  stack_preset_name?: string;
  stack_scale?: number;
  size?: string;
  weights?: Record<string, number>;
  target_sliders?: string[];
  target_min_weight?: number;
  skip_smaller_than?: string;
  skip_negative_small?: boolean;
}

export const DEFAULT_CONFIG = {
  ENGINE_VERSION: '1.0',
  REF_BODY_OSP_PATH:
    'D:\\Modlists\\JOJ\\mods\\[NoDelete] Devourment Refactor\\CalienteTools\\BodySlide\\SliderSets\\DevourmentSE - Female.osp',
  REF_SLIDERSET_NAME: 'DevourmentSE - 3BAv2',
  MODS_DIR: 'D:\\Modlists\\JOJ\\mods',
  INPUT_MOD_PATH: 'D:\\Modlists\\JOJ\\mods\\TEWOBA Replacer (3BA)',
  OUTPUT_PREFIX: '[NoDelete] DV ',
  MO2_EXE_PATH: 'D:\\Modlists\\JOJ\\ModOrganizer.exe',
  CONVERT_FROM_ORIGINAL_MOD: true,
  PATCH_EXISTING_SLIDERS: true,
  ENABLE_STRESS_POSE_CALIBRATION: true,
  CLEAN_WORKSPACE_ON_SUCCESS: true,
  STRETCH_LIMIT_RATIO: 1.8,
  ENABLE_COARSE_STRETCH_FIX: false,
  SPLIT_UNBACKED_OSD_CHAINS: true,
  DEBUG_SPIKE_DIAG: true,
  RIGID_CHARM_MAX_VERTS: 250,
  RIGID_CHARM_MAX_EXTENT: 3.8,
  ENABLE_CLOSED_CHARM_FIX: true,
  PENETRATION_MARGIN: 0.46,
  SINGLE_SLIDER_MARGIN: 0.06,
  KNOT_MAX_FORWARD: 4.0,
  STRESS_SMOOTH_HOPS: 3,
  STRESS_SMOOTH_ITERS: 3,
  STRESS_SMOOTH_FACTOR: 0.35,
  STRESS_FEATHER_HOPS: 2,
  STRESS_FEATHER_ITERS: 2,
  NORMAL_ALIGNMENT_THRESHOLD: 0.25,
  FWD_DIR_HORIZONTAL_ONLY: false,
  CONSISTENT_REST_NORMALS: false,
  STRESS_TARGET_MIN_WEIGHT: 0.5,
  GROUP_PREFIX: 'DV ',
  PRESET_COMPAT_GROUPS: ['3BA', '3BBB', 'CBBE', '3BA Bodies', 'CBBE Bodies'],
};

export const IGNORE_SLIDER_KEYWORDS = [
  'zap', 'nipple', 'nipbgone', 'extranip', 'areola', 'labia', 'clit', 'innieoutie', 'anal',
  'vagina', 'pussy', 'pubic', 'crotch', 'cameltoe', 'navel', 'cutepuffy', 'seam', 'anklesize',
  'wristsize', 'neckfix', 'oldbaseshape', 'vanillasse', 'cbpc',
];

export const BODY_SHAPE_KEYWORDS = [
  'anus', 'vagina', 'labia', 'clit', 'pussy', 'genital', 'hands', 'femalehand', 'hand_',
  '_hand', '1stperson', 'fingers', 'feet', 'femalefoot', 'foot_', '_foot', 'nails',
  'toes', 'tongue', 'baseshape', 'schlong', 'penis', 'futa',
];

export const UPGRADE_EXISTING_KEYWORDS = [
  'belly', 'vore', 'bvore', 'prey', 'struggle', 'dv', 'ssbbw', 'plus', 'giant', 'pregnant',
  'pregnancy', 'breast', 'boob', 'squeeze', 'squish', 'push', 'cleavage', 'gravity',
  'doublemelon', 'torso', 'chest', 'muscle', 'butt', 'thigh', 'calf', 'waist', 'hip',
  'chubby', 'arm', 'back', 'rib', 'ribcage', 'leg', 'knee', 'tummy', 'applecheeks', 'roundass',
  'clavicle', 'sternum', 'groin', 'shoulder', '7b', 'unp',
];

export const SAFE_PREFIX_KEYWORDS = [
  'belly', 'vore', 'bvore', 'prey', 'pregnan', 'breast', 'boob', 'cleav',
  'gravity', 'doublemelon', 'torso', 'chest', 'muscle', 'butt', 'thigh',
  'calf', 'waist', 'chubby', 'tummy', 'clavicle', 'sternum', 'groin',
  'shoulder', 'giant', 'ssbbw', 'struggle', 'roundass', 'applecheeks',
];

export const ANATOMICAL_PREFIXES = ['fore', 'upper', 'lower', 'under', 'side', 'mid', 'inner', 'outer'];
export const ANATOMICAL_BASE_ROOTS = ['arm', 'boob', 'back', 'leg', 'hand', 'foot', 'thigh'];

export const STRESS_PRESETS: StressPresetConfig[] = [
  {
    name: 'BustierXL',
    preset_xml: '(HXR) Wenchbody Bustier XL.xml',
    preset_name: '(Hxr) Wenchbody Bustier XL',
    size: 'big',
    target_min_weight: 0.5,
    skip_negative_small: true,
  },
  {
    name: 'WinterOnBustier',
    base_preset: 'BustierXL',
    stack_preset_xml: '(HXR) WBB ASTM WGXXL1.2.xml',
    stack_scale: 0.7,
    size: 'big',
    weights: { NipBGone: 0.0 },
    target_min_weight: 0.5,
    skip_smaller_than: 'BustierXL',
    skip_negative_small: true,
  },
  {
    name: 'PlusOnBaphomet',
    preset_xml: 'Baphomet Body Plus.xml',
    preset_name: 'Baphomet Body Plus',
    stack_preset_xml: '(HXR) WBB ASTM WGXXL PLUS XL.xml',
    stack_preset_name: '(HXR) WBB ASTM WG PLUS XL',
    stack_scale: 0.75,
    size: 'big',
    target_min_weight: 0.25,
    skip_negative_small: false,
  },
  {
    name: 'DevourmentBelly',
    base_preset: 'WinterOnBustier',
    weights: {
      Belly: 1.1,
      BigBelly: 1.05,
      FatBelly: 0.9,
      PregnancyBelly: 0.85,
      'Giant belly (coldsteelj)': 1.03,
      'SSBBW WGBelly': 0.8,
      BellyFrontUpFat_v2: 0.8,
      BellyFrontDownFat_v2: 0.6,
      BellySideUpFat_v2: 1.8,
      BellySideDownFat_v2: 1.2,
      BellyUnder_v2: 1.5,
      'Vore prey belly': 1.0,
    },
    target_sliders: ['Giant belly (coldsteelj)', 'SSBBW WGBelly', 'Vore prey belly'],
  },
  {
    name: 'BVore',
    weights: { BVoreL: 1.0, BVoreR: 1.0, Breasts: 1.5, BreastGravity2: 1.5 },
    target_sliders: ['BVoreL', 'BVoreR'],
  },
];

const CAMEL_RE = /[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+/g;
const SPLIT_RE = /[^a-z0-9]+/g;

export function keywordMatches(name: string, keywords: string[]): boolean {
  if (!name) return false;
  const lower = name.toLowerCase();
  const rawTokens = new Set(lower.split(SPLIT_RE).filter(Boolean));
  const camelTokens = new Set((name.match(CAMEL_RE) || []).map((t) => t.toLowerCase()));
  const tokens = new Set([...rawTokens, ...camelTokens]);

  for (const kw of keywords) {
    if (kw.includes('_') || kw.length >= 6 || ['7b', 'unp', 'cbpc', 'bvore', 'ssbbw'].includes(kw)) {
      if (lower.includes(kw)) return true;
      continue;
    }
    if (tokens.has(kw) || tokens.has(`${kw}s`) || tokens.has(`${kw}es`)) {
      return true;
    }
    if (SAFE_PREFIX_KEYWORDS.some((p) => kw.startsWith(p) || p.startsWith(kw))) {
      for (const t of tokens) {
        if (t.startsWith(kw)) return true;
      }
    }
    if (ANATOMICAL_BASE_ROOTS.includes(kw)) {
      for (const pref of ANATOMICAL_PREFIXES) {
        if (tokens.has(pref + kw) || tokens.has(`${pref + kw}s`)) return true;
      }
    }
  }
  return false;
}

export function shouldIgnoreSlider(name: string): boolean {
  return keywordMatches(name, IGNORE_SLIDER_KEYWORDS);
}

export function shouldUpgradeExistingSlider(name: string): boolean {
  return keywordMatches(name, UPGRADE_EXISTING_KEYWORDS) && !shouldIgnoreSlider(name);
}

export function isBodyPartName(targetName: string, shapeName: string): boolean {
  return keywordMatches(targetName || '', BODY_SHAPE_KEYWORDS) || keywordMatches(shapeName || '', BODY_SHAPE_KEYWORDS);
}

export function classifySlider(name: string): {
  name: string;
  ignored: boolean;
  upgradeable: boolean;
  action: 'ignore' | 'upgrade_existing' | 'copy_existing_only';
} {
  const ignored = shouldIgnoreSlider(name);
  const upgradeable = !ignored && shouldUpgradeExistingSlider(name);
  return {
    name,
    ignored,
    upgradeable,
    action: ignored ? 'ignore' : upgradeable ? 'upgrade_existing' : 'copy_existing_only',
  };
}

export function computeConfigHash(overrides: Partial<typeof DEFAULT_CONFIG> = {}): string {
  const cfg = { ...DEFAULT_CONFIG, ...overrides };
  const payload = {
    engine_version: cfg.ENGINE_VERSION,
    patch_existing: cfg.PATCH_EXISTING_SLIDERS,
    enable_stress: cfg.ENABLE_STRESS_POSE_CALIBRATION,
    stretch_limit_ratio: cfg.STRETCH_LIMIT_RATIO,
    enable_coarse_stretch_fix: cfg.ENABLE_COARSE_STRETCH_FIX,
    enable_closed_charm_fix: cfg.ENABLE_CLOSED_CHARM_FIX,
    split_unbacked_osd_chains: cfg.SPLIT_UNBACKED_OSD_CHAINS,
    knot_max_forward: cfg.KNOT_MAX_FORWARD,
    stress_smooth: [
      cfg.STRESS_SMOOTH_HOPS,
      cfg.STRESS_SMOOTH_ITERS,
      cfg.STRESS_SMOOTH_FACTOR,
      cfg.STRESS_FEATHER_HOPS,
      cfg.STRESS_FEATHER_ITERS,
    ],
    charm_max_verts: cfg.RIGID_CHARM_MAX_VERTS,
    charm_max_extent: cfg.RIGID_CHARM_MAX_EXTENT,
    penetration_margin: cfg.PENETRATION_MARGIN,
    single_slider_margin: cfg.SINGLE_SLIDER_MARGIN,
    normal_threshold: cfg.NORMAL_ALIGNMENT_THRESHOLD,
    fwd_horiz: cfg.FWD_DIR_HORIZONTAL_ONLY,
    consistent_normals: cfg.CONSISTENT_REST_NORMALS,
  };
  return crypto.createHash('sha256').update(JSON.stringify(payload)).digest('hex').slice(0, 12);
}

export const APPLIED_SPIKE_FIXES = [
  {
    id: 'fix-1-dup-pass-c',
    file: 'MorphEngine.py',
    location: '_compute_pushout_vector (Pass C)',
    severity: 'critical',
    title: 'Removed duplicate unfiltered Pass C coarse-triangle loop',
    cause:
      'A duplicate `if np.any(c_pen):` block immediately re-accumulated every coarse triangle hit without the `ok_c > 0.20` normal compatibility filter, double-pushing vertices and injecting opposite-normal wrap-around spikes.',
    fix: 'Deleted the duplicate unfiltered loop so coarse sub-triangle pushes are weighted once and filtered by `bound_norms` alignment.',
  },
  {
    id: 'fix-2-cleavage-taper',
    file: 'MorphEngine.py',
    location: '_compute_pushout_vector (cleavage corridor)',
    severity: 'medium',
    title: 'Feathered cleavage-corridor X taper instead of binary cutoff',
    cause:
      'Hard zeroing `|x| < 2.5` created sharp step discontinuities along the center sternum edge when nearby vertices sat just inside or outside `x = 2.5`.',
    fix: 'Replaced the binary mask with a smooth linear X-taper (`clip((|x| - 1.5) / 1.5, 0, 1)`) while preserving full coarse-mesh pushout thresholds.',
  },
  {
    id: 'fix-3-transport-rot',
    file: 'MorphEngine.py',
    location: '_transport_binding_delta',
    severity: 'high',
    title: 'Guarded binding rotational correction against inverted morphed normals',
    cause:
      'Unlike `_compute_pushout_vector`, `_transport_binding_delta` had no normal-inversion guard on `morph_n`, letting inverted body triangles flip `n_diff` by ~2.0 and fling offset vertices.',
    fix: 'Added `morph_n` vs `bound_rest_norm` inversion fallback (`dot < -0.10`) in `rot_corr`.',
  },
  {
    id: 'fix-4-cleav-ramp-front',
    file: 'MorphEngine.py',
    location: 'apply_cleavage_corridor_bridge (ramp_m)',
    severity: 'critical',
    title: 'Restricted cleavage abdomen-to-bra ramp to front-of-body vertices (y >= 1.5)',
    cause:
      '`ramp_m` checked only `z in [84, 94.5]` and `|x| <= 4.2` with no `y` filter, so wrap-around torso pieces had their back spine (`y < 0`) overwritten with front breast cup deltas—injecting back-torso spikes on `SSBBW*` and `Breast*` sliders.',
    fix: 'Added `(armor_verts[:, 1] >= 1.5)` to `ramp_m`.',
  },
];



