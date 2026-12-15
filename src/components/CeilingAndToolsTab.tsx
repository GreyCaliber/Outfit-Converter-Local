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

export const CeilingAndToolsTab: React.FC<{ mode: 'ceiling' | 'tools' | 'experiments' }> = ({ mode }) => {
  const [ceilingData, setCeilingData] = useState<{
    counts?: Record<string, number>;
    shapes?: CeilingShape[];
    fingerprint?: { summary?: string };
  } | null>(null);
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

  const [expData, setExpData] = useState<{
    experiments: Array<Record<string, unknown>>;
    ws4Trace: string;
    ablateLatest: string;
  } | null>(null);

  useEffect(() => {
    if (mode === 'ceiling') {
      fetch('/api/bench/ceiling')
        .then((r) => r.json())
        .then(setCeilingData)
        .catch(() => {});
    } else if (mode === 'experiments') {
      fetch('/api/experiments')
        .then((r) => r.json())
        .then(setExpData)
        .catch(() => {});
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

  if (mode === 'ceiling') {
    const shapes = (ceilingData?.shapes || []).filter(
      (s) => labelFilter === 'all' || s.label === labelFilter,
    );
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4">
          <div className="text-xs font-mono text-slate-300">
            {ceilingData?.fingerprint?.summary || 'Loading WS3 feasibility ceiling...'}
          </div>
          <div className="flex gap-1.5">
            {(['all', 'fixable', 'mesh-limited', 'needs-geometry'] as const).map((f) => (
              <button
                key={f}
                onClick={() => setLabelFilter(f)}
                className={`px-2.5 py-1 rounded text-xs cursor-pointer ${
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

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {shapes.map((s) => (
            <div key={s.key} className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div className="text-xs font-mono text-slate-200 break-all">{s.key}</div>
                <span
                  className={`shrink-0 text-[11px] px-2 py-0.5 rounded font-medium ${
                    s.label === 'fixable'
                      ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                      : s.label === 'mesh-limited'
                        ? 'bg-amber-950 text-amber-300 border border-amber-800'
                        : 'bg-rose-950 text-rose-300 border border-rose-800'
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
                      Spk={p.spike_verts} · wEdg={p.worst_edge_stretch.toFixed(1)} · Fld={p.fold_tris} · Poke=
                      {p.body_poke}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (mode === 'experiments') {
    return (
      <div className="space-y-5">
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
          <h3 className="text-sm font-semibold text-slate-100 mb-3">
            Experiment Log (experiments.jsonl)
          </h3>
          <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
            {(expData?.experiments || []).map((e, i) => (
              <div key={i} className="rounded border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1">
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="font-mono text-sky-300">{String(e.task || '')}</span>
                  <span className="font-mono text-slate-400">{String(e.timestamp || '')}</span>
                </div>
                <div className="text-slate-200">{String(e.hypothesis || '')}</div>
                <div className="font-mono text-[11px] text-slate-400">
                  verdict={String(e.verdict || '')} · fp={String(e.fp_before || '')}→{String(e.fp_after || '')}
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
          <h3 className="text-sm font-semibold text-slate-100 mb-2">
            WS4 Spike &amp; Collar Trace (ws4_trace_latest.txt)
          </h3>
          <pre className="rounded bg-slate-950 border border-slate-800 p-3 text-[11px] text-slate-300 overflow-x-auto max-h-96">
            {expData?.ws4Trace || 'No trace loaded.'}
          </pre>
        </section>
      </div>
    );
  }

  return (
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
  );
};
