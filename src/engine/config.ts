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
  OUTPUT_MOD_PATH: '',
  TEST_COPY_SUFFIX: ' NoStress',
  MO2_EXE_PATH: 'D:\\Modlists\\JOJ\\ModOrganizer.exe',
  CONVERT_FROM_ORIGINAL_MOD: true,
  PATCH_EXISTING_SLIDERS: true,
  ENABLE_STRESS_POSE_CALIBRATION: true,
  CLEAN_WORKSPACE_ON_SUCCESS: true,
  WRITE_METRICS_CSV: false,
  PAUSE_ON_FINISH: true,
  PARALLEL_WORKERS: 0,
  PARALLEL_MAX_AUTO_WORKERS: 6,
  PROFILE_FIRST_OSP: false,
  KDTREE_THREADS: -1,
  DEBUG_CLIP_DIAG: false,
  DEBUG_SPIKE_DIAG: true,
  STRETCH_LIMIT_RATIO: 1.8,
  ENABLE_COARSE_STRETCH_FIX: false,
  SPLIT_UNBACKED_OSD_CHAINS: true,
  WORKER_CACHE_MAX_SHAPES: 48,
  AUTO_ENABLE_IN_MO2: true,
  MO2_PLACEMENT: 'BOTTOM',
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
    stack_preset_xml:
      'D:\\Modlists\\JOJ\\mods\\[NoDelete] zRacemenuPresetsSettings\\CalienteTools\\BodySlide\\SliderPresets\\(HXR) WBB ASTM WGXXL1.2.xml',
    stack_preset_name: '',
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
    title: 'Removed duplicate unfiltered Pass C coarse-triangle loop (ws4_h0)',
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
    location: '_transport_binding_delta (inv_n)',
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
    title: 'Restricted cleavage abdomen-to-bra ramp to front-of-body vertices (ws4_h8)',
    cause:
      '`ramp_m` checked only `z in [84, 94.5]` and `|x| <= 4.2` with no `y` filter, so wrap-around torso pieces had their back spine (`y < 0`) overwritten with front breast cup deltas—injecting back-torso spikes on `SSBBW*` and `Breast*` sliders.',
    fix: 'Added `(armor_verts[:, 1] >= 1.5)` to `ramp_m`.',
  },
  {
    id: 'fix-5-h9b-cord-z-guard',
    file: 'MorphEngine.py',
    location: 'apply_cleavage_corridor_bridge (Case 4 cord_m)',
    severity: 'high',
    title: 'Guarded Case 4 cord_m with rib/upper-chest Z gate (ws4_h9b — Production)',
    cause:
      'Case 4 `cord_m` could capture lower-torso/abdomen vertices on small islands, causing `Abs 3 Upper` `v239` tearing.',
    fix: 'Guarded `cord_m` with `(is_rib or (isl_size <= 160 and float(rz_full.max()) >= 92.5))`, producing production engine `ac79f3` (`fp=5f532ce1a946`).',
  },
];

export const CHECKPOINT_INFO = {
  date: '2026-12-17',
  productionEngine: 'H9b (ac79f3)',
  productionCanary: 'ws4_h9b_cord_z_guard_20261215_132621_777_p13416',
  productionFingerprint: '5f532ce1a946',
  shadowBranch: 'ws5/solver-v2-prototype',
  shadowObserverEngine: '5bd0c127821a',
  judgeVersion: '1.4',
  latestCompletedExperiment: 'P10d',
  nextExperiment: 'P11a',
  summary:
    'H9b remains production on main. P10d closed the Cloak-main body-normal direction trial after failing the strict gate (full Plus 28° buried cloth 63.88u² vs 64.72u² P10c and 74.80u² H9b; folds regressed in 6 poses; 11 already-strained edges exceeded tolerance). WS5 now pivots to P11a–P11c: capturing and attributing earlier single-slider conforming and stretch-limiting corrections before stress calibration.',
  adoptionGates: [
    'Zero passing-control or Tier 1 regressions across Compare v2',
    'Equal or later first-failure t on >= 90% of shapes',
    '>= 30% fewer shapes with confirmed penetration or spikes across sweep',
    'Runtime <= 2x current solver; peak RSS tracked against 1.5 GB/worker soft target',
    'Deterministic outputs across two consecutive runs + owner visual approval',
  ],
  hardRules: [
    { id: 'R1', name: 'No Silent Drift', detail: 'Solver/Config changes must pass golden check byte-for-byte unless Gate G6 is invoked.' },
    { id: 'R2', name: 'Single Engine Writer', detail: 'Edit MorphEngine.py / Converter.py only when WS4/WS5 explicitly targets solver behavior.' },
    { id: 'R3', name: 'Judge Isolation', detail: 'Metrics.py imports only numpy, scipy, and stdlib — never MorphEngine, Converter, Config, or pynifly.' },
    { id: 'R4', name: 'Referee Principle', detail: 'Improvement claims require Compare v2 showing zero regressions on passing controls.' },
    { id: 'R5', name: 'Human Exclusivity', detail: 'Only owner runs accept --human-confirm, golden record, or edits Hard List.' },
    { id: 'R6', name: 'Read-Only Originals', detail: 'Never modify original mod folders; bench runs write strictly under .dv_bench/runs/<run_id>/.' },
    { id: 'R7', name: 'Geometry Invariants', detail: 'Preserve Pass A inv_n, cleavage req_clear/bilateral pinch, harmonic bridge/knots, midline X-clamp, tucked principle, overhang separation, extremity flood-fill, and rigid charms.' },
  ],
};

export const WORKSTREAMS = [
  {
    id: 'WS0',
    title: 'Audit & Reconcile',
    status: 'completed',
    artifact: 'Golden check + Config baseline',
    notes: 'Verified baseline preset stacking weights and invariants; ENABLE_COARSE_STRETCH_FIX=False kept.',
  },
  {
    id: 'WS1',
    title: 'Judge Calibration',
    status: 'completed',
    artifact: 'Metrics.py v1.4 (fp=b568098ab2df)',
    notes: 'Adaptive <=1.5u triangle sampling, compute_folds (0.75), overhang_dz=8.0, inward-lining exclusion. 18 human labels: 11/18 ClipAgree, 11/18 DistortAgree.',
  },
  {
    id: 'WS2',
    title: 'Continuous Weight Sweep',
    status: 'completed',
    artifact: 'Bench.py sweep (fp=bfe5bcaff704)',
    notes: 'Deterministic 0.0..1.0 (0.1 step) sweep on BustierXL, PlusOnBaphomet, WG1.2Only, PlusXLOnly (582.2s).',
  },
  {
    id: 'WS3',
    title: 'Feasibility Ceiling',
    status: 'completed',
    artifact: 'ceiling_latest.json (fp=ac728dbc1a25)',
    notes: '47 grouped shapes scored unconstrained to 0.46u margin: 4 fixable, 10 mesh-limited, 33 needs-geometry (742.3s).',
  },
  {
    id: 'WS4',
    title: 'Phase 4 Completion',
    status: 'closed',
    artifact: 'H9b (ac79f3 / fp=5f532ce1a946)',
    notes: 'H0, inv_n, H8, H9b landed. H11/H11b rejected (23/35 regressed). H12 (cleavage canyon) & H13 (collar rim) deferred to WS5.',
  },
  {
    id: 'WS5',
    title: 'SolverV2 & Native Attribution',
    status: 'in_progress',
    artifact: 'ws5/solver-v2-prototype (5bd0c127821a)',
    notes: 'P0–P10d shadow trials complete; direction trial closed at P10d. Next: P11a early-stage capture (conform_single_slider_delta & limit_delta_stretch).',
  },
  {
    id: 'WS6',
    title: 'Housekeeping',
    status: 'pending',
    artifact: 'tools/ablate.py, Config_local.py',
    notes: 'Rolling status.md, clean_path_arg drive root fix, separate Config_local.py, DEBUG_SPIKE_DIAG=False.',
  },
  {
    id: 'WS7',
    title: 'BVore on Base Preset',
    status: 'pending',
    artifact: 'BVoreOnWinter (caps: 5.0u / 13%)',
    notes: 'Low priority 2-stage check strictly isolated to BVoreL/BVoreR.',
  },
];

export const PRESET_TIERS = [
  {
    tier: 'Tier 1 (Primary)',
    scenario: 'BustierXL + t * WGXXL1.2 (WinterOnBustier)',
    calibratedScale: 't = 0.70 (swept t = 0.0..1.0)',
    keyWeights: 'Breasts: 1.53 -> 3.357 (4.14 @1.0) · BreastsSmall: -1.20 -> -3.44 (-4.40 @1.0) · BreastsNewSH: 1.30 -> 2.805 · BreastCenter: 1.00 -> 1.728',
    gateRule: 'Must look clean with zero spikes/kinks across the full 0%–100% WW sweep.',
  },
  {
    tier: 'Tier 2 (Secondary)',
    scenario: 'Baphomet Body Plus + t * WGXXL PLUS XL (PlusOnBaphomet)',
    calibratedScale: 't = 0.75 (swept t = 0.0..1.0)',
    keyWeights: 'Breasts: 1.50 -> 2.3625 (2.65 @1.0) · BreastsSmall: -0.50 -> -1.625 (-2.00 @1.0) · BreastsNewSH: 0.50 -> 1.25 · BreastCenter: 0.00 -> 0.75',
    gateRule: 'Must look fine across 0%–100% WW sweep; injects WG/SSBBW sliders missing from stock 3BA.',
  },
  {
    tier: 'Tier 3 (Temporary)',
    scenario: 'DevourmentBelly, BVore',
    calibratedScale: 'Configured inline stacks',
    keyWeights: 'DevourmentBelly (Giant belly 1.03, SSBBW WGBelly 0.80, Vore prey belly 1.00) · BVore (BVoreL/R 1.0, Breasts 1.5)',
    gateRule: 'Passable under caps (BVore 5.0u / 13%); edits strictly isolated to target_sliders, never regress Tiers 1–2.',
  },
];

export const NATIVE_GUARDS_SUMMARY = {
  total: 27,
  breakdown: '11 BustierXL sweep (t=0.0..1.0) + 11 PlusOnBaphomet sweep (t=0.0..1.0) + configured WinterOnBustier (0.70) + configured PlusOnBaphomet (0.75) + standalone PlusXLOnly@1 + DevourmentBelly + BVore',
};

export const WS5_CLOAK_TRIALS = [
  {
    id: 'H9b',
    label: 'H9b Baseline (Native)',
    flags: 'Production baseline (engine ac79f3 / 5bd0c127821a)',
    fullPlus28Buried: 74.80,
    cfgPlus28Buried: 42.56,
    largestPatch28: 105.32,
    guardsConf: 365,
    guardsPoke: 244,
    guardsFold: 563,
    guardsSpk: 35,
    verdict: 'Production',
    note: 'Observer vs serialized discrepancy found in P8b (.779–.955u max), traced in P9a to 9 native-only weighted fixed fields (VanillaSSEHi/Lo, NippleUp, etc.).',
  },
  {
    id: 'P9a',
    label: 'P9a Fixed-Context Replay',
    flags: '--native-context-replay',
    fullPlus28Buried: 63.16,
    cfgPlus28Buried: 6.96,
    largestPatch28: null,
    guardsConf: 196,
    guardsPoke: 95,
    guardsFold: 604,
    guardsSpk: 68,
    verdict: 'Rejected (validated context)',
    note: 'Cut configured Plus 28° burial by 83.6% (42.56->6.96u²), proving missing fixed context dominates over body mismatch; regressed spikes/folds/tucked.',
  },
  {
    id: 'P9b (raw)',
    label: 'P9b Raw Full-Endpoint',
    flags: '--native-endpoint-replay',
    fullPlus28Buried: 22.36,
    cfgPlus28Buried: 0.0,
    largestPatch28: 25.60,
    guardsConf: 108,
    guardsPoke: 40,
    guardsFold: 501,
    guardsSpk: 14,
    verdict: 'Diagnostic upper bound (failed)',
    note: 'Unprotected upper bound closed configured Plus burial (0u²) and cut full Plus to 22.36u², but regressed 1,898 tucked rows & 4 sliders. Protected P9b reverted on 2e-5u base drift.',
  },
  {
    id: 'P9b1',
    label: 'P9b1 Serialization Repair',
    flags: '--native-endpoint-replay --native-endpoint-serialization-repair',
    fullPlus28Buried: 63.40,
    cfgPlus28Buried: 32.64,
    largestPatch28: 88.96,
    guardsConf: 315,
    guardsPoke: null,
    guardsFold: null,
    guardsSpk: null,
    verdict: 'Rejected',
    note: 'Reverted 4/8 singleton groups to satisfy 2e-5u base drift; zero tucked regressions, but failed on 5/1 new raw confirmed and 3/4 slider regressions.',
  },
  {
    id: 'P10',
    label: 'P10 Native Patch Repair',
    flags: '--native-patch-repair',
    fullPlus28Buried: 60.56,
    cfgPlus28Buried: null,
    largestPatch28: 91.08,
    guardsConf: 315,
    guardsPoke: 204,
    guardsFold: 552,
    guardsSpk: 35,
    verdict: 'Rejected',
    note: 'Targeted connected buried cloth directly; 8 newly strained edges remained after rollback, folds regressed in 4 poses, smear in 3, stretch in 4.',
  },
  {
    id: 'P10b',
    label: 'P10b Strain-Guarded Patch',
    flags: '--native-patch-repair --native-patch-strain-guard',
    fullPlus28Buried: 45.32,
    cfgPlus28Buried: 11.76,
    largestPatch28: 75.84,
    guardsConf: 222,
    guardsPoke: 108,
    guardsFold: 612,
    guardsSpk: 37,
    verdict: 'Rejected',
    note: 'Best area reduction (45.32u²), zero new strain crossings/tucked regressions, but 19 worst-edge regressions on 3 already-strained H9b edges + 10 fold regressions.',
  },
  {
    id: 'P10c',
    label: 'P10c Existing-Strain Guard',
    flags: '--native-patch-repair --native-patch-strain-guard --native-patch-existing-strain-guard',
    fullPlus28Buried: 64.72,
    cfgPlus28Buried: 35.68,
    largestPatch28: null,
    guardsConf: 313,
    guardsPoke: 200,
    guardsFold: 552,
    guardsSpk: 35,
    verdict: 'Rejected',
    note: 'Capped already-strained edges; cut regressions (folds 10->3, edge 19->5), but lost most of P10b burial reduction and 109 edges drifted >1e-6u post-serialization.',
  },
  {
    id: 'P10d',
    label: 'P10d Body-Normal Direction',
    flags: '--native-patch-repair --native-patch-strain-guard --native-patch-existing-strain-guard --native-patch-geometry-audit --native-patch-surface-direction',
    fullPlus28Buried: 63.88,
    cfgPlus28Buried: 37.36,
    largestPatch28: null,
    guardsConf: 313,
    guardsPoke: 228,
    guardsFold: 574,
    guardsSpk: 35,
    verdict: 'Rejected (trial closed)',
    note: 'Reached 20.20u² unprojected, but strain projection reverted to 63.88u²; folds regressed in 6 poses, 11 strained edges grew >1e-6u. Direction trial closed.',
  },
];

export const WS5_P11_PLAN = {
  currentTask: 'P11a',
  hypothesis:
    'Some converter-generated single-slider corrections may accumulate or conflict across shared sliders before stress calibration under real OBody + WinterWeight stacks (including signed weights and values > 1.0).',
  tasks: [
    {
      id: 'P11a',
      status: 'Scoped (Gemini)',
      title: 'Capture earlier single-slider & limiter corrections',
      scope:
        'Opt-in serial diagnostic in tools/ws5_*.py (no production edits). Trace conform_single_slider_delta, nested _compute_pushout_vector, and single-slider Converter.limit_delta_stretch using stable shape identity + slider name. Distinguish authored upgrade vs generated vs unchanged paths, verify pre-stress observer parity, test synthetically.',
    },
    {
      id: 'P11b',
      status: 'Queued (after P11a)',
      title: 'Native replay & --native-correction-trace',
      scope:
        'Wire mutually exclusive --native-correction-trace in tools/ws5_probe.py reusing P9a fixed-context reconciliation across all 27 native guards. Sum signed weighted XYZ deltas before taking norms; verify byte-for-byte H9b parity and test Blades/Steel Pauldron canaries first, then Imperial Light Cloak-main & Gorget.',
    },
    {
      id: 'P11c',
      status: 'Queued (after P11b)',
      title: 'Stage-by-stage defect attribution',
      scope:
        'Using matched snapshots and fixed vertex/edge/face IDs, pinpoint where penetration, body poke, folds, strain, spikes, and fit defects first appear, worsen, persist, or clear — and separate transport/rim/smoothing/bridge from authored upgrade, stress, and OSD serialization.',
    },
  ],
  decisionMatrix: [
    { evidence: 'Defect already present at generated push entry', action: 'Trace transport, rim blending, smoothing, and first bridge separately before editing.' },
    { evidence: 'Defect first appears during authored upgrade or generated correction', action: 'Isolate the implicated operation in shadow replay on that path only with identical protections.' },
    { evidence: 'Defect first appears during stress', action: 'Split residual computation from slider redistribution for the implicated calibration call.' },
    { evidence: 'Defect appears only after writing', action: 'Investigate OSD ownership, transforms, inversion, and serialization before solver changes.' },
  ],
};

export const SOLVER_V2_SPEC = {
  file: 'SolverV2.py',
  plannedConfigFlag: 'Config.SOLVER_V2 = False (not adopted)',
  maxActiveSliders: 15,
  maxSliderDelta: 2.0,
  tuckedRule: 'rest_sd < -0.05 ? rest_sd : target_clearance',
  stageA1: 'Implemented & isolated: cyclic half-space projections with per-slider vector-norm caps (<=2.0u), non-mutating inputs, 11 synthetic tests (5,632 rows / 1 sweep in 0.190s, residual ~2.22e-16).',
  stageA2: 'Shadow probe active in tools/ws5_probe.py with observer-aware engine 5bd0c127821a; H9b remains production.',
};

export const APPLIED_EXPLANATION_VERSION = '2026-12-17';
