import express from 'express';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer as createViteServer } from 'vite';
import {
  APPLIED_SPIKE_FIXES,
  CHECKPOINT_INFO,
  DEFAULT_CONFIG,
  MAX_PEN_CHECK,
  NATIVE_GUARDS_SUMMARY,
  OWNER_REVIEW_STAGES,
  PANEL_RESULTS,
  PRESET_TIERS,
  PROJECT_STEPS,
  SOLVER_V2_SPEC,
  STRESS_PRESETS,
  WORKSTREAMS,
  WS5_CLOAK_TRIALS,
  WS5_P11_PLAN,
  classifySlider,
  computeConfigHash,
} from './src/engine/config.ts';
import {
  type BenchRunData,
  compareRunsV2,
  confPct,
  groupIdenticalRecords,
  judgeClipLabel,
  judgeDistortLabel,
  shortLabel,
  smearPct,
  sortSeverityScore,
} from './src/engine/report.ts';
import { inspectBodySlideXml } from './src/engine/xmlInspector.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const BENCH_DIR = path.join(__dirname, '.dv_bench');

const RUN_FILES = new Map<string, string>([
  ['fast', 'baselines/fast.json'],
  ['fast_v12_legacy', 'baselines/fast_v12_legacy.json'],
]);
const ALLOWED_VERDICTS = new Set(['investigate', 'accepted', 'rejected', 'kept', 'closed', 'pending']);
const MAX_ADDED_EXPERIMENTS = 200;
const MAX_XML_CHARS = 256_000;
const MAX_SLIDER_INPUT_COUNT = 500;
const MAX_CUSTOM_RECORDS = 2000;

function resolveConfined(relPath: string, baseDir = BENCH_DIR): string | null {
  const baseResolved = path.resolve(baseDir);
  const full = path.resolve(baseResolved, relPath);
  if (full !== baseResolved && !full.startsWith(baseResolved + path.sep)) {
    return null;
  }
  return full;
}

function readJsonSafe<T>(relPath: string, baseDir = BENCH_DIR): T | null {
  const full = resolveConfined(relPath, baseDir);
  if (!full || !fs.existsSync(full)) return null;
  try {
    return JSON.parse(fs.readFileSync(full, 'utf-8')) as T;
  } catch {
    return null;
  }
}

function readTextSafe(relPath: string, baseDir = BENCH_DIR): string {
  const full = resolveConfined(relPath, baseDir);
  if (!full || !fs.existsSync(full)) return '';
  try {
    return fs.readFileSync(full, 'utf-8');
  } catch {
    return '';
  }
}

const textFileCache = new Map<string, { mtimeMs: number; size: number; content: string }>();

function readTextCached(relPath: string, baseDir = BENCH_DIR): string {
  const full = resolveConfined(relPath, baseDir);
  if (!full) return '';
  try {
    const stat = fs.statSync(full);
    const cached = textFileCache.get(full);
    if (cached && cached.mtimeMs === stat.mtimeMs && cached.size === stat.size) {
      return cached.content;
    }
    const content = fs.readFileSync(full, 'utf-8');
    textFileCache.set(full, { mtimeMs: stat.mtimeMs, size: stat.size, content });
    return content;
  } catch {
    return '';
  }
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function parseFiniteNumber(value: unknown, fallback: number): number | null {
  if (value === undefined || value === null) return fallback;
  if (typeof value === 'boolean') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function loadExperiments(): Array<Record<string, unknown>> {
  const raw = readTextSafe('experiments.jsonl');
  if (!raw.trim()) return [];
  return raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      try {
        return JSON.parse(line) as Record<string, unknown>;
      } catch {
        return null;
      }
    })
    .filter((item): item is Record<string, unknown> => item !== null);
}

const inMemoryExperiments = loadExperiments();

const initialExperimentCount = inMemoryExperiments.length;

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '1mb' }));
  app.use('/review-images', express.static(path.join(__dirname, 'docs/images/ws5-owner-review')));

  app.get('/api/overview', (_req, res) => {
    const testPack = readJsonSafe<Record<string, unknown>>('test_pack.json');
    const golden = readJsonSafe<Record<string, unknown>>('golden/default.json');
    const fast = readJsonSafe<BenchRunData>('baselines/fast.json');
    const ceiling = readJsonSafe<{ counts?: Record<string, number>; fingerprint?: Record<string, unknown>; params?: Record<string, unknown> }>('ceiling_latest.json');
    const statusMd = readTextSafe('status.md');

    const fastRecords = fast?.records || [];
    const grouped = groupIdenticalRecords(fastRecords);
    const totalSpikes = grouped.reduce((acc, g) => acc + Number(g.rep.spike_verts || 0), 0);
    const totalConf = grouped.reduce((acc, g) => acc + Number(g.rep.pen_confirmed || 0), 0);
    const totalPoke = grouped.reduce((acc, g) => acc + Number(g.rep.body_poke || 0), 0);
    const worstEdge = grouped.reduce((mx, g) => Math.max(mx, Number(g.rep.worst_edge_stretch || 0)), 0);
    const cleanShapes = grouped.filter(
      ({ rep }) =>
        (rep.pen_confirmed || 0) === 0 &&
        (rep.pen_tris || 0) === 0 &&
        (rep.body_poke || 0) === 0 &&
        (rep.spike_verts || 0) === 0 &&
        (rep.fold_tris || 0) === 0 &&
        (rep.crush || 0) === 0,
    ).length;

    res.json({
      config: DEFAULT_CONFIG,
      configHash: computeConfigHash(),
      stressPresets: STRESS_PRESETS,
      appliedSpikeFixes: APPLIED_SPIKE_FIXES,
      checkpoint: CHECKPOINT_INFO,
      workstreams: WORKSTREAMS,
      projectSteps: PROJECT_STEPS,
      panelResults: PANEL_RESULTS,
      ownerReviewStages: OWNER_REVIEW_STAGES,
      maxPenCheck: MAX_PEN_CHECK,
      presetTiers: PRESET_TIERS,
      nativeGuards: NATIVE_GUARDS_SUMMARY,
      solverV2Spec: SOLVER_V2_SPEC,
      testPack,
      golden,
      statusMd,
      metricsSummary: {
        groupedShapes: grouped.length,
        cleanShapes,
        totalSpikes,
        totalConf,
        totalPoke,
        worstEdge,
        baselineFingerprint: fast?.fingerprint || null,
        ceilingCounts: ceiling?.counts || null,
        ceilingFingerprint: ceiling?.fingerprint || null,
        experimentCount: inMemoryExperiments.length,
      },
    });
  });

  app.get('/api/bench/runs', (req, res) => {
    const runId = typeof req.query.run === 'string' ? req.query.run : 'fast';
    const relPath = RUN_FILES.get(runId);
    if (!relPath) {
      res.status(400).json({ error: 'Invalid benchmark run identifier.' });
      return;
    }
    const data = readJsonSafe<BenchRunData>(relPath);
    if (!data) {
      res.status(404).json({ error: `Benchmark run '${runId}' not found.` });
      return;
    }

    const grouped = groupIdenticalRecords(data.records || [])
      .map(({ rep, aliases }) => ({
        ...rep,
        aliases,
        label: shortLabel(rep, aliases.length - 1),
        conf_pct: Number(confPct(rep).toFixed(2)),
        smear_pct: Number(smearPct(rep).toFixed(2)),
        severity: Number(sortSeverityScore(rep).toFixed(2)),
      }))
      .sort((a, b) => b.severity - a.severity);

    res.json({
      runId,
      extra: data.extra || null,
      fingerprint: data.fingerprint || null,
      shapes: grouped,
    });
  });

  app.post('/api/bench/compare', (req, res) => {
    const body = isPlainObject(req.body) ? req.body : {};
    const runA = typeof body.runA === 'string' ? body.runA : 'fast_v12_legacy';
    const runB = typeof body.runB === 'string' ? body.runB : 'fast';
    const relA = RUN_FILES.get(runA);
    const relB = RUN_FILES.get(runB);
    if (!relA || (!body.customRunB && !relB)) {
      res.status(400).json({ error: 'Invalid benchmark run identifier.' });
      return;
    }

    let dataB: BenchRunData | null = null;
    if (body.customRunB !== undefined) {
      if (
        !isPlainObject(body.customRunB) ||
        !Array.isArray(body.customRunB.records) ||
        body.customRunB.records.length > MAX_CUSTOM_RECORDS ||
        !body.customRunB.records.every((r) => isPlainObject(r))
      ) {
        res.status(400).json({ error: `customRunB must be an object with a records array (max ${MAX_CUSTOM_RECORDS} items).` });
        return;
      }
      dataB = body.customRunB as unknown as BenchRunData;
    } else if (relB) {
      dataB = readJsonSafe<BenchRunData>(relB);
    }

    const dataA = readJsonSafe<BenchRunData>(relA);
    if (!dataA || !dataB) {
      res.status(404).json({ error: 'Unable to load benchmark runs for comparison.' });
      return;
    }
    res.json(compareRunsV2(dataA, dataB));
  });

  app.get('/api/bench/ceiling', (_req, res) => {
    const ceiling = readJsonSafe<Record<string, unknown>>('ceiling_latest.json');
    const ceilingTxt = readTextSafe('ceiling_latest.txt');
    if (!ceiling) {
      res.status(404).json({ error: 'ceiling_latest.json not found' });
      return;
    }
    res.json({ ...ceiling, textSummary: ceilingTxt });
  });

  app.get('/api/bench/visual-labels', (_req, res) => {
    const labels = readJsonSafe<Record<string, unknown>>('visual_labels.json');
    const extra = readJsonSafe<Record<string, unknown>>('visual_labels_extra.json');
    res.json({ labels, extra });
  });

  app.post('/api/bench/judge-eval', (req, res) => {
    const body = isPlainObject(req.body) ? req.body : {};
    const pen_confirmed = parseFiniteNumber(body.pen_confirmed, 0);
    const pen_tris = parseFiniteNumber(body.pen_tris, 0);
    const body_poke = parseFiniteNumber(body.body_poke, 0);
    const pen_max = parseFiniteNumber(body.pen_max, 0);
    const n_contact = parseFiniteNumber(body.n_contact, 100);
    const spike_verts = parseFiniteNumber(body.spike_verts, 0);
    const fold_tris = parseFiniteNumber(body.fold_tris, 0);
    const tris_count = parseFiniteNumber(body.tris_count, 500);
    const worst_edge_stretch = parseFiniteNumber(body.worst_edge_stretch, 1.0);
    const stretch_edges = parseFiniteNumber(body.stretch_edges, 0);
    const crush = parseFiniteNumber(body.crush, 0);
    const smear = parseFiniteNumber(body.smear, 0);

    const nums = [
      pen_confirmed, pen_tris, body_poke, pen_max, n_contact,
      spike_verts, fold_tris, tris_count, worst_edge_stretch,
      stretch_edges, crush, smear,
    ];
    if (nums.some((n) => n === null || n < 0)) {
      res.status(400).json({ error: 'All judge metrics must be finite non-negative numbers.' });
      return;
    }

    const clip_judge = judgeClipLabel({
      pen_confirmed: pen_confirmed!,
      pen_tris: pen_tris!,
      body_poke: body_poke!,
      pen_max: pen_max!,
      n_contact: n_contact!,
    });
    const distort_judge = judgeDistortLabel({
      spike_verts: spike_verts!,
      fold_tris: fold_tris!,
      tris_count: tris_count!,
      worst_edge_stretch: worst_edge_stretch!,
      stretch_edges: stretch_edges!,
      crush: crush!,
      smear: smear!,
    });

    res.json({ clip_judge, distort_judge });
  });

  app.get('/api/experiments', (_req, res) => {
    const trace = readTextSafe('ws4_trace_latest.txt');
    const ablate = readTextSafe('ablate_latest.txt');
    const handoffMd = readTextCached('AGENT_HANDOFF.md', __dirname);
    const geminiBriefMd = readTextCached('docs/GEMINI_WS5.md', __dirname);
    const ws5HistoryMd = readTextCached('docs/WS5_EXPERIMENT_HISTORY.md', __dirname);
    res.json({
      experiments: [...inMemoryExperiments].reverse(),
      ws4Trace: trace,
      ablateLatest: ablate,
      cloakTrials: WS5_CLOAK_TRIALS,
      p11Plan: WS5_P11_PLAN,
      solverV2Spec: SOLVER_V2_SPEC,
      docs: {
        handoffMd,
        geminiBriefMd,
        ws5HistoryMd,
      },
    });
  });

  app.post('/api/experiments', (req, res) => {
    const body = isPlainObject(req.body) ? req.body : {};
    const task = typeof body.task === 'string' ? body.task.trim() : '';
    const hypothesis = typeof body.hypothesis === 'string' ? body.hypothesis.trim() : '';
    const rawVerdict = typeof body.verdict === 'string' ? body.verdict.trim().toLowerCase() : 'investigate';
    const notes = typeof body.notes === 'string' ? body.notes.trim() : '';

    if (!task || !hypothesis) {
      res.status(400).json({ error: 'task and hypothesis are required' });
      return;
    }
    if (task.length > 120 || hypothesis.length > 1000 || notes.length > 2000) {
      res.status(400).json({ error: 'Input exceeds maximum allowed length.' });
      return;
    }
    if (!ALLOWED_VERDICTS.has(rawVerdict)) {
      res.status(400).json({ error: 'Invalid verdict value.' });
      return;
    }
    if (inMemoryExperiments.length >= initialExperimentCount + MAX_ADDED_EXPERIMENTS) {
      res.status(429).json({ error: 'In-memory experiment log limit reached.' });
      return;
    }

    const entry = {
      timestamp: new Date().toISOString(),
      id: `web_${Date.now()}`,
      author: 'workbench',
      task,
      change: 'MorphEngine.py / Converter.py',
      hypothesis,
      verdict: rawVerdict,
      notes,
      summary: {},
    };
    inMemoryExperiments.push(entry);
    res.status(201).json(entry);
  });

  app.post('/api/tools/classify-sliders', (req, res) => {
    const body = isPlainObject(req.body) ? req.body : {};
    const raw = body.sliders;
    const list: string[] = Array.isArray(raw)
      ? raw.slice(0, MAX_SLIDER_INPUT_COUNT).map((s) => String(s).trim().slice(0, 128)).filter(Boolean)
      : typeof raw === 'string'
        ? raw
            .slice(0, 64_000)
            .split(/[\r\n,]+/)
            .map((s) => s.trim().slice(0, 128))
            .filter(Boolean)
            .slice(0, MAX_SLIDER_INPUT_COUNT)
        : [];
    res.json({ results: list.map((name) => classifySlider(name)) });
  });

  app.post('/api/tools/inspect-xml', (req, res) => {
    const body = isPlainObject(req.body) ? req.body : {};
    const xml = body.xml;
    if (!xml || typeof xml !== 'string') {
      res.status(400).json({ error: 'xml string is required' });
      return;
    }
    if (xml.length > MAX_XML_CHARS) {
      res.status(400).json({ error: `xml exceeds maximum allowed length (${MAX_XML_CHARS} characters).` });
      return;
    }
    res.json(inspectBodySlideXml(xml));
  });

  app.post('/api/tools/config-hash', (req, res) => {
    const body = isPlainObject(req.body) ? req.body : {};
    const overrides: Partial<typeof DEFAULT_CONFIG> = {};
    const numKeys = [
      'STRETCH_LIMIT_RATIO',
      'KNOT_MAX_FORWARD',
      'STRESS_SMOOTH_HOPS',
      'STRESS_SMOOTH_ITERS',
      'STRESS_SMOOTH_FACTOR',
      'STRESS_FEATHER_HOPS',
      'STRESS_FEATHER_ITERS',
      'RIGID_CHARM_MAX_VERTS',
      'RIGID_CHARM_MAX_EXTENT',
      'PENETRATION_MARGIN',
      'SINGLE_SLIDER_MARGIN',
      'NORMAL_ALIGNMENT_THRESHOLD',
      'ACTIVE_SET_CLEAR_MAX_ROUNDS',
    ] as const;
    const boolKeys = [
      'PATCH_EXISTING_SLIDERS',
      'ENABLE_STRESS_POSE_CALIBRATION',
      'ENABLE_COARSE_STRETCH_FIX',
      'ENABLE_CLOSED_CHARM_FIX',
      'SPLIT_UNBACKED_OSD_CHAINS',
      'FWD_DIR_HORIZONTAL_ONLY',
      'CONSISTENT_REST_NORMALS',
      'ENABLE_STRESS_DIR_M_SMOOTH',
      'ENABLE_DIR_M_MAG_CAP',
      'ENABLE_COARSE_PASS_C_NORMAL_PROJ',
      'ENABLE_ACTIVE_SET_CLEAR',
    ] as const;

    for (const key of numKeys) {
      if (key in body) {
        const val = parseFiniteNumber(body[key], Number(DEFAULT_CONFIG[key]));
        if (val === null) {
          res.status(400).json({ error: `Invalid numeric value for ${key}.` });
          return;
        }
        overrides[key] = val;
      }
    }
    for (const key of boolKeys) {
      if (key in body) {
        if (typeof body[key] !== 'boolean') {
          res.status(400).json({ error: `Invalid boolean value for ${key}.` });
          return;
        }
        overrides[key] = body[key];
      }
    }
    if ('ACTIVE_SET_TRIAL' in body) {
      const trial = body.ACTIVE_SET_TRIAL;
      if (trial !== 'C4b' && trial !== 'C4c' && trial !== 'C4d') {
        res.status(400).json({ error: 'Invalid value for ACTIVE_SET_TRIAL (expected C4b, C4c, or C4d).' });
        return;
      }
      overrides.ACTIVE_SET_TRIAL = trial;
    }
    res.json({ configHash: computeConfigHash(overrides) });
  });

  app.post('/api/native/convert', (_req, res) => {
    res.status(501).json({
      error: 'Windows-native NiflyDLL.dll / BodySlide ShapeData conversion is only runnable on Windows via Converter.py.',
    });
  });

  app.use((err: unknown, _req: express.Request, res: express.Response, next: express.NextFunction) => {
    if (err instanceof SyntaxError && 'body' in err) {
      res.status(400).json({ error: 'Malformed JSON request body.' });
      return;
    }
    if (isPlainObject(err) && err.type === 'entity.too.large') {
      res.status(413).json({ error: 'Request body exceeds 1 MB limit.' });
      return;
    }
    next(err);
  });

  const isProd = process.env.NODE_ENV === 'production';
  if (!isProd) {
    const vite = await createViteServer({
      server: { middlewareMode: true, hmr: false, ws: false },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.join(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('{*path}', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  const port = Number(process.env.PORT || 3000);
  app.listen(port, '0.0.0.0', () => {
    console.log(`DV Outfit Converter Workbench running on http://0.0.0.0:${port}`);
  });
}

startServer().catch((err) => {
  console.error(err);
  process.exit(1);
});
