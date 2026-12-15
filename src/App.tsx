import React, { useEffect, useState } from 'react';
import { Activity, Layers, SearchCheck, Wrench, FlaskConical } from 'lucide-react';
import { OverviewTab, type OverviewData } from './components/OverviewTab.tsx';
import { BenchmarksTab } from './components/BenchmarksTab.tsx';
import { CeilingAndToolsTab } from './components/CeilingAndToolsTab.tsx';

type TabId = 'overview' | 'benchmarks' | 'ceiling' | 'tools' | 'experiments';

export default function App() {
  const [tab, setTab] = useState<TabId>('overview');
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string>('');

  useEffect(() => {
    fetch('/api/overview')
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(setOverview)
      .catch((e) => setError(String(e)));
  }, []);

  const navItems: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
    { id: 'overview', label: 'Spike Audit & Overview', icon: <Activity className="w-4 h-4" /> },
    { id: 'benchmarks', label: 'Benchmarks & Compare v2', icon: <SearchCheck className="w-4 h-4" /> },
    { id: 'ceiling', label: 'WS3 Ceiling', icon: <Layers className="w-4 h-4" /> },
    { id: 'experiments', label: 'WS4 Trace & Experiments', icon: <FlaskConical className="w-4 h-4" /> },
    { id: 'tools', label: 'Slider & OSP Inspector', icon: <Wrench className="w-4 h-4" /> },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-50">
              DV / 3BAv2 Outfit Converter Workbench
            </h1>
            <p className="text-xs text-slate-400">
              Spike diagnostics, Compare v2 regression gates, WS3 feasibility ceiling &amp; BodySlide XML inspector
            </p>
          </div>
          <nav className="flex flex-wrap gap-1.5">
            {navItems.map((item) => (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                  tab === item.id
                    ? 'bg-sky-600 text-white'
                    : 'bg-slate-800/80 text-slate-300 hover:bg-slate-800'
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6">
        {error && (
          <div className="mb-4 rounded-md border border-rose-800 bg-rose-950/60 px-4 py-3 text-xs text-rose-200">
            Failed to load workbench data: {error}
          </div>
        )}
        {tab === 'overview' && overview && <OverviewTab data={overview} />}
        {tab === 'benchmarks' && <BenchmarksTab />}
        {tab === 'ceiling' && <CeilingAndToolsTab mode="ceiling" />}
        {tab === 'experiments' && <CeilingAndToolsTab mode="experiments" />}
        {tab === 'tools' && <CeilingAndToolsTab mode="tools" />}
      </main>
    </div>
  );
}
