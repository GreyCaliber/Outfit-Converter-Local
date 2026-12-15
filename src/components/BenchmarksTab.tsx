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
    crush_a: number;
    crush_b: number;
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
    };
  }>;
}

export const BenchmarksTab: React.FC = () => {
  const [runId, setRunId] = useState<'fast' | 'fast_v12_legacy'>('fast');
  const [shapes, setShapes] = useState<ShapeRow[]>([]);
  const [fingerprint, setFingerprint] = useState<string>('');
  const [search, setSearch] = useState('');
  const [onlySpiky, setOnlySpiky] = useState(false);
  const [selected, setSelected] = useState<ShapeRow | null>(null);
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [showCompare, setShowCompare] = useState(false);

  useEffect(() => {
    fetch(`/api/bench/runs?run=${runId}`)
      .then((r) => r.json())
      .then((d) => {
        setShapes(d.shapes || []);
        setFingerprint(d.fingerprint?.summary || '');
        if (d.shapes?.length) setSelected(d.shapes[0]);
      })
      .catch(() => {});
  }, [runId]);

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

  const filtered = shapes.filter((s) => {
    if (onlySpiky && (s.spike_verts || 0) === 0 && (s.worst_edge_stretch || 0) < 8) return false;
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return s.label.toLowerCase().includes(q) || s.key.toLowerCase().includes(q);
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={runId}
            onChange={(e) => setRunId(e.target.value as 'fast' | 'fast_v12_legacy')}
            className="rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200"
          >
            <option value="fast">baselines/fast.json (Accepted)</option>
            <option value="fast_v12_legacy">baselines/fast_v12_legacy.json</option>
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
            Spiky / high stretch only
          </label>
        </div>
        <button
          onClick={runCompare}
          className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-medium text-white cursor-pointer"
        >
          Run Compare v2 (v1.2 Legacy vs Fast)
        </button>
      </div>

      {fingerprint && (
        <div className="font-mono text-xs text-slate-400 px-1">{fingerprint}</div>
      )}

      {showCompare && compare && (
        <div className="rounded-lg border border-sky-900/60 bg-slate-900/80 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-sky-300">Compare v2 Gate Summary</h3>
            <button
              onClick={() => setShowCompare(false)}
              className="text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
            >
              Close
            </button>
          </div>
          <div className="flex flex-wrap gap-3 text-xs font-mono text-slate-300">
            <span>Grouped: {compare.counts.grouped}</span>
            <span className="text-emerald-400">Better: {compare.counts.better}</span>
            <span>Same: {compare.counts.same}</span>
            <span className="text-amber-300">Mixed: {compare.counts.mixed}</span>
            <span className="text-rose-400">Worse: {compare.counts.worse}</span>
            <span>Regressions: {compare.counts.regressions}</span>
            <span>
              Totals: Conf {compare.totals.conf_a}→{compare.totals.conf_b} | Spikes {compare.totals.spikes_a}→
              {compare.totals.spikes_b}
            </span>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="xl:col-span-2 rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
          <div className="overflow-x-auto max-h-[540px]">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-slate-950 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2.5 px-3">Outfit / Shape [Worst Pose]</th>
                  <th className="py-2.5 px-2 text-right">Conf</th>
                  <th className="py-2.5 px-2 text-right">Poke</th>
                  <th className="py-2.5 px-2 text-right">MaxD</th>
                  <th className="py-2.5 px-2 text-right">Spk</th>
                  <th className="py-2.5 px-2 text-right">Crsh</th>
                  <th className="py-2.5 px-3 text-right">wEdge</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filtered.map((row) => {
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
                })}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-4">
          {selected ? (
            <>
              <div>
                <div className="text-xs text-slate-400 uppercase tracking-wider">Selected Shape</div>
                <div className="mt-1 text-sm font-semibold text-slate-100 break-words">{selected.label}</div>
                <div className="mt-0.5 text-[11px] font-mono text-slate-400 break-all">{selected.key}</div>
              </div>

              <div>
                <div className="text-xs font-semibold text-slate-300 mb-2">
                  Per-Pose Scorecard ({selected.per_pose?.length || 0})
                </div>
                <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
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
                        Conf={p.pen_confirmed ?? 0} · Poke={p.body_poke ?? 0} · MaxD={(p.pen_max ?? 0).toFixed(2)} ·
                        wEdg={(p.worst_edge_stretch ?? 0).toFixed(1)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div className="text-xs font-semibold text-slate-300 mb-2">
                  Spatial Finding Clusters ({selected.clusters?.length || 0})
                </div>
                <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                  {(selected.clusters || []).map((c, idx) => (
                    <div key={idx} className="rounded border border-slate-800 bg-slate-950/60 px-2.5 py-1.5 text-xs font-mono">
                      <span className="text-amber-300">{c.label}</span>
                      <span className="text-slate-400">
                        {' '}
                        · {c.size}v @ {(c.max_depth ?? 0).toFixed(2)}u
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </>
          ) : (
            <div className="text-xs text-slate-400">Select a shape row to inspect per-pose metrics.</div>
          )}
        </div>
      </div>
    </div>
  );
};
