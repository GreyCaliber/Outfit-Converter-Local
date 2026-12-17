import express from 'express';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer as createViteServer } from 'vite';
import {
  APPLIED_SPIKE_FIXES,
  CHECKPOINT_INFO,
  DEFAULT_CONFIG,
  NATIVE_GUARDS_SUMMARY,
  PRESET_TIERS,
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

function readJsonSafe<T>(relPath: string, baseDir = BENCH_DIR): T | null {
  const full = path.join(baseDir, relPath);
  if (!fs.existsSync(full)) return null;
  try {
    return JSON.parse(fs.readFileSync(full, 'utf-8')) as T;
  } catch {
    return null;
  }
}

function readTextSafe(relPath: string, baseDir = BENCH_DIR): string {
  const full = path.join(baseDir, relPath);
  if (!fs.existsSync(full)) return '';
  try {
    return fs.readFileSync(full, 'utf-8');
  } catch {
    return '';
  }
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

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '10mb' }));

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
    const runId = String(req.query.run || 'fast');
    const fileMap: Record<string, string> = {
      fast: 'baselines/fast.json',
      fast_v12_legacy: 'baselines/fast_v12_legacy.json',
    };
    const data = readJsonSafe<BenchRunData>(fileMap[runId] || 'baselines/fast.json');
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
    const { runA = 'fast_v12_legacy', runB = 'fast', customRunB } = req.body || {};
    const fileMap: Record<string, string> = {
      fast: 'baselines/fast.json',
      fast_v12_legacy: 'baselines/fast_v12_legacy.json',
    };
    const dataA = readJsonSafe<BenchRunData>(fileMap[runA] || 'baselines/fast_v12_legacy.json');
    const dataB = customRunB || readJsonSafe<BenchRunData>(fileMap[runB] || 'baselines/fast.json');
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
    const {
      pen_confirmed = 0,
      pen_tris = 0,
      body_poke = 0,
      pen_max = 0,
      n_contact = 100,
      spike_verts = 0,
      fold_tris = 0,
      tris_count = 500,
      worst_edge_stretch = 1.0,
      stretch_edges = 0,
      crush = 0,
      smear = 0,
    } = req.body || {};

    const clip_judge = judgeClipLabel({
      pen_confirmed: Number(pen_confirmed),
      pen_tris: Number(pen_tris),
      body_poke: Number(body_poke),
      pen_max: Number(pen_max),
      n_contact: Number(n_contact),
    });
    const distort_judge = judgeDistortLabel({
      spike_verts: Number(spike_verts),
      fold_tris: Number(fold_tris),
      tris_count: Number(tris_count),
      worst_edge_stretch: Number(worst_edge_stretch),
      stretch_edges: Number(stretch_edges),
      crush: Number(crush),
      smear: Number(smear),
    });

    res.json({ clip_judge, distort_judge });
  });

  app.get('/api/experiments', (_req, res) => {
    const trace = readTextSafe('ws4_trace_latest.txt');
    const ablate = readTextSafe('ablate_latest.txt');
    const handoffMd = readTextSafe('AGENT_HANDOFF.md', __dirname);
    const geminiBriefMd = readTextSafe('docs/GEMINI_WS5.md', __dirname);
    const ws5HistoryMd = readTextSafe('docs/WS5_EXPERIMENT_HISTORY.md', __dirname);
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
    const { task, hypothesis, verdict = 'investigate', notes = '' } = req.body || {};
    if (!task || !hypothesis) {
      res.status(400).json({ error: 'task and hypothesis are required' });
      return;
    }
    const entry = {
      timestamp: new Date().toISOString(),
      id: `web_${Date.now()}`,
      author: 'workbench',
      task: String(task),
      change: 'MorphEngine.py / Converter.py',
      hypothesis: String(hypothesis),
      verdict: String(verdict),
      notes: String(notes),
      summary: {},
    };
    inMemoryExperiments.push(entry);
    res.status(201).json(entry);
  });

  app.post('/api/tools/classify-sliders', (req, res) => {
    const { sliders } = req.body || {};
    const list: string[] = Array.isArray(sliders)
      ? sliders.map(String)
      : String(sliders || '')
          .split(/[\r\n,]+/)
          .map((s) => s.trim())
          .filter(Boolean);
    res.json({ results: list.map((name) => classifySlider(name)) });
  });

  app.post('/api/tools/inspect-xml', (req, res) => {
    const { xml } = req.body || {};
    if (!xml || typeof xml !== 'string') {
      res.status(400).json({ error: 'xml string is required' });
      return;
    }
    res.json(inspectBodySlideXml(xml));
  });

  app.post('/api/tools/config-hash', (req, res) => {
    const overrides = req.body || {};
    res.json({ configHash: computeConfigHash(overrides) });
  });

  app.post('/api/native/convert', (_req, res) => {
    res.status(501).json({
      error: 'Windows-native NiflyDLL.dll / BodySlide ShapeData conversion is only runnable on Windows via Converter.py.',
    });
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
