export interface TraceMetadata {
  trace_name: string;
  trace_date: string;
  cycles_per_sec: number;
  cpu_count: number;
  sysname: string;
  sys_release: string;
  machine: string;
  tracelogger_args: string;
  total_events: number;
  duration_us: number;
}

export interface ThreadInfo {
  pid: number;
  tid: number;
  process_name: string;
  thread_name: string;
  priority: string | null;
  event_count: number;
  running_us: number;
  ready_wait_count: number;
  ready_wait_avg_us: number;
  ready_wait_p95_us: number;
  ready_wait_p99_us: number;
  ready_wait_max_us: number;
  mutex_wait_count: number;
  mutex_wait_total_us: number;
  mutex_wait_max_us: number;
  reply_wait_count: number;
  reply_wait_avg_us: number;
  reply_wait_max_us: number;
}

export interface TimelineSpan {
  pid: number;
  tid: number;
  thread_label: string;
  cpu: number;
  state: string;
  start_us: number;
  end_us: number;
  duration_us: number;
}

export interface IpcTransaction {
  sender_pid: number;
  sender_tid: number;
  sender_label: string;
  server_pid: number | null;
  server_tid: number | null;
  server_label: string | null;
  rcvid: string;
  start_us: number;
  end_us: number;
  roundtrip_us: number;
}

export interface UserMarker {
  timestamp_us: number;
  cpu: number;
  event_code: number;
  message: string;
  cycle: number | null;
  reported_latency_us: number | null;
}

export interface PriorityInversionFinding {
  severity: 'critical' | 'warning' | 'info' | string;
  victim_label: string;
  victim_pid: number;
  victim_tid: number;
  holder_label: string | null;
  preemptor_label: string | null;
  start_us: number;
  end_us: number;
  stall_duration_us: number;
  cpu: number;
  evidence: string;
  recommendation: string;
}

export interface JitterSummary {
  total_dispatch_waits: number;
  dispatch_p50_us: number;
  dispatch_p95_us: number;
  dispatch_p99_us: number;
  dispatch_max_us: number;
  total_mutex_blocks: number;
  mutex_max_us: number;
  total_ipc_calls: number;
  ipc_avg_us: number;
  ipc_max_us: number;
  user_jitter_spikes: number;
  user_spike_max_us: number;
  inversion_count: number;
}

export interface HistogramBucket {
  bucket: string;
  count: number;
}

export interface TraceAnalysisReport {
  metadata: TraceMetadata;
  summary: JitterSummary;
  threads: ThreadInfo[];
  inversions: PriorityInversionFinding[];
  ipc_samples: IpcTransaction[];
  user_markers: UserMarker[];
  timeline_spans: TimelineSpan[];
  latency_histogram: HistogramBucket[];
}

export interface TraceListItem {
  trace_id: string;
  trace_name: string;
  sysname: string;
  sys_release: string;
  cpu_count: number;
  total_events: number;
  duration_us: number;
  summary: JitterSummary;
}

export interface TraceComparison {
  baseline_name: string;
  candidate_name: string;
  baseline_dispatch_max_us: number;
  candidate_dispatch_max_us: number;
  baseline_mutex_max_us: number;
  candidate_mutex_max_us: number;
  baseline_spike_max_us: number;
  candidate_spike_max_us: number;
  baseline_inversions: number;
  candidate_inversions: number;
  spike_reduction_pct: number;
  mutex_reduction_pct: number;
}

export interface HealthResponse {
  status: string;
  version: string;
  traces: string[];
  configured_model: string;
  ollama: {
    reachable: boolean;
    url: string;
    models: string[];
    error?: string;
  };
}

export interface ToolCallTrace {
  tool: string;
  arguments: Record<string, unknown>;
  result_preview: string;
}

export interface CopilotResponse {
  answer: string;
  model: string;
  used_ollama: boolean;
  tools_called: ToolCallTrace[];
}
