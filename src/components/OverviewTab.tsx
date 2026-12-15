import React from 'react';

export interface SpikeFix {
  id: string;
  file: string;
  location: string;
  severity: string;
  title: string;
  cause: string;
  fix: string;
}

export interface OverviewData {
  config: Record<string, unknown>;
  configHash: string;
  stressPresets: Array<{
    name: string;
    preset_xml?: string;
    base_preset?: string;
    stack_preset_xml?: string;
    stack_scale?: number;
    weights?: Record<string, number>;
    target_sliders?: string[];
  }>;
  appliedSpikeFixes: SpikeFix[];
  testPack: {
    default_mode?: string;
    scoring?: Record<string, number>;
    osps?: Array<{ path: string; slidersets?: string[] }>;
  } | null;
  golden: {
    name?: string;
    osp?: string;
    recorded_utc?: string;
    fingerprint?: { summary?: string };
  } | null;
  metricsSummary: {
    groupedShapes: number;
    cleanShapes: number;
    totalSpikes: number;
    totalConf: number;
    totalPoke: number;
    worstEdge: number;
    baselineFingerprint?: { summary?: string } | null;
    ceilingCounts?: Record<string, number> | null;
    ceilingFingerprint?: { summary?: string } | null;
    experimentCount: number;
  };
}

export const OverviewTab: React.FC<{ data: OverviewData }> = ({ data }) => {
  const m = data.metricsSummary;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs uppercase tracking-wider text-slate-400">Spike Fixes Applied</div>
          <div className="mt-1 text-2xl font-semibold text-emerald-400">{data.appliedSpikeFixes.length}</div>
          <div className="mt-1 text-xs text-slate-400">MorphEngine.py + Converter.py</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs uppercase tracking-wider text-slate-400">Baseline Shapes</div>
          <div className="mt-1 text-2xl font-semibold text-slate-100">
            {m.cleanShapes}/{m.groupedShapes}
          </div>
          <div className="mt-1 text-xs text-slate-400">clean in fast.json</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs uppercase tracking-wider text-slate-400">Baseline Spike Verts</div>
          <div className="mt-1 text-2xl font-semibold text-rose-400">{m.totalSpikes}</div>
          <div className="mt-1 text-xs text-slate-400">Max edge stretch {m.worstEdge.toFixed(1)}x</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs uppercase tracking-wider text-slate-400">Confirmed Clip / Poke</div>
          <div className="mt-1 text-2xl font-semibold text-amber-300">
            {m.totalConf} / {m.totalPoke}
          </div>
          <div className="mt-1 text-xs text-slate-400">across 9 test-pack OSPs</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs uppercase tracking-wider text-slate-400">WS3 Ceiling Split</div>
          <div className="mt-1 text-lg font-semibold text-sky-300">
            {m.ceilingCounts
              ? `${m.ceilingCounts.fixable ?? 0} fix / ${m.ceilingCounts['mesh-limited'] ?? 0} mesh / ${m.ceilingCounts['needs-geometry'] ?? 0} geom`
              : 'N/A'}
          </div>
          <div className="mt-1 text-xs text-slate-400">{m.experimentCount} logged experiments</div>
        </div>
      </div>

      <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div>
            <h2 className="text-base font-semibold text-slate-100">
              Root-Cause Spike Fixes Applied to Solver
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Bugs identified in MorphEngine.py &amp; Converter.py that directly generated spikes or let them survive stress calibration.
            </p>
          </div>
          <span className="font-mono text-xs px-2.5 py-1 rounded bg-slate-800 text-slate-300 border border-slate-700">
            cfg_hash={data.configHash}
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          {data.appliedSpikeFixes.map((item) => (
            <div
              key={item.id}
              className="rounded-md border border-slate-800 bg-slate-950/70 p-4 space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs text-sky-300">
                  {item.file} · {item.location}
                </span>
                <span
                  className={`text-[11px] font-medium uppercase px-2 py-0.5 rounded ${
                    item.severity === 'critical'
                      ? 'bg-rose-950/80 text-rose-300 border border-rose-800/70'
                      : 'bg-amber-950/80 text-amber-300 border border-amber-800/70'
                  }`}
                >
                  {item.severity}
                </span>
              </div>
              <h3 className="text-sm font-semibold text-slate-100">{item.title}</h3>
              <p className="text-xs text-slate-400 leading-relaxed">
                <span className="text-rose-300 font-medium">Cause: </span>
                {item.cause}
              </p>
              <p className="text-xs text-slate-300 leading-relaxed">
                <span className="text-emerald-400 font-medium">Fix: </span>
                {item.fix}
              </p>
            </div>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5">
          <h2 className="text-sm font-semibold text-slate-100 mb-3">
            Stress Preset Stack (Tiered Orthogonal Calibration)
          </h2>
          <div className="space-y-2.5">
            {data.stressPresets.map((p) => (
              <div key={p.name} className="rounded border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-100">{p.name}</span>
                  {p.stack_scale !== undefined && (
                    <span className="font-mono text-sky-300">stack_scale={p.stack_scale}</span>
                  )}
                </div>
                <div className="mt-1 text-slate-400 font-mono truncate">
                  {p.base_preset ? `base=${p.base_preset}` : `xml=${p.preset_xml || 'inline'}`}
                  {p.stack_preset_xml ? ` + ${p.stack_preset_xml}` : ''}
                </div>
                {p.target_sliders && (
                  <div className="mt-1 text-slate-400">
                    Isolated targets: <span className="text-amber-300">{p.target_sliders.join(', ')}</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5">
          <h2 className="text-sm font-semibold text-slate-100 mb-3">
            Test Pack OSPs ({data.testPack?.osps?.length ?? 0}) &amp; Golden Target
          </h2>
          {data.golden?.fingerprint?.summary && (
            <div className="mb-3 rounded border border-slate-800 bg-slate-950/70 p-2.5 text-xs font-mono text-slate-300">
              Golden: {data.golden.fingerprint.summary}
            </div>
          )}
          <div className="space-y-1.5 max-h-64 overflow-y-auto pr-1">
            {(data.testPack?.osps || []).map((o, idx) => {
              const short = o.path.split('/').slice(-4).join('/');
              return (
                <div
                  key={idx}
                  className="rounded border border-slate-800/80 bg-slate-950/50 px-3 py-2 text-xs"
                >
                  <div className="font-mono text-slate-200 truncate" title={o.path}>
                    {short}
                  </div>
                  {o.slidersets && (
                    <div className="text-slate-400 mt-0.5">Filter: {o.slidersets.join(', ')}</div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      </div>
    </div>
  );
};
