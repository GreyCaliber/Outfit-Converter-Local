import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, ImageOff } from 'lucide-react';

export interface SpikeFix {
  id: string;
  file: string;
  location: string;
  severity: string;
  title: string;
  cause: string;
  fix: string;
}

export interface ProjectStep {
  id: string;
  phase: string;
  title: string;
  status: 'done' | 'active' | 'queued';
  outcome: string;
  detail: string;
}

export interface PanelResultRow {
  id: string;
  role: string;
  confirmed: number;
  poke: number;
  fold: number;
  crush: number;
  stretch: number;
  smear: number;
  float: number;
  spikes: number;
  newClips: number;
}

export interface OwnerReviewStage {
  stage: string;
  source?: string;
  garment: string;
  pose: string;
  selection: string;
  note: string;
  file: string;
}

export interface MaxPenRow {
  pose: string;
  pre: string;
  c4b: string;
  l7: string;
  l8: string;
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
    experimentalControl?: string;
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
  projectSteps?: ProjectStep[];
  panelResults?: {
    native49?: PanelResultRow[];
    all5: PanelResultRow[];
    exclB1: PanelResultRow[];
  };
  ownerReviewStages?: OwnerReviewStage[];
  maxPenCheck?: MaxPenRow[];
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
    experimentCount: number;
  };
}

type StepFilter = 'all' | 'done' | 'active' | 'queued';
type PanelScope = 'native49' | 'all5' | 'exclB1';

function fmtDelta(val: number): string {
  if (val === 0) return '0';
  return val > 0 ? `+${val}` : `−${Math.abs(val)}`;
}

function deltaTone(val: number): string {
  if (val < 0) return 'text-emerald-400';
  if (val > 0) return 'text-amber-300';
  return 'text-slate-400';
}

function statusMeta(status: ProjectStep['status']): { label: string; color: string } {
  if (status === 'done') return { label: 'Done', color: 'text-emerald-400' };
  if (status === 'active') return { label: 'Next', color: 'text-sky-300' };
  return { label: 'Queued', color: 'text-slate-400' };
}

export const OverviewTab: React.FC<{ data: OverviewData; reviewJumpKey?: number }> = ({
  data,
  reviewJumpKey = 0,
}) => {
  const cp = data.checkpoint;
  const steps = data.projectSteps || [];
  const stages = data.ownerReviewStages || [];
  const [stepFilter, setStepFilter] = useState<StepFilter>('all');
  const [expandedStepId, setExpandedStepId] = useState<string | null>('l7-review');
  const [panelScope, setPanelScope] = useState<PanelScope>('native49');
  const [selectedStage, setSelectedStage] = useState<string>('13');
  const [imgFailed, setImgFailed] = useState(false);
  const [showRef, setShowRef] = useState(false);
  const reviewRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (reviewJumpKey > 0 && reviewRef.current) {
      reviewRef.current.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [reviewJumpKey]);

  useEffect(() => {
    setImgFailed(false);
  }, [selectedStage]);

  const filteredSteps = stepFilter === 'all' ? steps : steps.filter((s) => s.status === stepFilter);
  const doneCount = steps.filter((s) => s.status === 'done').length;
  const panelRows = data.panelResults
    ? panelScope === 'native49'
      ? data.panelResults.native49 || data.panelResults.all5
      : data.panelResults[panelScope]
    : [];
  const activeStage = stages.find((s) => s.stage === selectedStage) || stages[0];

  return (
    <div className="space-y-10">
      {/* 1. Overall Status */}
      <section className="space-y-6 pb-8 border-b border-slate-800/80">
        <div className="space-y-2.5 max-w-4xl">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-400 font-mono">
            <span>{cp?.date || '2026-12-26'}</span>
            <span aria-hidden="true">·</span>
            <span>Production: {cp?.productionEngine || 'H9b (ac79f3)'}</span>
            <span aria-hidden="true">·</span>
            <span>Control: {cp?.experimentalControl || 'C4b'}</span>
            <span aria-hidden="true">·</span>
            <span>Judge {cp?.judgeVersion || '1.4'} frozen</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-slate-50 [text-wrap:balance]">
            L7 experimental baseline · 49/49 verified · Owner review complete
          </h1>
          <p className="text-sm text-slate-300 leading-relaxed max-w-3xl">
            {cp?.summary}
          </p>
        </div>

        <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 pt-2 tabular-nums">
          <div>
            <div className="text-xs text-slate-400">Progress</div>
            <div className="mt-1 text-2xl font-semibold text-slate-50 font-mono">
              {doneCount}/{steps.length}
            </div>
            <div className="mt-1 text-xs text-slate-400">Milestones complete</div>
          </div>
          <div>
            <div className="text-xs text-slate-400">Confirmed vs C4b (49-shape sweep)</div>
            <div className="mt-1 text-2xl font-semibold text-emerald-400 font-mono">−2,879</div>
            <div className="mt-1 text-xs text-slate-400">37 improved · 11 same · 1 worse</div>
          </div>
          <div>
            <div className="text-xs text-slate-400">Poke / Fold vs C4b (sweep)</div>
            <div className="mt-1 text-2xl font-semibold text-emerald-400 font-mono">−1,268 / −1,178</div>
            <div className="mt-1 text-xs text-slate-400">Smear −3,163 · Crush −690 · Spk −4</div>
          </div>
          <div>
            <div className="text-xs text-slate-400">Next Action</div>
            <div className="mt-1 text-lg font-semibold text-sky-300 leading-snug">
              Engineering checks
            </div>
            <div className="mt-1 text-xs text-slate-400">Memory · Determinism · Runtime · In-game smoke test</div>
          </div>
        </div>
      </section>

      {/* 2. Project Steps */}
      <section className="space-y-4 pb-8 border-b border-slate-800/80">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-50">Project Steps</h2>
            <p className="text-xs text-slate-400 mt-1">
              Click any step to read the outcome and what comes next.
            </p>
          </div>
          <div className="flex items-center gap-1 p-1 bg-slate-900 border border-slate-800 rounded-md text-xs font-medium">
            {(['all', 'done', 'active', 'queued'] as StepFilter[]).map((key) => (
              <button
                key={key}
                onClick={() => setStepFilter(key)}
                className={`px-3 py-1 rounded transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 ${
                  stepFilter === key
                    ? 'bg-slate-800 text-slate-50'
                    : 'text-slate-400 hover:text-slate-200'
              }`}
              >
                {key === 'all' ? 'All' : key === 'active' ? 'Next' : key === 'done' ? 'Done' : 'Queued'}
              </button>
            ))}
          </div>
        </div>

        <div className="border border-slate-800 rounded-lg overflow-hidden bg-slate-900/40">
          {filteredSteps.length === 0 ? (
            <div className="p-6 text-sm text-slate-400">No steps match this filter.</div>
          ) : (
            <div className="divide-y divide-slate-800/70">
              {filteredSteps.map((step) => {
                const isOpen = expandedStepId === step.id;
                const st = statusMeta(step.status);
                return (
                  <div key={step.id}>
                    <button
                      onClick={() => setExpandedStepId(isOpen ? null : step.id)}
                      className="w-full px-4 py-3 text-left flex items-center gap-4 hover:bg-slate-800/35 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sky-500"
                      aria-expanded={isOpen}
                    >
                      <span className="text-slate-500 shrink-0">
                        {isOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                      </span>
                      <span className="w-24 shrink-0 text-xs text-slate-400 hidden sm:inline">
                        {step.phase}
                      </span>
                      <span className="flex-1 min-w-0 text-sm font-medium text-slate-100 truncate">
                        {step.title}
                      </span>
                      <span className="hidden md:inline text-xs text-slate-400 font-mono truncate max-w-[260px]">
                        {step.outcome}
                      </span>
                      <span className={`w-14 shrink-0 text-right text-xs font-medium ${st.color}`}>
                        {st.label}
                      </span>
                    </button>
                    {isOpen && (
                      <div className="px-4 pb-4 pt-1 pl-12 text-sm text-slate-300 leading-relaxed max-w-4xl">
                        <div className="md:hidden text-xs font-mono text-slate-400 mb-1.5">
                          {step.outcome}
                        </div>
                        {step.detail}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>

      {/* 3. Candidate Comparison (5-Shape Cached Panel) */}
      {panelRows.length > 0 && (
        <section className="space-y-4 pb-8 border-b border-slate-800/80">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-slate-50">
                {panelScope === 'native49' ? 'Native 49-Shape Deltas (Path B1)' : 'Cached Candidate Deltas vs C4b'}
              </h2>
              <p className="text-xs text-slate-400 mt-1">
                {panelScope === 'native49'
                  ? 'Negative counts mean fewer defects across all 49 verified shapes (0 fallbacks, 0 solver failures, 0 new confirmed clips vs pre-ASC).'
                  : 'Negative numbers mean fewer defects across 27 guards per shape. Every row has 0 new confirmed clips vs pre-ASC.'}
              </p>
            </div>
            <div className="flex items-center gap-1 p-1 bg-slate-900 border border-slate-800 rounded-md text-xs font-medium">
              <button
                onClick={() => setPanelScope('native49')}
                className={`px-3 py-1 rounded transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                  panelScope === 'native49' ? 'bg-slate-800 text-slate-50' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Native 49 (B1)
              </button>
              <button
                onClick={() => setPanelScope('all5')}
                className={`px-3 py-1 rounded transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                  panelScope === 'all5' ? 'bg-slate-800 text-slate-50' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Cached 5
              </button>
              <button
                onClick={() => setPanelScope('exclB1')}
                className={`px-3 py-1 rounded transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                  panelScope === 'exclB1' ? 'bg-slate-800 text-slate-50' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Excl. B1
              </button>
            </div>
          </div>

          <div className="overflow-x-auto border border-slate-800 rounded-lg bg-slate-900/40">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2.5 px-4 font-medium">Candidate</th>
                  <th className="py-2.5 px-3 font-medium">Role</th>
                  <th className="py-2.5 px-3 font-medium text-right">Confirmed</th>
                  <th className="py-2.5 px-3 font-medium text-right">Poke</th>
                  <th className="py-2.5 px-3 font-medium text-right">Fold</th>
                  <th className="py-2.5 px-3 font-medium text-right">Crush</th>
                  <th className="py-2.5 px-3 font-medium text-right">Stretch</th>
                  <th className="py-2.5 px-3 font-medium text-right">Smear</th>
                  <th className="py-2.5 px-3 font-medium text-right">Float</th>
                  <th className="py-2.5 px-4 font-medium text-right">Spikes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 font-mono">
                {panelRows.map((row) => (
                  <tr
                    key={row.id}
                    className={row.id === 'L7' ? 'bg-sky-950/20' : 'hover:bg-slate-800/30'}
                  >
                    <td className="py-3 px-4 font-semibold text-slate-50">{row.id}</td>
                    <td className="py-3 px-3 font-sans text-slate-300">{row.role}</td>
                    <td className={`py-3 px-3 text-right ${deltaTone(row.confirmed)}`}>{fmtDelta(row.confirmed)}</td>
                    <td className={`py-3 px-3 text-right ${deltaTone(row.poke)}`}>{fmtDelta(row.poke)}</td>
                    <td className={`py-3 px-3 text-right ${deltaTone(row.fold)}`}>{fmtDelta(row.fold)}</td>
                    <td className={`py-3 px-3 text-right ${deltaTone(row.crush)}`}>{fmtDelta(row.crush)}</td>
                    <td className={`py-3 px-3 text-right ${deltaTone(row.stretch)}`}>{fmtDelta(row.stretch)}</td>
                    <td className={`py-3 px-3 text-right ${deltaTone(row.smear)}`}>{fmtDelta(row.smear)}</td>
                    <td className={`py-3 px-3 text-right ${deltaTone(row.float)}`}>{fmtDelta(row.float)}</td>
                    <td className={`py-3 px-4 text-right ${deltaTone(row.spikes)}`}>{fmtDelta(row.spikes)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="text-xs text-slate-400 leading-relaxed max-w-4xl">
            {panelScope === 'native49'
              ? 'Nordic Carved T3 accounts for +8,168 of the +12,550 sweep float vs H9b (8,166 already in C4b); its native side view wraps smoothly (+0.289u median) and fit tuning is now closed.'
              : 'Why poke is positive vs C4b: C4b hides Plus poses containing excluded sliders (ActiveSetClear.py:979–980), trading Plus safety for BustierXL clearance (63.9% conflict on B1-crotch, 85.9% on Queen Marika). L7 improves both ramps over pre-ASC.'}
          </p>
        </section>
      )}

      {/* 4. Owner Visual Review Viewer */}
      {stages.length > 0 && activeStage && (
        <section ref={reviewRef} className="space-y-4 pb-8 border-b border-slate-800/80 scroll-mt-24">
          <div>
            <h2 className="text-base font-semibold text-slate-50">Owner Visual Review (12 Cached + 4 Native)</h2>
            <p className="text-xs text-slate-400 mt-1">
              Stages 01–12 compare H9b, pre-ASC, C4b, L7, and L8 (cached). Stages 13–16 compare H9b, pre-ASC, C4b, and L7 (native geometry + signed-gap heatmaps).
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <div className="lg:col-span-5 border border-slate-800 rounded-lg divide-y divide-slate-800/70 bg-slate-900/40 max-h-[460px] overflow-y-auto">
              {stages.map((s) => {
                const active = s.stage === activeStage.stage;
                const selColor =
                  s.selection === 'L7' || s.selection === 'Accepted fit'
                    ? 'text-emerald-400'
                    : s.selection.startsWith('H9b')
                      ? 'text-amber-300'
                      : 'text-slate-400';
                return (
                  <button
                    key={s.stage}
                    onClick={() => setSelectedStage(s.stage)}
                    className={`w-full px-3.5 py-2.5 text-left transition-colors cursor-pointer flex items-baseline justify-between gap-3 ${
                      active ? 'bg-slate-800/70' : 'hover:bg-slate-800/35'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-slate-100 truncate">
                        <span className="font-mono text-slate-400 mr-2">{s.stage}</span>
                        {s.garment}
                      </div>
                      <div className="text-xs text-slate-400 pl-6 truncate">
                        {s.pose}
                        {s.source ? ` · ${s.source}` : ''}
                      </div>
                    </div>
                    <span className={`text-xs font-medium whitespace-nowrap shrink-0 ${selColor}`}>
                      {s.selection}
                    </span>
                  </button>
                );
              })}
            </div>

            <div className="lg:col-span-7 space-y-3">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div className="text-sm font-medium text-slate-100">
                  {activeStage.stage}. {activeStage.garment} · {activeStage.pose}
                  {activeStage.source ? ` (${activeStage.source})` : ''}
                </div>
                <span className="text-xs text-slate-400">Selection: {activeStage.selection}</span>
              </div>

              <div className="border border-slate-800 rounded-lg overflow-hidden bg-slate-950 aspect-[16/9] flex items-center justify-center">
                {imgFailed ? (
                  <div className="flex flex-col items-center gap-2 p-6 text-center text-slate-400">
                    <ImageOff className="w-6 h-6 text-slate-500" />
                    <div className="text-xs font-medium text-slate-300">
                      Preview image unavailable ({activeStage.file})
                    </div>
                    <div className="text-xs text-slate-500 max-w-sm">
                      Check docs/images/ws5-owner-review/ locally to view the full comparison image.
                    </div>
                  </div>
                ) : (
                  <img
                    src={`/review-images/${activeStage.file}`}
                    alt={`Stage ${activeStage.stage}: ${activeStage.garment} ${activeStage.pose} (${activeStage.source || 'Cached'}) comparison`}
                    referrerPolicy="no-referrer"
                    onError={() => setImgFailed(true)}
                    className="w-full h-full object-contain"
                  />
                )}
              </div>

              <p className="text-xs text-slate-300 leading-relaxed">
                <span className="text-slate-400">Notes: </span>
                {activeStage.note}
              </p>
              {(activeStage.stage === '12' || activeStage.stage === '13') && (
                <p className="text-xs text-amber-200/90 leading-relaxed">
                  Upstream displacement check: H9b → pre-ASC moved up to 11.405u (gap P95 +2.371u) vs 0.292u (+0.024u) in L7. Both F1 and the 0.25u panel-shift check regressed clipping/folds, so Steel fit tuning is closed for now.
                </p>
              )}
            </div>
          </div>
        </section>
      )}

      {/* 5. Collapsible Reference Details */}
      <section className="space-y-4">
        <button
          onClick={() => setShowRef((v) => !v)}
          className="flex items-center gap-2 text-sm font-medium text-slate-300 hover:text-slate-100 transition-colors cursor-pointer"
          aria-expanded={showRef}
        >
          {showRef ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          Reference details (gates, rules, max-penetration check, workstreams)
        </button>

        {showRef && (
          <div className="space-y-8 pt-2">
            {cp && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
                <div className="space-y-2.5">
                  <h3 className="text-sm font-semibold text-slate-100">Path B Adoption Gates</h3>
                  <ul className="space-y-1.5 text-xs text-slate-300 list-disc pl-4 leading-relaxed">
                    {cp.adoptionGates.map((g, i) => (
                      <li key={i}>{g}</li>
                    ))}
                  </ul>
                </div>
                <div className="space-y-2.5">
                  <h3 className="text-sm font-semibold text-slate-100">Hard Ground Rules (R1–R7)</h3>
                  <div className="space-y-1.5 text-xs leading-relaxed">
                    {cp.hardRules.map((r) => (
                      <div key={r.id}>
                        <span className="font-mono font-semibold text-sky-300">{r.id} · {r.name}: </span>
                        <span className="text-slate-400">{r.detail}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {data.maxPenCheck && data.maxPenCheck.length > 0 && (
              <div className="space-y-2.5">
                <h3 className="text-sm font-semibold text-slate-100">Fast Maximum Penetration Check (game units)</h3>
                <p className="text-xs text-slate-400">
                  V = vertex, E = edge midpoint, F = adaptive face sample. Neither L7 nor L8 exceeded pre-ASC on these four triggers.
                </p>
                <div className="overflow-x-auto border border-slate-800 rounded-lg bg-slate-900/40">
                  <table className="w-full text-left text-xs tabular-nums font-mono">
                    <thead className="border-b border-slate-800 text-slate-400 font-sans">
                      <tr>
                        <th className="py-2 px-4 font-medium">Pose</th>
                        <th className="py-2 px-3 font-medium">Pre-ASC</th>
                        <th className="py-2 px-3 font-medium">C4b</th>
                        <th className="py-2 px-3 font-medium">L7</th>
                        <th className="py-2 px-4 font-medium">L8</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70 text-slate-300">
                      {data.maxPenCheck.map((row) => (
                        <tr key={row.pose}>
                          <td className="py-2.5 px-4 font-sans text-slate-100">{row.pose}</td>
                          <td className="py-2.5 px-3">{row.pre}</td>
                          <td className="py-2.5 px-3">{row.c4b}</td>
                          <td className="py-2.5 px-3">{row.l7}</td>
                          <td className="py-2.5 px-4">{row.l8}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {data.workstreams && (
              <div className="space-y-2.5">
                <h3 className="text-sm font-semibold text-slate-100">Workstreams (WS0–WS7)</h3>
                <div className="overflow-x-auto border border-slate-800 rounded-lg bg-slate-900/40">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-2 px-4 font-medium">WS</th>
                        <th className="py-2 px-3 font-medium">Workstream</th>
                        <th className="py-2 px-3 font-medium">State</th>
                        <th className="py-2 px-3 font-medium">Artifact</th>
                        <th className="py-2 px-4 font-medium">Notes</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {data.workstreams.map((ws) => (
                        <tr key={ws.id}>
                          <td className="py-2.5 px-4 font-mono font-semibold text-slate-200 whitespace-nowrap">{ws.id}</td>
                          <td className="py-2.5 px-3 text-slate-100 whitespace-nowrap">{ws.title}</td>
                          <td className="py-2.5 px-3 font-mono whitespace-nowrap text-slate-300">{ws.status}</td>
                          <td className="py-2.5 px-3 font-mono text-slate-300 whitespace-nowrap">{ws.artifact}</td>
                          <td className="py-2.5 px-4 text-slate-400">{ws.notes}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="text-xs text-slate-500 font-mono">
              cfg_hash={data.configHash} · Test pack OSPs: {data.testPack?.osps?.length ?? 0} · Logged runs: {data.metricsSummary.experimentCount}
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
