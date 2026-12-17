import React, { useEffect, useState } from 'react';

interface ShapeRow {
  key: string;
  label: string;
  pose_key?: string;
  pen_confirmed?: number;
  conf_pct?: number;
  body_poke?: number;
  pen_max?: number;
  spike_verts?: number;
  fold_tris?: number;
  crush?: number;
  smear_pct?: number;
  worst_edge_stretch?: number;
  clusters?: Array<{ label?: string; size?: number; max_depth?: number }>;
  per_pose?: Array<{
    pose_key: string;
    pen_confirmed?: number;
    body_poke?: number;
    pen_max?: number;
    spike_verts?: number;
    fold_tris?: number;
    crush?: number;
    worst_edge_stretch?: number;
  }>;
}

interface CompareResult {
  counts: {
    grouped: number;
    better: number;
    same: number;
    drift: number;
    mixed: number;
    worse: number;
    missing: number;
    newShapes: number;
    regressions: number;
  };
  totals: {
    conf_a: number;
    conf_b: number;
    spikes_a: number;
    spikes_b: number;
    poke_a: number;
    poke_b: number;
    fold_a?: number;
    fold_b?: number;
    crush_a: number;
    crush_b: number;
    median_conf_delta?: number;
  };
  rows: Array<{
    key: string;
    label: string;
    status: string;
    regressions: number;
    poseCount: number;
    worstPose?: {
      pose_key: string;
      ca: number;
      cb: number;
      da: number;
      db: number;
      sa: number;
      sb: number;
      cra: number;
      crb: number;
      pka?: number;
      pkb?: number;
      fla?: number;
      flb?: number;
    };
  }>;
}

interface VisualLabelItem {
  sliderset: string;
  shape: string;
  clip_label: string;
  distort_label: string;
  preset?: string;
  preset_xml?: string;
}

export const BenchmarksTab: React.FC = () => {
  const [runId, setRunId] = useState<'fast' | 'fast_v12_legacy'>('fast');
  const [shapes, setShapes] = useState<ShapeRow[]>([]);
  const [fingerprint, setFingerprint] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [onlySpiky, setOnlySpiky] = useState(false);
  const [selected, setSelected] = useState<ShapeRow | null>(null);
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [showCompare, setShowCompare] = useState(false);
  const [compareFilter, setCompareFilter] = useState<'all' | 'changed' | 'regressions'>('changed');

  const [visualLabels, setVisualLabels] = useState<VisualLabelItem[]>([]);
  const [visualExtra, setVisualExtra] = useState<VisualLabelItem[]>([]);
  const [judgeInput, setJudgeInput] = useState({
    pen_confirmed: 12,
    pen_tris: 24,
    body_poke: 18,
    pen_max: 0.42,
    n_contact: 240,
    spike_verts: 0,
    fold_tris: 8,
    tris_count: 600,
    worst_edge_stretch: 3.4,
    stretch_edges: 0,
    crush: 4,
    smear: 15,
  });
  const [judgeResult, setJudgeResult] = useState<{ clip_judge: string; distort_judge: string } | null>(null);

  useEffect(() => {
    setLoading(true);
    fetch(`/api/bench/runs?run=${runId}`)
      .then((r) => r.json())
      .then((d) => {
        setShapes(d.shapes || []);
        setFingerprint(d.fingerprint?.summary || '');
        if (d.shapes?.length) setSelected(d.shapes[0]);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, [runId]);

  useEffect(() => {
    fetch('/api/bench/visual-labels')
      .then((r) => r.json())
      .then((d) => {
        setVisualLabels(d.labels?.items || []);
        setVisualExtra(d.extra?.items || []);
      })
      .catch(() => {});
  }, []);

  const runCompare = async () => {
    const res = await fetch('/api/bench/compare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ runA: 'fast_v12_legacy', runB: 'fast' }),
    });
    const d = await res.json();
    setCompare(d);
    setShowCompare(true);
  };

  const evaluateJudge = async () => {
    const res = await fetch('/api/bench/judge-eval', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(judgeInput),
    });
    setJudgeResult(await res.json());
  };

  const filtered = shapes.filter((s) => {
    if (onlySpiky && (s.spike_verts || 0) === 0 && (s.worst_edge_stretch || 0) < 8) return false;
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return s.label.toLowerCase().includes(q) || s.key.toLowerCase().includes(q);
  });

  const compareRows = (compare?.rows || []).filter((r) => {
    if (compareFilter === 'regressions') return r.regressions > 0 || r.status === 'WORSE' || r.status === 'MIXED' || r.status === 'MISSING';
    if (compareFilter === 'changed') return r.status !== 'SAME';
    return true;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={runId}
            onChange={(e) => setRunId(e.target.value as 'fast' | 'fast_v12_legacy')}
            className="rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200"
          >
            <option value="fast">baselines/fast.json (Accepted)</option>
            <option value="fast_v12_legacy">baselines/fast_v12_legacy.json (Legacy Comparator)</option>
          </select>
          <input
            type="text"
            placeholder="Filter shape or sliderset..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 w-56"
          />
          <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={onlySpiky}
              onChange={(e) => setOnlySpiky(e.target.checked)}
              className="rounded border-slate-700 bg-slate-950"
            />
            Spiky / stretch &ge; 8x only
          </label>
        </div>
        <button
          onClick={runCompare}
          className="rounded bg-sky-600 hover:bg-sky-500 px-3.5 py-1.5 text-xs font-medium text-white whitespace-nowrap cursor-pointer"
        >
          Run Compare v2 (v1.2 Legacy vs Fast)
        </button>
      </div>

      {fingerprint && (
        <div className="font-mono text-xs text-slate-400 px-1">{fingerprint}</div>
      )}

      {showCompare && compare && (
        <div className="rounded-lg border border-sky-900/60 bg-slate-900/80 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-sky-300">Compare v2 Gate Summary</h3>
            <div className="flex items-center gap-2">
              {(['changed', 'regressions', 'all'] as const).map((f) => (
                <button
                  key={f}
                  onClick={() => setCompareFilter(f)}
                  className={`px-2.5 py-1 rounded text-xs cursor-pointer ${
                    compareFilter === f ? 'bg-sky-600 text-white' : 'bg-slate-950 text-slate-300 border border-slate-800'
                  }`}
                >
                  {f}
                </button>
              ))}
              <button
                onClick={() => setShowCompare(false)}
                className="text-xs text-slate-400 hover:text-slate-200 ml-2 cursor-pointer"
              >
                Close
              </button>
            </div>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs font-mono text-slate-300 tabular-nums">
            <span>Grouped: {compare.counts.grouped}</span>
            <span className="text-emerald-400">Better: {compare.counts.better}</span>
            <span>Same: {compare.counts.same}</span>
            <span>Drift: {compare.counts.drift}</span>
            <span className="text-amber-300">Mixed: {compare.counts.mixed}</span>
            <span className="text-rose-400">Worse: {compare.counts.worse}</span>
            <span>Regressions: {compare.counts.regressions}</span>
          </div>
          <div className="text-xs font-mono text-slate-400 tabular-nums">
            Totals: Conf {compare.totals.conf_a}&rarr;{compare.totals.conf_b} · Poke {compare.totals.poke_a}&rarr;{compare.totals.poke_b} · Spikes {compare.totals.spikes_a}&rarr;{compare.totals.spikes_b} · Fold {compare.totals.fold_a ?? 0}&rarr;{compare.totals.fold_b ?? 0} · Crush {compare.totals.crush_a}&rarr;{compare.totals.crush_b} · Median Conf &Delta;: {(compare.totals.median_conf_delta ?? 0) >= 0 ? '+' : ''}{compare.totals.median_conf_delta ?? 0}
          </div>

          <div className="overflow-x-auto max-h-60 border border-slate-800 rounded">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="bg-slate-950 text-slate-400 border-b border-slate-800 sticky top-0">
                <tr>
                  <th className="py-2 px-3">Shape</th>
                  <th className="py-2 px-2">Status</th>
                  <th className="py-2 px-2">Worst Pose</th>
                  <th className="py-2 px-2 text-right">Conf</th>
                  <th className="py-2 px-2 text-right">Poke</th>
                  <th className="py-2 px-2 text-right">Spk</th>
                  <th className="py-2 px-3 text-right">MaxD</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {compareRows.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-3 px-3 text-slate-400 text-center">
                      No gated changes match this filter (baselines are identical on this comparator).
                    </td>
                  </tr>
                ) : (
                  compareRows.map((r) => (
                    <tr key={r.key} className="hover:bg-slate-800/40">
                      <td className="py-1.5 px-3 font-mono text-slate-200 max-w-xs truncate">{r.label}</td>
                      <td className="py-1.5 px-2 font-mono">{r.status}</td>
                      <td className="py-1.5 px-2 font-mono text-slate-400">{r.worstPose?.pose_key || '-'}</td>
                      <td className="py-1.5 px-2 text-right font-mono">{r.worstPose ? `${r.worstPose.ca}->${r.worstPose.cb}` : '-'}</td>
                      <td className="py-1.5 px-2 text-right font-mono">{r.worstPose ? `${r.worstPose.pka ?? 0}->${r.worstPose.pkb ?? 0}` : '-'}</td>
                      <td className="py-1.5 px-2 text-right font-mono">{r.worstPose ? `${r.worstPose.sa}->${r.worstPose.sb}` : '-'}</td>
                      <td className="py-1.5 px-3 text-right font-mono">{r.worstPose ? `${r.worstPose.da.toFixed(2)}->${r.worstPose.db.toFixed(2)}` : '-'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="xl:col-span-2 rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
          <div className="overflow-x-auto max-h-[540px]">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="sticky top-0 bg-slate-950 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2.5 px-3">Outfit / Shape [Worst Pose]</th>
                  <th className="py-2.5 px-2 text-right">Conf</th>
                  <th className="py-2.5 px-2 text-right">Poke</th>
                  <th className="py-2.5 px-2 text-right">MaxD</th>
                  <th className="py-2.5 px-2 text-right">Spk</th>
                  <th className="py-2.5 px-2 text-right">Fld</th>
                  <th className="py-2.5 px-2 text-right">Crsh</th>
                  <th className="py-2.5 px-3 text-right">wEdge</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {loading ? (
                  <tr>
                    <td colSpan={8} className="py-6 px-4 text-center text-slate-400">
                      Loading benchmark shapes...
                    </td>
                  </tr>
                ) : filtered.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="py-6 px-4 text-center text-slate-400">
                      No shapes match your filter.
                    </td>
                  </tr>
                ) : (
                  filtered.map((row) => {
                    const isSel = selected?.key === row.key;
                    return (
                      <tr
                        key={row.key}
                        onClick={() => setSelected(row)}
                        className={`cursor-pointer hover:bg-slate-800/50 ${isSel ? 'bg-slate-800/80' : ''}`}
                      >
                        <td className="py-2 px-3 font-mono text-slate-200 max-w-xs truncate" title={row.label}>
                          {row.label}
                        </td>
                        <td className="py-2 px-2 text-right font-mono text-slate-300">{row.pen_confirmed ?? 0}</td>
                        <td className="py-2 px-2 text-right font-mono text-slate-300">{row.body_poke ?? 0}</td>
                        <td className="py-2 px-2 text-right font-mono text-amber-300">
                          {(row.pen_max ?? 0).toFixed(2)}
                        </td>
                        <td
                          className={`py-2 px-2 text-right font-mono ${
                            (row.spike_verts ?? 0) > 0 ? 'text-rose-400 font-semibold' : 'text-slate-400'
                          }`}
                        >
                          {row.spike_verts ?? 0}
                        </td>
                        <td className="py-2 px-2 text-right font-mono text-slate-300">{row.fold_tris ?? 0}</td>
                        <td className="py-2 px-2 text-right font-mono text-slate-300">{row.crush ?? 0}</td>
                        <td
                          className={`py-2 px-3 text-right font-mono ${
                            (row.worst_edge_stretch ?? 0) >= 8 ? 'text-rose-300' : 'text-slate-400'
                          }`}
                        >
                          {(row.worst_edge_stretch ?? 0).toFixed(1)}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-4">
          {selected ? (
            <>
              <div>
                <div className="text-xs text-slate-400">Selected Shape</div>
                <div className="mt-1 text-sm font-semibold text-slate-100 break-words">{selected.label}</div>
                <div className="mt-0.5 text-[11px] font-mono text-slate-400 break-all">{selected.key}</div>
              </div>

              <div>
                <div className="text-xs font-semibold text-slate-300 mb-2">
                  Per-Pose Scorecard ({selected.per_pose?.length || 0})
                </div>
                <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1 tabular-nums">
                  {(selected.per_pose || []).map((p) => (
                    <div
                      key={p.pose_key}
                      className="rounded border border-slate-800 bg-slate-950/60 px-2.5 py-2 text-xs font-mono"
                    >
                      <div className="flex justify-between text-slate-200">
                        <span>{p.pose_key}</span>
                        <span className={(p.spike_verts || 0) > 0 ? 'text-rose-400' : 'text-slate-400'}>
                          Spk={p.spike_verts ?? 0}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5">
                        Conf={p.pen_confirmed ?? 0} · Poke={p.body_poke ?? 0} · Fld={p.fold_tris ?? 0} · MaxD={(p.pen_max ?? 0).toFixed(2)} · wEdg={(p.worst_edge_stretch ?? 0).toFixed(1)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div className="text-xs font-semibold text-slate-300 mb-2">
                  Spatial Finding Clusters ({selected.clusters?.length || 0})
                </div>
                <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1 tabular-nums">
                  {(selected.clusters || []).length === 0 ? (
                    <div className="text-xs text-slate-500">No spatial clusters logged for this shape.</div>
                  ) : (
                    (selected.clusters || []).map((c, idx) => (
                      <div key={idx} className="rounded border border-slate-800 bg-slate-950/60 px-2.5 py-1.5 text-xs font-mono">
                        <span className="text-amber-300">{c.label}</span>
                        <span className="text-slate-400">
                          {' '}
                          · {c.size}v @ {(c.max_depth ?? 0).toFixed(2)}u
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-400">Select a shape row to inspect per-pose metrics.</div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Human Visual Labels ({visualLabels.length} primary / {visualExtra.length} extra)
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                WS1 calibration reference (`ClipAgree: 11/18 | DistortAgree: 11/18` against Judge 1.4).
              </p>
            </div>
          </div>
          <div className="overflow-x-auto max-h-64 border border-slate-800 rounded">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950 text-slate-400 border-b border-slate-800 sticky top-0">
                <tr>
                  <th className="py-2 px-3">Shape</th>
                  <th className="py-2 px-2">Preset</th>
                  <th className="py-2 px-2">Clip</th>
                  <th className="py-2 px-3">Distort</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {visualLabels.map((item, idx) => (
                  <tr key={idx} className="hover:bg-slate-800/40">
                    <td className="py-1.5 px-3 font-mono text-slate-200 max-w-[200px] truncate" title={`${item.sliderset} / ${item.shape}`}>
                      {item.shape}
                    </td>
                    <td className="py-1.5 px-2 font-mono text-slate-400">
                      {item.preset || 'WinterOnBustier'}
                    </td>
                    <td className={`py-1.5 px-2 font-mono ${item.clip_label === 'clean' ? 'text-emerald-400' : item.clip_label === 'minor' ? 'text-amber-300' : 'text-rose-400'}`}>
                      {item.clip_label}
                    </td>
                    <td className={`py-1.5 px-3 font-mono ${item.distort_label === 'clean' ? 'text-emerald-400' : item.distort_label === 'minor' ? 'text-amber-300' : 'text-rose-400'}`}>
                      {item.distort_label}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">Judge 1.4 Label Evaluator</h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Interactive `judgeClipLabel` &amp; `judgeDistortLabel` threshold check (`Metrics.py` v1.4).
              </p>
            </div>
            <button
              onClick={evaluateJudge}
              className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-medium text-white cursor-pointer"
            >
              Evaluate
            </button>
          </div>
          <div className="grid grid-cols-3 sm:grid-cols-4 gap-2 text-xs tabular-nums">
            {(
              [
                ['pen_confirmed', 'Conf'],
                ['pen_tris', 'PenTris'],
                ['body_poke', 'Poke'],
                ['pen_max', 'MaxD'],
                ['n_contact', 'nContact'],
                ['spike_verts', 'Spikes'],
                ['fold_tris', 'Folds'],
                ['tris_count', 'Tris'],
                ['worst_edge_stretch', 'wEdge'],
                ['stretch_edges', 'StrEdges'],
                ['crush', 'Crush'],
                ['smear', 'Smear'],
              ] as const
            ).map(([k, label]) => (
              <label key={k} className="space-y-1">
                <span className="block text-[11px] text-slate-400">{label}</span>
                <input
                  type="number"
                  step="any"
                  value={judgeInput[k]}
                  onChange={(e) => setJudgeInput((prev) => ({ ...prev, [k]: Number(e.target.value) }))}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-200"
                />
              </label>
            ))}
          </div>
          {judgeResult && (
            <div className="rounded border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs font-mono flex flex-wrap gap-4">
              <span>
                Clip Judge:{' '}
                <strong className={judgeResult.clip_judge === 'clean' ? 'text-emerald-400' : judgeResult.clip_judge === 'minor' ? 'text-amber-300' : 'text-rose-400'}>
                  {judgeResult.clip_judge}
                </strong>
              </span>
              <span>
                Distort Judge:{' '}
                <strong className={judgeResult.distort_judge === 'clean' ? 'text-emerald-400' : judgeResult.distort_judge === 'minor' ? 'text-amber-300' : 'text-rose-400'}>
                  {judgeResult.distort_judge}
                </strong>
              </span>
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
