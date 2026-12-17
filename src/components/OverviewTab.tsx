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
  checkpoint?: {
    date: string;
    productionEngine: string;
    productionCanary: string;
    productionFingerprint: string;
    shadowBranch: string;
    shadowObserverEngine: string;
    judgeVersion: string;
    latestCompletedExperiment: string;
    nextExperiment: string;
    summary: string;
    adoptionGates: string[];
    hardRules: Array<{ id: string; name: string; detail: string }>;
  };
  workstreams?: Array<{
    id: string;
    title: string;
    status: string;
    artifact: string;
    notes: string;
  }>;
  presetTiers?: Array<{
    tier: string;
    scenario: string;
    calibratedScale: string;
    keyWeights: string;
    gateRule: string;
  }>;
  nativeGuards?: {
    total: number;
    breakdown: string;
  };
  solverV2Spec?: {
    file: string;
    plannedConfigFlag: string;
    maxActiveSliders: number;
    maxSliderDelta: number;
    tuckedRule: string;
    stageA1: string;
    stageA2: string;
  };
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
  const cp = data.checkpoint;

  return (
    <div className="space-y-6">
      {cp && (
        <section className="rounded-lg border border-slate-800 bg-slate-900/70 p-5 space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-slate-100">
                Current Checkpoint ({cp.date}) — {cp.productionEngine} Production / {cp.nextExperiment} Next
              </h2>
              <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-mono text-slate-400">
                <span>Main fp={cp.productionFingerprint}</span>
                <span aria-hidden="true">·</span>
                <span>Branch {cp.shadowBranch}</span>
                <span aria-hidden="true">·</span>
                <span>Observer {cp.shadowObserverEngine}</span>
                <span aria-hidden="true">·</span>
                <span>Judge {cp.judgeVersion}</span>
                <span aria-hidden="true">·</span>
                <span>Latest {cp.latestCompletedExperiment}</span>
              </div>
            </div>
            <span className="font-mono text-xs text-sky-300 tabular-nums">
              cfg_hash={data.configHash}
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed max-w-5xl">{cp.summary}</p>
        </section>
      )}

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 tabular-nums">
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">WS4 Fixes Landed</div>
          <div className="mt-1 text-2xl font-semibold text-emerald-400">{data.appliedSpikeFixes.length}</div>
          <div className="mt-1 text-xs text-slate-400">Includes H9b (ac79f3)</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Fast Baseline Clean</div>
          <div className="mt-1 text-2xl font-semibold text-slate-100">
            {m.cleanShapes}/{m.groupedShapes}
          </div>
          <div className="mt-1 text-xs text-slate-400">grouped shapes in fast.json</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Baseline Spike Verts</div>
          <div className="mt-1 text-2xl font-semibold text-rose-400">{m.totalSpikes}</div>
          <div className="mt-1 text-xs text-slate-400">Max edge stretch {m.worstEdge.toFixed(1)}x</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Confirmed Clip / Poke</div>
          <div className="mt-1 text-2xl font-semibold text-amber-300">
            {m.totalConf} / {m.totalPoke}
          </div>
          <div className="mt-1 text-xs text-slate-400">across {data.testPack?.osps?.length ?? 9} test-pack OSPs</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">WS3 Ceiling Split</div>
          <div className="mt-1 text-lg font-semibold text-sky-300">
            {m.ceilingCounts
              ? `${m.ceilingCounts.fixable ?? 0} fix / ${m.ceilingCounts['mesh-limited'] ?? 0} mesh / ${m.ceilingCounts['needs-geometry'] ?? 0} geom`
              : 'N/A'}
          </div>
          <div className="mt-1 text-xs text-slate-400">{m.experimentCount} logged runs in ledger</div>
        </div>
      </div>

      {data.workstreams && (
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Workstream Status (WS0–WS7)</h2>
              <p className="text-xs text-slate-400 mt-0.5">
                WS4 is closed with H9b in production (H12/H13 deferred); WS5 is active on ws5/solver-v2-prototype.
              </p>
            </div>
            {data.nativeGuards && (
              <span className="text-xs font-mono text-slate-300 tabular-nums">
                {data.nativeGuards.total} Native Guards
              </span>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2.5 px-4">WS</th>
                  <th className="py-2.5 px-3">Workstream</th>
                  <th className="py-2.5 px-3">State</th>
                  <th className="py-2.5 px-3">Artifact / Fingerprint</th>
                  <th className="py-2.5 px-4">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {data.workstreams.map((ws) => (
                  <tr key={ws.id} className="hover:bg-slate-800/30">
                    <td className="py-2.5 px-4 font-mono font-semibold text-slate-200 whitespace-nowrap">{ws.id}</td>
                    <td className="py-2.5 px-3 font-medium text-slate-100 whitespace-nowrap">{ws.title}</td>
                    <td className="py-2.5 px-3 whitespace-nowrap">
                      <span
                        className={`font-mono text-xs ${
                          ws.status === 'completed'
                            ? 'text-emerald-400'
                            : ws.status === 'in_progress'
                              ? 'text-sky-300'
                              : ws.status === 'closed'
                                ? 'text-amber-300'
                                : 'text-slate-400'
                        }`}
                      >
                        {ws.status}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 font-mono text-slate-300 whitespace-nowrap">{ws.artifact}</td>
                    <td className="py-2.5 px-4 text-slate-400">{ws.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Landed Solver Fixes (MorphEngine.py — H0 through H9b)
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Verified zero-regression fixes forming the H9b production baseline (`{cp?.productionCanary || 'ws4_h9b_cord_z_guard'}`).
            </p>
          </div>
          <span className="font-mono text-xs text-slate-400">
            ENGINE_VERSION={String(data.config.ENGINE_VERSION || '1.0')}
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          {data.appliedSpikeFixes.map((item) => (
            <div
              key={item.id}
              className="rounded-md border border-slate-800 bg-slate-950/70 p-4 space-y-2"
            >
              <div className="flex items-center justify-between gap-2 text-xs font-mono">
                <span className="text-sky-300">
                  {item.file} · {item.location}
                </span>
                <span
                  className={
                    item.severity === 'critical'
                      ? 'text-rose-400 font-medium'
                      : item.severity === 'high'
                        ? 'text-amber-300 font-medium'
                        : 'text-slate-400 font-medium'
                  }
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

      {data.presetTiers && (
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100">
              In-Game Preset Stacking Model &amp; Priority Tiers (Preserve Signed Weights &gt; 1.0)
            </h2>
            {data.nativeGuards && (
              <span className="text-xs text-slate-400">{data.nativeGuards.breakdown}</span>
            )}
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
            {data.presetTiers.map((t) => (
              <div key={t.tier} className="rounded border border-slate-800 bg-slate-950/60 p-3.5 space-y-1.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-sky-300">{t.tier}</span>
                  <span className="font-mono text-slate-400">{t.calibratedScale}</span>
                </div>
                <div className="font-medium text-slate-100">{t.scenario}</div>
                <div className="font-mono text-[11px] text-slate-400 leading-relaxed">{t.keyWeights}</div>
                <div className="text-slate-300 pt-1 border-t border-slate-800/80">{t.gateRule}</div>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-100">
            Stress Preset Stack (Config.STRESS_PRESETS)
          </h2>
          <div className="space-y-2">
            {data.stressPresets.map((p) => (
              <div key={p.name} className="rounded border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-100">{p.name}</span>
                  {p.stack_scale !== undefined && (
                    <span className="font-mono text-sky-300 tabular-nums">stack_scale={p.stack_scale}</span>
                  )}
                </div>
                <div className="mt-1 text-slate-400 font-mono truncate" title={p.stack_preset_xml || p.preset_xml || ''}>
                  {p.base_preset ? `base=${p.base_preset}` : `xml=${p.preset_xml || 'inline'}`}
                  {p.stack_preset_xml ? ` + ${p.stack_preset_xml.split('\\').pop()}` : ''}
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

        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 className="text-sm font-semibold text-slate-100">
            Test Pack OSPs ({data.testPack?.osps?.length ?? 0}) &amp; Golden Target
          </h2>
          {data.golden?.fingerprint?.summary && (
            <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5 text-xs font-mono text-slate-300">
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

      {cp && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5 space-y-2.5">
            <h2 className="text-sm font-semibold text-slate-100">WS5 Production Adoption Gates</h2>
            <ul className="space-y-1.5 text-xs text-slate-300 list-disc pl-4">
              {cp.adoptionGates.map((g, i) => (
                <li key={i}>{g}</li>
              ))}
            </ul>
          </section>
          <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-5 space-y-2.5">
            <h2 className="text-sm font-semibold text-slate-100">Hard Ground Rules (R1–R7)</h2>
            <div className="space-y-1.5 text-xs">
              {cp.hardRules.map((r) => (
                <div key={r.id} className="text-slate-300">
                  <span className="font-mono font-semibold text-sky-300">{r.id} ({r.name}): </span>
                  <span className="text-slate-400">{r.detail}</span>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
};
