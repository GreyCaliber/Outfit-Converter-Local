import React, { useEffect, useState } from 'react';
import { OverviewTab, type OverviewData } from './components/OverviewTab.tsx';
import { BenchmarksTab } from './components/BenchmarksTab.tsx';
import { CeilingAndToolsTab } from './components/CeilingAndToolsTab.tsx';

type TabId = 'overview' | 'benchmarks' | 'ceiling' | 'experiments' | 'tools';

const NAV_ITEMS: Array<{ id: TabId; label: string }> = [
  { id: 'overview', label: 'Overview' },
  { id: 'benchmarks', label: 'Benchmarks' },
  { id: 'ceiling', label: 'Ceiling' },
  { id: 'experiments', label: 'Experiments' },
  { id: 'tools', label: 'Inspectors' },
];

export default function App() {
  const [tab, setTab] = useState<TabId>('overview');
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>('');
  const [reviewJumpKey, setReviewJumpKey] = useState(0);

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

  const handleOpenReview = () => {
    setTab('overview');
    setReviewJumpKey((k) => k + 1);
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/95 backdrop-blur-sm">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between gap-8">
          <button
            onClick={() => setTab('overview')}
            className="text-base font-semibold tracking-tight text-slate-50 whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 rounded"
          >
            DV Outfit Converter
          </button>

          <nav aria-label="Primary" className="hidden md:flex items-center gap-6 text-sm font-medium shrink-0">
            {NAV_ITEMS.map((item) => {
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setTab(item.id)}
                  className={`relative py-1 transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 rounded ${
                    active ? 'text-slate-50' : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {item.label}
                  {active && (
                    <span
                      aria-hidden="true"
                      className="absolute inset-x-0 -bottom-[21px] h-px bg-sky-400"
                    />
                  )}
                </button>
              );
            })}
          </nav>

          <button
            onClick={handleOpenReview}
            className="px-4 py-2 text-xs font-medium text-slate-950 bg-slate-100 rounded-md hover:bg-white transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            Visual Review
          </button>
        </div>

        <nav
          aria-label="Mobile"
          className="md:hidden border-t border-slate-800/70 px-4 flex items-center gap-5 overflow-x-auto h-11 text-xs font-medium"
        >
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              onClick={() => setTab(item.id)}
              className={`h-full border-b whitespace-nowrap shrink-0 cursor-pointer ${
                tab === item.id
                  ? 'border-sky-400 text-slate-50'
                  : 'border-transparent text-slate-400'
              }`}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-8">
        {error && (
          <div className="mb-6 border border-rose-900 bg-rose-950/40 rounded-md px-4 py-3 text-sm text-rose-200">
            Failed to load workbench data: {error}
          </div>
        )}
        {tab === 'overview' && loading && (
          <div className="py-12 space-y-4 animate-pulse" aria-busy="true">
            <div className="h-7 w-72 bg-slate-900 rounded" />
            <div className="h-4 w-full max-w-2xl bg-slate-900 rounded" />
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 pt-4">
              <div className="h-16 bg-slate-900 rounded" />
              <div className="h-16 bg-slate-900 rounded" />
              <div className="h-16 bg-slate-900 rounded" />
              <div className="h-16 bg-slate-900 rounded" />
            </div>
          </div>
        )}
        {tab === 'overview' && !loading && overview && (
          <OverviewTab data={overview} reviewJumpKey={reviewJumpKey} />
        )}
        {tab === 'benchmarks' && <BenchmarksTab />}
        {tab === 'ceiling' && <CeilingAndToolsTab mode="ceiling" />}
        {tab === 'experiments' && <CeilingAndToolsTab mode="experiments" />}
        {tab === 'tools' && <CeilingAndToolsTab mode="tools" />}
      </main>
    </div>
  );
}
