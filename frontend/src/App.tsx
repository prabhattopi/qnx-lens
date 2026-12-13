import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowRightLeft,
  CheckCircle2,
  Cpu,
  FileUp,
  Layers,
  Play,
  ShieldAlert,
  Timer,
  X,
} from 'lucide-react';
import {
  fetchComparison,
  fetchHealth,
  fetchQemuStatus,
  fetchTraceReport,
  fetchTraces,
  triggerQemuCapture,
  uploadTraceFile,
} from './api/client';
import { CopilotPanel } from './components/CopilotPanel';
import { HistogramChart } from './components/HistogramChart';
import { IpcChart } from './components/IpcChart';
import { TimelineChart } from './components/TimelineChart';
import type {
  HealthResponse,
  TraceAnalysisReport,
  TraceComparison,
  TraceListItem,
} from './types/qnx';

function fmtUs(val: number): string {
  if (val >= 1000) return `${(val / 1000).toFixed(2)} ms`;
  return `${val.toFixed(1)} µs`;
}

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [traces, setTraces] = useState<TraceListItem[]>([]);
  const [activeTraceId, setActiveTraceId] = useState<string>('demo_inversion');
  const [compareWithId, setCompareWithId] = useState<string>('demo_fixed');
  const [report, setReport] = useState<TraceAnalysisReport | null>(null);
  const [comparison, setComparison] = useState<TraceComparison | null>(null);
  const [showKernelThreads, setShowKernelThreads] = useState(false);
  const [showMcpModal, setShowMcpModal] = useState(false);
  const [qemuAvailable, setQemuAvailable] = useState(false);
  const [capturingQemu, setCapturingQemu] = useState(false);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  async function loadInitial() {
    setLoading(true);
    setError(null);
    try {
      const [h, t, q] = await Promise.all([
        fetchHealth(),
        fetchTraces(),
        fetchQemuStatus().catch(() => ({ available: false, qnx_sdp_dir: '' })),
      ]);
      setHealth(h);
      setTraces(t.traces);
      setQemuAvailable(q.available);
      const ids = t.traces.map((x) => x.trace_id);
      if (ids.length > 0 && !ids.includes(activeTraceId)) {
        setActiveTraceId(ids[0]);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to connect to QNX-Lens FastAPI backend on port 8000'
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadInitial();
  }, []);

  useEffect(() => {
    if (!activeTraceId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);

    const compareTarget =
      compareWithId && compareWithId !== activeTraceId ? compareWithId : null;

    Promise.all([
      fetchTraceReport(activeTraceId),
      compareTarget ? fetchComparison(activeTraceId, compareTarget) : Promise.resolve(null),
    ])
      .then(([rep, cmp]) => {
        if (cancelled) return;
        setReport(rep);
        setComparison(cmp);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : 'Failed to load trace report');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeTraceId, compareWithId]);

  async function handleFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const res = await uploadTraceFile(file);
      const list = await fetchTraces();
      setTraces(list.traces);
      setActiveTraceId(res.trace_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  async function handleQemuCapture() {
    if (!qemuAvailable || capturingQemu) return;
    setCapturingQemu(true);
    setError(null);
    try {
      await triggerQemuCapture();
      const list = await fetchTraces();
      setTraces(list.traces);
      const rep = await fetchTraceReport(activeTraceId);
      setReport(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'QEMU capture failed');
    } finally {
      setCapturingQemu(false);
    }
  }

  const visibleThreads = useMemo(() => {
    if (!report) return [];
    const filtered = showKernelThreads
      ? report.threads
      : report.threads.filter((t) => t.pid !== 1);
    return [...filtered].sort(
      (a, b) =>
        b.mutex_wait_max_us - a.mutex_wait_max_us ||
        b.ready_wait_max_us - a.ready_wait_max_us ||
        b.running_us - a.running_us
    );
  }, [report, showKernelThreads]);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Workbench Header */}
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-500 text-slate-950 shadow-lg shadow-emerald-500/20">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-bold tracking-tight text-white">
                  QNX-Lens
                </h1>
                <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] font-medium text-emerald-300">
                  QNX OS {report?.metadata.sys_release ?? '8.0.0'}
                </span>
                <button
                  type="button"
                  onClick={() => setShowMcpModal(true)}
                  className="hidden rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] text-cyan-300 transition hover:bg-cyan-500/20 sm:inline-block"
                  title="View MCP IDE connection config & Codelab guide"
                >
                  MCP /mcp
                </button>
              </div>
              <p className="text-xs text-slate-400">
                Real-Time Kernel Trace, Microsecond Jitter Flamegraph &amp; AI Copilot
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <label className="flex items-center gap-1.5 text-xs text-slate-400">
              <span>Trace:</span>
              <select
                value={activeTraceId}
                onChange={(e) => setActiveTraceId(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              >
                {traces.map((t) => (
                  <option key={t.trace_id} value={t.trace_id}>
                    {t.trace_id} ({t.total_events} ev)
                  </option>
                ))}
              </select>
            </label>

            <label className="flex items-center gap-1.5 text-xs text-slate-400">
              <span>Compare vs:</span>
              <select
                value={compareWithId}
                onChange={(e) => setCompareWithId(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              >
                <option value="">None</option>
                {traces
                  .filter((t) => t.trace_id !== activeTraceId)
                  .map((t) => (
                    <option key={t.trace_id} value={t.trace_id}>
                      {t.trace_id}
                    </option>
                  ))}
              </select>
            </label>

            <input
              ref={fileInputRef}
              type="file"
              accept=".kev,.txt"
              onChange={(e) => void handleFileUpload(e)}
              className="hidden"
            />
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-emerald-500/60 hover:bg-slate-800 disabled:opacity-50"
            >
              <FileUp className="h-3.5 w-3.5 text-emerald-400" />
              {uploading ? 'Decoding...' : 'Upload .kev / .txt'}
            </button>

            <button
              type="button"
              disabled={!qemuAvailable || capturingQemu}
              title={
                qemuAvailable
                  ? 'Compile QNX 8.0 workload, boot QEMU, and capture live .kev traces'
                  : 'Available when running locally on Windows with QNX SDP 8.0 + Docker'
              }
              onClick={() => void handleQemuCapture()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-200 transition hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Play className="h-3.5 w-3.5 text-cyan-400" />
              {capturingQemu ? 'Capturing QNX 8.0...' : 'Capture QNX QEMU'}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {error && (
          <div className="flex items-center justify-between rounded-xl border border-red-500/40 bg-red-500/10 p-4 text-xs text-red-200">
            <span>{error}</span>
            <button
              type="button"
              onClick={() => void loadInitial()}
              className="rounded-lg bg-red-500/20 px-3 py-1 font-medium hover:bg-red-500/30"
            >
              Retry
            </button>
          </div>
        )}

        {/* Before / After Comparison Strip */}
        {comparison && (
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-cyan-500/30 bg-gradient-to-r from-cyan-950/50 via-slate-900 to-emerald-950/40 p-4">
            <div className="flex items-center gap-2.5">
              <ArrowRightLeft className="h-4 w-4 text-cyan-400" />
              <div className="text-xs">
                <span className="font-semibold text-white">
                  Before/After Delta:{' '}
                </span>
                <span className="font-mono text-amber-300">
                  {comparison.baseline_name}
                </span>{' '}
                →{' '}
                <span className="font-mono text-emerald-300">
                  {comparison.candidate_name}
                </span>
              </div>
            </div>
            <div className="flex flex-wrap gap-3 text-xs">
              <span className="rounded-lg border border-slate-700 bg-slate-900/90 px-2.5 py-1">
                Dispatch Max:{' '}
                <b className="text-amber-300">
                  {fmtUs(comparison.baseline_dispatch_max_us)}
                </b>{' '}
                →{' '}
                <b className="text-emerald-300">
                  {fmtUs(comparison.candidate_dispatch_max_us)}
                </b>
              </span>
              <span className="rounded-lg border border-slate-700 bg-slate-900/90 px-2.5 py-1">
                Mutex Max:{' '}
                <b className="text-amber-300">
                  {fmtUs(comparison.baseline_mutex_max_us)}
                </b>{' '}
                →{' '}
                <b className="text-emerald-300">
                  {fmtUs(comparison.candidate_mutex_max_us)}
                </b>{' '}
                ({comparison.mutex_reduction_pct}% drop)
              </span>
              <span className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-emerald-200">
                User Spike Reduction: <b>{comparison.spike_reduction_pct}%</b>
              </span>
            </div>
          </div>
        )}

        {loading && !report ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[1, 2, 3, 4].map((i) => (
              <div
                key={i}
                className="h-28 animate-pulse rounded-2xl border border-slate-800 bg-slate-900/60"
              />
            ))}
          </div>
        ) : (
          report && (
            <>
              {/* 4 KPI Summary Cards */}
              <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>Dispatch Jitter (p99 / max)</span>
                    <Timer className="h-4 w-4 text-amber-400" />
                  </div>
                  <div className="mt-2 text-2xl font-bold text-white">
                    {fmtUs(report.summary.dispatch_p99_us)}
                  </div>
                  <div className="mt-1 text-xs text-slate-400">
                    p50 <span className="font-mono text-emerald-300">{fmtUs(report.summary.dispatch_p50_us)}</span> · max{' '}
                    <span className="font-mono text-amber-300">{fmtUs(report.summary.dispatch_max_us)}</span>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>Mutex Contention (THMUTEX)</span>
                    <ShieldAlert className="h-4 w-4 text-red-400" />
                  </div>
                  <div className="mt-2 text-2xl font-bold text-white">
                    {fmtUs(report.summary.mutex_max_us)}
                  </div>
                  <div className="mt-1 text-xs text-slate-400">
                    Total mutex blocks:{' '}
                    <span className="font-mono text-red-300">
                      {report.summary.total_mutex_blocks}
                    </span>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>Neutrino IPC (MsgSend → Reply)</span>
                    <Layers className="h-4 w-4 text-cyan-400" />
                  </div>
                  <div className="mt-2 text-2xl font-bold text-white">
                    {fmtUs(report.summary.ipc_avg_us)}
                  </div>
                  <div className="mt-1 text-xs text-slate-400">
                    {report.summary.total_ipc_calls} calls · max{' '}
                    <span className="font-mono text-cyan-300">
                      {fmtUs(report.summary.ipc_max_us)}
                    </span>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>Inversions &amp; Kernel Events</span>
                    <Cpu className="h-4 w-4 text-emerald-400" />
                  </div>
                  <div className="mt-2 text-2xl font-bold text-white">
                    {report.summary.inversion_count}{' '}
                    <span className="text-sm font-normal text-slate-400">
                      findings
                    </span>
                  </div>
                  <div className="mt-1 text-xs text-slate-400">
                    {report.metadata.total_events.toLocaleString()} events ·{' '}
                    {report.metadata.cpu_count} CPUs ·{' '}
                    {(report.metadata.cycles_per_sec / 1e6).toFixed(1)} MHz
                  </div>
                </div>
              </section>

              {/* Main Kernel Timeline Flamegraph */}
              <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 shadow-xl">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-white">
                      Kernel Thread Execution &amp; Block Timeline (Microsecond Zoom)
                    </h2>
                    <p className="text-xs text-slate-400">
                      Drag slider or scroll mouse wheel to zoom from milliseconds down to microseconds ·{' '}
                      <span className="font-mono text-slate-300">
                        {report.metadata.tracelogger_args || report.metadata.trace_name}
                      </span>
                    </p>
                  </div>
                  <span className="rounded-md bg-slate-800 px-2.5 py-1 font-mono text-[11px] text-slate-300">
                    Duration: {(report.metadata.duration_us / 1000).toFixed(1)} ms
                  </span>
                </div>
                <TimelineChart spans={report.timeline_spans} />
              </section>

              {/* Charts Row: Histogram + IPC Latency */}
              <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
                  <h2 className="mb-1 text-sm font-semibold text-white">
                    Scheduling &amp; Mutex Wait Distribution
                  </h2>
                  <p className="mb-2 text-xs text-slate-400">
                    Highlights tail-latency outliers (&gt; 1 ms red bars)
                  </p>
                  <HistogramChart buckets={report.latency_histogram} />
                </div>

                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
                  <h2 className="mb-1 text-sm font-semibold text-white">
                    QNX Neutrino MsgSend → MsgReply Round-Trip Trend
                  </h2>
                  <p className="mb-2 text-xs text-slate-400">
                    Synchronous IPC round-trip latency across traced message calls
                  </p>
                  <IpcChart samples={report.ipc_samples} />
                </div>
              </section>

              {/* Findings + AI Copilot */}
              <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                {/* Priority Inversion Findings */}
                <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-6">
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-white">
                      Detected Priority Inversions &amp; Contention Stalls
                    </h2>
                    <span className="rounded-full bg-red-500/15 px-2.5 py-0.5 text-xs font-medium text-red-300">
                      Top {Math.min(8, report.inversions.length)} of{' '}
                      {report.inversions.length}
                    </span>
                  </div>

                  <div className="max-h-[460px] space-y-3 overflow-y-auto pr-1">
                    {report.inversions.length === 0 ? (
                      <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-xs text-emerald-200">
                        <CheckCircle2 className="h-4 w-4" />
                        No priority inversions or stalls above threshold!
                      </div>
                    ) : (
                      report.inversions.slice(0, 8).map((f, idx) => (
                        <div
                          key={`${f.victim_pid}-${f.victim_tid}-${idx}`}
                          className={`rounded-xl border p-3 text-xs ${
                            f.severity === 'critical'
                              ? 'border-red-500/35 bg-red-950/20'
                              : 'border-amber-500/30 bg-amber-950/15'
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 font-semibold text-white">
                              <AlertTriangle
                                className={`h-3.5 w-3.5 ${
                                  f.severity === 'critical'
                                    ? 'text-red-400'
                                    : 'text-amber-400'
                                }`}
                              />
                              <span className="font-mono">{f.victim_label}</span>
                            </span>
                            <span className="rounded bg-slate-900 px-2 py-0.5 font-mono text-[11px] font-semibold text-red-300">
                              Stall: {fmtUs(f.stall_duration_us)}
                            </span>
                          </div>
                          <p className="mt-1.5 text-slate-300">{f.evidence}</p>
                          {(f.holder_label || f.preemptor_label) && (
                            <div className="mt-1.5 flex flex-wrap gap-2 text-[11px] text-slate-400">
                              {f.holder_label && (
                                <span className="rounded bg-slate-900/90 px-1.5 py-0.5 font-mono">
                                  Holder: {f.holder_label}
                                </span>
                              )}
                              {f.preemptor_label && (
                                <span className="rounded bg-slate-900/90 px-1.5 py-0.5 font-mono">
                                  Preemptor: {f.preemptor_label}
                                </span>
                              )}
                            </div>
                          )}
                          <p className="mt-2 rounded-lg bg-slate-950/70 px-2.5 py-1.5 text-[11px] text-emerald-300">
                            <b>Fix:</b> {f.recommendation}
                          </p>
                        </div>
                      ))
                    )}
                  </div>
                </div>

                {/* AI Copilot Panel */}
                <div className="lg:col-span-6">
                  <CopilotPanel
                    traceId={activeTraceId}
                    compareWith={
                      compareWithId && compareWithId !== activeTraceId
                        ? compareWithId
                        : null
                    }
                    ollamaOnline={Boolean(health?.ollama.reachable)}
                    modelName={health?.configured_model ?? 'qwen2.5-coder:3b'}
                  />
                </div>
              </section>

              {/* Per-Thread Telemetry Table */}
              <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-white">
                      Per-Thread Scheduling &amp; IPC Breakdown
                    </h2>
                    <p className="text-xs text-slate-400">
                      Correlated from QNX 8.0 <code className="text-emerald-300">PROCTHREAD_NAME</code> +{' '}
                      <code className="text-emerald-300">pidin</code> priorities
                    </p>
                  </div>
                  <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={showKernelThreads}
                      onChange={(e) => setShowKernelThreads(e.target.checked)}
                      className="rounded border-slate-700 bg-slate-900 text-emerald-500"
                    />
                    Show procnto kernel threads (PID 1)
                  </label>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-2 pr-4">Thread (PID:TID)</th>
                        <th className="py-2 pr-4">Prio</th>
                        <th className="py-2 pr-4 text-right">CPU Time</th>
                        <th className="py-2 pr-4 text-right">Ready p99</th>
                        <th className="py-2 pr-4 text-right">Ready Max</th>
                        <th className="py-2 pr-4 text-right">Mutex Blocks</th>
                        <th className="py-2 pr-4 text-right">Mutex Max</th>
                        <th className="py-2 text-right">Reply Max</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60 font-mono">
                      {visibleThreads.slice(0, 20).map((t) => (
                        <tr
                          key={`${t.pid}-${t.tid}`}
                          className="hover:bg-slate-800/40"
                        >
                          <td className="py-2 pr-4 font-sans text-slate-200">
                            <span className="font-mono text-emerald-300">
                              {t.thread_name || `tid:${t.tid}`}
                            </span>{' '}
                            <span className="text-slate-500">
                              ({t.process_name.split('/').pop()} {t.pid}:{t.tid})
                            </span>
                          </td>
                          <td className="py-2 pr-4 text-slate-300">
                            {t.priority ?? '—'}
                          </td>
                          <td className="py-2 pr-4 text-right text-slate-200">
                            {fmtUs(t.running_us)}
                          </td>
                          <td className="py-2 pr-4 text-right text-amber-300">
                            {fmtUs(t.ready_wait_p99_us)}
                          </td>
                          <td className="py-2 pr-4 text-right text-amber-200">
                            {fmtUs(t.ready_wait_max_us)}
                          </td>
                          <td className="py-2 pr-4 text-right text-slate-300">
                            {t.mutex_wait_count}
                          </td>
                          <td
                            className={`py-2 pr-4 text-right ${
                              t.mutex_wait_max_us > 1000
                                ? 'font-semibold text-red-400'
                                : 'text-slate-300'
                            }`}
                          >
                            {fmtUs(t.mutex_wait_max_us)}
                          </td>
                          <td className="py-2 text-right text-cyan-300">
                            {fmtUs(t.reply_wait_max_us)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )
        )}
      </main>

      {showMcpModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
          onClick={() => setShowMcpModal(false)}
        >
          <div
            className="w-full max-w-xl rounded-2xl border border-slate-700 bg-slate-900 p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Connect External IDEs via QNX-Lens MCP
                </h3>
                <p className="text-xs text-slate-400">
                  Read-only Model Context Protocol gateway for Antigravity, VS Code, Cursor &amp; Claude
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowMcpModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-3 text-xs text-slate-300">
              <p>
                <b>HTTP Streamable Endpoint:</b>{' '}
                <code className="rounded bg-slate-950 px-1.5 py-0.5 text-cyan-300">
                  http://127.0.0.1:8000/mcp
                </code>
              </p>
              <div>
                <p className="mb-1.5 font-medium text-slate-200">
                  Stdio MCP Client Config (Antigravity / VS Code / Cursor):
                </p>
                <pre className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-emerald-300">
{`{
  "mcpServers": {
    "qnx-lens": {
      "command": "python",
      "args": ["-m", "qnx_lens.mcp_server"],
      "cwd": "./backend"
    }
  }
}`}
                </pre>
              </div>
              <p className="text-slate-400">
                <b>Offline Mode:</b> Pre-captured QNX 8.0 traces in{' '}
                <code className="text-slate-200">sample-traces/</code> work out-of-the-box
                without QNX SDP installed. See{' '}
                <code className="text-emerald-300">codelab/README.md</code> for the full step-by-step guide.
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
