import React, { useEffect, useState } from 'react';
import { Activity, Layers, SearchCheck, Wrench, FlaskConical } from 'lucide-react';
import { OverviewTab, type OverviewData } from './components/OverviewTab.tsx';
import { BenchmarksTab } from './components/BenchmarksTab.tsx';
import { CeilingAndToolsTab } from './components/CeilingAndToolsTab.tsx';

type TabId = 'overview' | 'benchmarks' | 'ceiling' | 'experiments' | 'tools';

export default function App() {
  const [tab, setTab] = useState<TabId>('overview');
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>('');

  useEffect(() => {
    setLoading(true);
    fetch('/api/overview')
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d) => {
        setOverview(d);
        setLoading(false);
      })
      .catch((e) => {
        setError(String(e));
        setLoading(false);
      });
  }, []);

  const navItems: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
    { id: 'overview', label: 'Checkpoint & Overview', icon: <Activity className="w-4 h-4 shrink-0" /> },
    { id: 'benchmarks', label: 'Benchmarks & Judge 1.4', icon: <SearchCheck className="w-4 h-4 shrink-0" /> },
    { id: 'ceiling', label: 'WS3 Ceiling', icon: <Layers className="w-4 h-4 shrink-0" /> },
    { id: 'experiments', label: 'WS5 & Experiments', icon: <FlaskConical className="w-4 h-4 shrink-0" /> },
    { id: 'tools', label: 'Inspectors', icon: <Wrench className="w-4 h-4 shrink-0" /> },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3.5 flex items-center justify-between gap-8 overflow-x-auto">
          <span className="text-base font-semibold tracking-tight text-slate-50 whitespace-nowrap shrink-0">
            DV Outfit Converter Workbench
          </span>
          <nav className="flex items-center gap-1.5 shrink-0">
            {navItems.map((item) => (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                  tab === item.id
                    ? 'bg-sky-600 text-white'
                    : 'bg-slate-800/70 text-slate-300 hover:bg-slate-800 hover:text-slate-100'
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>
          <span className="hidden lg:inline-block font-mono text-xs text-slate-400 whitespace-nowrap shrink-0 tabular-nums">
            {overview?.checkpoint ? `${overview.checkpoint.productionEngine} · Next: ${overview.checkpoint.nextExperiment}` : 'Loading...'}
          </span>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6">
        {error && (
          <div className="mb-4 rounded-md border border-rose-800 bg-rose-950/60 px-4 py-3 text-xs text-rose-200">
            Failed to load workbench data: {error}
          </div>
        )}
        {tab === 'overview' && loading && (
          <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-6 text-xs text-slate-400">
            Loading checkpoint and configuration data...
          </div>
        )}
        {tab === 'overview' && !loading && overview && <OverviewTab data={overview} />}
        {tab === 'benchmarks' && <BenchmarksTab />}
        {tab === 'ceiling' && <CeilingAndToolsTab mode="ceiling" />}
        {tab === 'experiments' && <CeilingAndToolsTab mode="experiments" />}
        {tab === 'tools' && <CeilingAndToolsTab mode="tools" />}
      </main>
    </div>
  );
}
