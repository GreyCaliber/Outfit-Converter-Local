import React, { useEffect, useState } from 'react';

interface CeilingShape {
  key: string;
  label: string;
  mod: string;
  osp: string;
  per_pose: Array<{
    pose_key: string;
    base: string;
    t: number;
    label: string;
    body_poke: number;
    pen_confirmed: number;
    fold_tris: number;
    spike_verts: number;
    worst_edge_stretch: number;
    rem_below_margin: number;
  }>;
}

interface CloakTrial {
  id: string;
  label: string;
  flags: string;
  fullPlus28Buried: number | null;
  cfgPlus28Buried: number | null;
  largestPatch28: number | null;
  guardsConf: number | null;
  guardsPoke: number | null;
  guardsFold: number | null;
  guardsSpk: number | null;
  verdict: string;
  note: string;
}

interface P11Plan {
  currentTask: string;
  hypothesis: string;
  tasks: Array<{ id: string; status: string; title: string; scope: string }>;
  decisionMatrix: Array<{ evidence: string; action: string }>;
}

interface SolverV2Spec {
  file: string;
  plannedConfigFlag: string;
  maxActiveSliders: number;
  maxSliderDelta: number;
  tuckedRule: string;
  stageA1: string;
  stageA2: string;
}

interface ExperimentEntry {
  id?: string;
  task?: string;
  timestamp?: string;
  author?: string;
  change?: string;
  hypothesis?: string;
  verdict?: string;
  fp_before?: string;
  fp_after?: string;
  notes?: string;
  summary?: {
    experiment?: string;
    seconds?: number;
    engine?: string;
    better?: number;
    regressions?: number;
    conv_s?: number;
    score_s?: number;
    runtime_s?: number;
    fixable?: number;
    mesh_limited?: number;
    needs_geometry?: number;
    shapes?: Record<
      string,
      {
        selected?: string;
        reason?: string;
        strict_shadow_pass?: boolean;
        h9b_totals?: Record<string, number>;
        candidate_totals?: Record<string, number> | null;
      }
    >;
  };
}

export const CeilingAndToolsTab: React.FC<{ mode: 'ceiling' | 'tools' | 'experiments' }> = ({ mode }) => {
  const [ceilingData, setCeilingData] = useState<{
    counts?: Record<string, number>;
    shapes?: CeilingShape[];
    fingerprint?: { summary?: string };
  } | null>(null);
  const [ceilingLoading, setCeilingLoading] = useState(false);
  const [ceilingSearch, setCeilingSearch] = useState('');
  const [labelFilter, setLabelFilter] = useState<'all' | 'fixable' | 'mesh-limited' | 'needs-geometry'>('all');

  const [sliderInput, setSliderInput] = useState(
    'Breasts\nBreastsNewSH\nGiant belly (coldsteelj)\nSSBBW WGBelly\nNippleLength\nNipBGone\nBellyUnder_v2\nCustomRibbon',
  );
  const [sliderResults, setSliderResults] = useState<
    Array<{ name: string; ignored: boolean; upgradeable: boolean; action: string }>
  >([]);

  const [xmlInput, setXmlInput] = useState(
    `<SliderSets>\n  <SliderSet name="Sample Outfit (3BA)">\n    <DataFolder>SampleOutfit</DataFolder>\n    <SourceFile>SampleOutfit.nif</SourceFile>\n    <Shape target="3BA">CBBE</Shape>\n    <Shape target="Corset">CorsetMesh</Shape>\n    <Slider name="Breasts" invert="false"><Data name="CorsetBreasts" target="Corset">SampleOutfit.osd\\CorsetBreasts</Data></Slider>\n    <Slider name="NipBGone" invert="false"><Data name="3BANipBGone" target="3BA">SampleOutfit.osd\\3BANipBGone</Data></Slider>\n  </SliderSet>\n</SliderSets>`,
  );
  const [xmlParsed, setXmlParsed] = useState<Record<string, unknown> | null>(null);

  const [cfgOverrides, setCfgOverrides] = useState({
    ENABLE_COARSE_STRETCH_FIX: false,
    PENETRATION_MARGIN: 0.46,
    SINGLE_SLIDER_MARGIN: 0.06,
    STRETCH_LIMIT_RATIO: 1.8,
    KNOT_MAX_FORWARD: 4.0,
    NORMAL_ALIGNMENT_THRESHOLD: 0.25,
  });
  const [computedHash, setComputedHash] = useState<string>('');

  const [expData, setExpData] = useState<{
    experiments: ExperimentEntry[];
    ws4Trace: string;
    ablateLatest: string;
    cloakTrials?: CloakTrial[];
    p11Plan?: P11Plan;
    solverV2Spec?: SolverV2Spec;
    docs?: {
      handoffMd?: string;
      geminiBriefMd?: string;
      ws5HistoryMd?: string;
    };
  } | null>(null);
  const [expLoading, setExpLoading] = useState(false);
  const [expFilter, setExpFilter] = useState<'all' | 'WS5' | 'WS4' | 'WS3'>('all');
  const [docView, setDocView] = useState<'handoff' | 'gemini' | 'history' | 'trace'>('handoff');

  useEffect(() => {
    if (mode === 'ceiling') {
      setCeilingLoading(true);
      fetch('/api/bench/ceiling')
        .then((r) => r.json())
        .then((d) => {
          setCeilingData(d);
          setCeilingLoading(false);
        })
        .catch(() => setCeilingLoading(false));
    } else if (mode === 'experiments') {
      setExpLoading(true);
      fetch('/api/experiments')
        .then((r) => r.json())
        .then((d) => {
          setExpData(d);
          setExpLoading(false);
        })
        .catch(() => setExpLoading(false));
    }
  }, [mode]);

  const classifyNow = async () => {
    const res = await fetch('/api/tools/classify-sliders', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sliders: sliderInput }),
    });
    const d = await res.json();
    setSliderResults(d.results || []);
  };

  const inspectXmlNow = async () => {
    const res = await fetch('/api/tools/inspect-xml', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ xml: xmlInput }),
    });
    setXmlParsed(await res.json());
  };

  const computeHashNow = async () => {
    const res = await fetch('/api/tools/config-hash', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cfgOverrides),
    });
    const d = await res.json();
    setComputedHash(d.configHash || '');
  };

  if (mode === 'ceiling') {
    const q = ceilingSearch.trim().toLowerCase();
    const shapes = (ceilingData?.shapes || []).filter((s) => {
      if (labelFilter !== 'all' && s.label !== labelFilter) return false;
      if (q && !s.key.toLowerCase().includes(q) && !s.label.toLowerCase().includes(q)) return false;
      return true;
    });
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4">
          <div className="text-xs font-mono text-slate-300">
            {ceilingData?.fingerprint?.summary || 'Loading WS3 feasibility ceiling...'}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              placeholder="Filter shape key..."
              value={ceilingSearch}
              onChange={(e) => setCeilingSearch(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-3 py-1 text-xs text-slate-200 w-48"
            />
            <div className="flex gap-1.5">
              {(['all', 'fixable', 'mesh-limited', 'needs-geometry'] as const).map((f) => (
                <button
                  key={f}
                  onClick={() => setLabelFilter(f)}
                  className={`px-2.5 py-1 rounded text-xs whitespace-nowrap cursor-pointer ${
                    labelFilter === f
                      ? 'bg-sky-600 text-white'
                      : 'bg-slate-950 text-slate-300 border border-slate-800 hover:bg-slate-800'
                  }`}
                >
                  {f}
                  {f !== 'all' && ceilingData?.counts ? ` (${ceilingData.counts[f] ?? 0})` : ''}
                </button>
              ))}
            </div>
          </div>
        </div>

        {ceilingLoading ? (
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-6 text-xs text-slate-400">
            Loading WS3 feasibility ceiling data...
          </div>
        ) : shapes.length === 0 ? (
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-6 text-xs text-slate-400">
            No ceiling shapes match this filter.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 tabular-nums">
            {shapes.map((s) => (
              <div key={s.key} className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="text-xs font-mono text-slate-200 break-all">{s.key}</div>
                  <span
                    className={`shrink-0 text-xs font-mono font-medium ${
                      s.label === 'fixable'
                        ? 'text-emerald-400'
                        : s.label === 'mesh-limited'
                          ? 'text-amber-300'
                          : 'text-rose-400'
                    }`}
                  >
                    {s.label}
                  </span>
                </div>
                <div className="space-y-1">
                  {(s.per_pose || []).map((p) => (
                    <div
                      key={p.pose_key}
                      className="flex flex-wrap justify-between text-[11px] font-mono rounded bg-slate-950/60 px-2 py-1 text-slate-400"
                    >
                      <span className="text-slate-300">{p.pose_key}</span>
                      <span>
                        Spk={p.spike_verts} · wEdg={p.worst_edge_stretch.toFixed(1)} · Fld={p.fold_tris} · Poke={p.body_poke}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (mode === 'experiments') {
    const filteredExps = (expData?.experiments || []).filter((e) => {
      if (expFilter === 'all') return true;
      return String(e.task || '').toUpperCase().startsWith(expFilter);
    });

    const activeDocText =
      docView === 'handoff'
        ? expData?.docs?.handoffMd
        : docView === 'gemini'
          ? expData?.docs?.geminiBriefMd
          : docView === 'history'
            ? expData?.docs?.ws5HistoryMd
            : expData?.ws4Trace;

    return (
      <div className="space-y-6">
        {expLoading ? (
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-6 text-xs text-slate-400">
            Loading WS5 trials, experiment ledger, and agent documentation...
          </div>
        ) : (
          <>
            {expData?.cloakTrials && (
              <section className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
                <div className="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-100">
                      WS5 Native Cloak-main Matrix (P9a through P10d vs H9b)
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Imperial Light / Cloak-main on native body (`Bikini Rep-Imp Light(3BA).osp`, 28&deg; front raster &amp; 27 native guards). P10d closed the direction trial.
                    </p>
                  </div>
                  <code className="text-[11px] font-mono text-slate-400">
                    python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --probe-osp &quot;Bikini Rep-Imp Light&quot; --probe-shape &quot;Cloak-main&quot;
                  </code>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs tabular-nums">
                    <thead className="bg-slate-950/80 text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="py-2.5 px-4">Trial</th>
                        <th className="py-2.5 px-2 text-right">Full+28&deg; (u&sup2;)</th>
                        <th className="py-2.5 px-2 text-right">Cfg+28&deg; (u&sup2;)</th>
                        <th className="py-2.5 px-2 text-right">27g Conf</th>
                        <th className="py-2.5 px-2 text-right">27g Poke</th>
                        <th className="py-2.5 px-2 text-right">27g Fold</th>
                        <th className="py-2.5 px-2 text-right">27g Spk</th>
                        <th className="py-2.5 px-3">Verdict</th>
                        <th className="py-2.5 px-4">Key Findings</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {expData.cloakTrials.map((t) => (
                        <tr key={t.id} className="hover:bg-slate-800/30 align-top">
                          <td className="py-2.5 px-4 font-mono font-semibold text-sky-300 whitespace-nowrap">
                            <div>{t.label}</div>
                            <div className="text-[11px] font-normal text-slate-500 max-w-[220px] truncate" title={t.flags}>
                              {t.flags}
                            </div>
                          </td>
                          <td className="py-2.5 px-2 text-right font-mono text-slate-200">
                            {t.fullPlus28Buried !== null ? t.fullPlus28Buried.toFixed(2) : '-'}
                          </td>
                          <td className="py-2.5 px-2 text-right font-mono text-slate-300">
                            {t.cfgPlus28Buried !== null ? t.cfgPlus28Buried.toFixed(2) : '-'}
                          </td>
                          <td className="py-2.5 px-2 text-right font-mono text-slate-300">{t.guardsConf ?? '-'}</td>
                          <td className="py-2.5 px-2 text-right font-mono text-slate-300">{t.guardsPoke ?? '-'}</td>
                          <td className="py-2.5 px-2 text-right font-mono text-slate-300">{t.guardsFold ?? '-'}</td>
                          <td className="py-2.5 px-2 text-right font-mono text-slate-300">{t.guardsSpk ?? '-'}</td>
                          <td className={`py-2.5 px-3 font-mono whitespace-nowrap ${t.id === 'H9b' ? 'text-emerald-400' : 'text-amber-300'}`}>
                            {t.verdict}
                          </td>
                          <td className="py-2.5 px-4 text-slate-400 max-w-md leading-relaxed">{t.note}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}

            {expData?.p11Plan && (
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                <section className="lg:col-span-2 rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-100">
                      Next Investigation: P11a–P11c (Early-Stage Morph Attribution)
                    </h3>
                    <p className="text-xs text-slate-400 mt-0.5">{expData.p11Plan.hypothesis}</p>
                  </div>
                  <div className="space-y-2.5">
                    {expData.p11Plan.tasks.map((task) => (
                      <div key={task.id} className="rounded border border-slate-800 bg-slate-950/60 p-3 text-xs space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-sky-300">
                            {task.id} · {task.title}
                          </span>
                          <span className={`font-mono ${task.id === 'P11a' ? 'text-emerald-400' : 'text-slate-400'}`}>
                            {task.status}
                          </span>
                        </div>
                        <p className="text-slate-300 leading-relaxed">{task.scope}</p>
                      </div>
                    ))}
                  </div>
                </section>

                <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-slate-100">P11c Attribution Matrix &amp; SolverV2</h3>
                  <div className="space-y-2">
                    {expData.p11Plan.decisionMatrix.map((row, idx) => (
                      <div key={idx} className="rounded border border-slate-800 bg-slate-950/60 p-2.5 text-xs space-y-1">
                        <div className="font-medium text-amber-300">{row.evidence}</div>
                        <div className="text-slate-400">{row.action}</div>
                      </div>
                    ))}
                  </div>
                  {expData.solverV2Spec && (
                    <div className="rounded border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1">
                      <div className="font-mono font-semibold text-slate-200">
                        {expData.solverV2Spec.file} ({expData.solverV2Spec.plannedConfigFlag})
                      </div>
                      <div className="font-mono text-[11px] text-slate-400 tabular-nums">
                        MAX_ACTIVE_SLIDERS={expData.solverV2Spec.maxActiveSliders} · MAX_SLIDER_DELTA={expData.solverV2Spec.maxSliderDelta}u · {expData.solverV2Spec.tuckedRule}
                      </div>
                      <div className="text-slate-400 leading-relaxed">{expData.solverV2Spec.stageA1}</div>
                    </div>
                  )}
                </section>
              </div>
            )}

            <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-100">
                  Experiment Ledger (experiments.jsonl — {filteredExps.length} shown)
                </h3>
                <div className="flex gap-1.5">
                  {(['all', 'WS5', 'WS4', 'WS3'] as const).map((f) => (
                    <button
                      key={f}
                      onClick={() => setExpFilter(f)}
                      className={`px-2.5 py-1 rounded text-xs cursor-pointer ${
                        expFilter === f
                          ? 'bg-sky-600 text-white'
                          : 'bg-slate-950 text-slate-300 border border-slate-800 hover:bg-slate-800'
                      }`}
                    >
                      {f}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-2 max-h-96 overflow-y-auto pr-1 tabular-nums">
                {filteredExps.map((e, i) => {
                  const shapeEntry = e.summary?.shapes ? Object.entries(e.summary.shapes)[0] : null;
                  const h9b = shapeEntry?.[1]?.h9b_totals;
                  const cand = shapeEntry?.[1]?.candidate_totals;
                  return (
                    <div key={e.id || i} className="rounded border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1.5">
                      <div className="flex flex-wrap justify-between gap-2">
                        <span className="font-mono text-sky-300">
                          {e.task || 'Run'} · {e.id || ''}
                        </span>
                        <span className="font-mono text-slate-400">{e.timestamp || ''}</span>
                      </div>
                      <div className="text-slate-200">{e.hypothesis || ''}</div>
                      <div className="font-mono text-[11px] text-slate-400 flex flex-wrap gap-x-3 gap-y-0.5">
                        <span>verdict={e.verdict || ''}</span>
                        <span>fp={e.fp_before || ''}&rarr;{e.fp_after || ''}</span>
                        {e.summary?.seconds !== undefined && <span>{e.summary.seconds}s</span>}
                        {e.summary?.regressions !== undefined && <span>Reg={e.summary.regressions}</span>}
                        {shapeEntry?.[1]?.reason && <span>reason={shapeEntry[1].reason}</span>}
                      </div>
                      {h9b && cand && (
                        <div className="font-mono text-[11px] text-slate-300 bg-slate-900/70 rounded px-2.5 py-1.5">
                          {shapeEntry[0]}: Conf {h9b.pen_confirmed}&rarr;{cand.pen_confirmed} · Poke {h9b.body_poke}&rarr;{cand.body_poke} · Fold {h9b.fold_tris}&rarr;{cand.fold_tris} · Spk {h9b.spike_verts}&rarr;{cand.spike_verts} · MaxD {h9b.pen_max.toFixed(2)}&rarr;{cand.pen_max.toFixed(2)}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-100">
                  Agent Documentation &amp; Trace Viewer
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      ['handoff', 'AGENT_HANDOFF.md'],
                      ['gemini', 'GEMINI_WS5.md'],
                      ['history', 'WS5_EXPERIMENT_HISTORY.md'],
                      ['trace', 'ws4_trace_latest.txt'],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      onClick={() => setDocView(id)}
                      className={`px-2.5 py-1 rounded text-xs font-mono cursor-pointer ${
                        docView === id
                          ? 'bg-sky-600 text-white'
                          : 'bg-slate-950 text-slate-300 border border-slate-800 hover:bg-slate-800'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
              <pre className="rounded bg-slate-950 border border-slate-800 p-3 text-[11px] text-slate-300 overflow-x-auto max-h-96 whitespace-pre-wrap leading-relaxed">
                {activeDocText || 'Document not available.'}
              </pre>
            </section>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">Config.py Slider Keyword Classifier</h3>
            <button
              onClick={classifyNow}
              className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-1 text-xs font-medium text-white cursor-pointer"
            >
              Classify Sliders
            </button>
          </div>
          <textarea
            value={sliderInput}
            onChange={(e) => setSliderInput(e.target.value)}
            rows={7}
            className="w-full rounded border border-slate-700 bg-slate-950 p-2.5 text-xs font-mono text-slate-200"
          />
          {sliderResults.length > 0 && (
            <div className="space-y-1 max-h-56 overflow-y-auto">
              {sliderResults.map((r) => (
                <div
                  key={r.name}
                  className="flex items-center justify-between rounded bg-slate-950/70 border border-slate-800 px-2.5 py-1.5 text-xs font-mono"
                >
                  <span className="text-slate-200">{r.name}</span>
                  <span
                    className={
                      r.action === 'ignore'
                        ? 'text-rose-400'
                        : r.action === 'upgrade_existing'
                          ? 'text-emerald-400'
                          : 'text-slate-400'
                    }
                  >
                    {r.action}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">BodySlide .OSP / Preset XML Inspector</h3>
            <button
              onClick={inspectXmlNow}
              className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-1 text-xs font-medium text-white cursor-pointer"
            >
              Parse XML
            </button>
          </div>
          <textarea
            value={xmlInput}
            onChange={(e) => setXmlInput(e.target.value)}
            rows={7}
            className="w-full rounded border border-slate-700 bg-slate-950 p-2.5 text-xs font-mono text-slate-200"
          />
          {xmlParsed && (
            <pre className="rounded bg-slate-950 border border-slate-800 p-2.5 text-[11px] text-slate-300 overflow-auto max-h-56">
              {JSON.stringify(xmlParsed, null, 2)}
            </pre>
          )}
        </section>
      </div>

      <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Config.py Geometry Tolerance &amp; Hash Calculator</h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Computes the deterministic 12-char `config_hash` used in bench fingerprints (`Report.build_fingerprint`).
            </p>
          </div>
          <button
            onClick={computeHashNow}
            className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-medium text-white cursor-pointer"
          >
            Compute Config Hash
          </button>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs tabular-nums">
          <label className="flex items-center gap-2 text-slate-300 col-span-2 sm:col-span-1 pt-4">
            <input
              type="checkbox"
              checked={cfgOverrides.ENABLE_COARSE_STRETCH_FIX}
              onChange={(e) => setCfgOverrides((p) => ({ ...p, ENABLE_COARSE_STRETCH_FIX: e.target.checked }))}
              className="rounded border-slate-700 bg-slate-950"
            />
            Coarse Stretch Fix
          </label>
          {(
            [
              ['PENETRATION_MARGIN', 'Penetration Margin'],
              ['SINGLE_SLIDER_MARGIN', 'Single-Slider Margin'],
              ['STRETCH_LIMIT_RATIO', 'Stretch Limit Ratio'],
              ['KNOT_MAX_FORWARD', 'Knot Max Forward'],
              ['NORMAL_ALIGNMENT_THRESHOLD', 'Normal Align Threshold'],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="space-y-1">
              <span className="block text-[11px] text-slate-400">{label}</span>
              <input
                type="number"
                step="0.01"
                value={cfgOverrides[key]}
                onChange={(e) => setCfgOverrides((p) => ({ ...p, [key]: Number(e.target.value) }))}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-200"
              />
            </label>
          ))}
        </div>
        {computedHash && (
          <div className="rounded border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs font-mono text-sky-300">
            config_hash = {computedHash}
          </div>
        )}
      </section>
    </div>
  );
};
