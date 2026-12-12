import type {
  CopilotResponse,
  HealthResponse,
  TraceAnalysisReport,
  TraceComparison,
  TraceListItem,
} from '../types/qnx';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, init);
  if (!res.ok) {
    const body = await res.text();
    throw new Error(body || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health');
}

export function fetchTraces(): Promise<{ traces: TraceListItem[] }> {
  return requestJson<{ traces: TraceListItem[] }>('/api/traces');
}

export function fetchTraceReport(traceId: string): Promise<TraceAnalysisReport> {
  return requestJson<TraceAnalysisReport>(`/api/traces/${encodeURIComponent(traceId)}`);
}

export function fetchComparison(
  baseline: string,
  candidate: string
): Promise<TraceComparison> {
  const q = new URLSearchParams({ baseline, candidate });
  return requestJson<TraceComparison>(`/api/compare?${q.toString()}`);
}

export async function uploadTraceFile(
  file: File
): Promise<{ trace_id: string }> {
  const form = new FormData();
  form.append('file', file);
  return requestJson<{ trace_id: string }>('/api/traces/upload', {
    method: 'POST',
    body: form,
  });
}

export function askCopilot(params: {
  question: string;
  trace_id: string;
  compare_with?: string | null;
}): Promise<CopilotResponse> {
  return requestJson<CopilotResponse>('/api/copilot/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
}

export function fetchQemuStatus(): Promise<{ available: boolean; qnx_sdp_dir: string }> {
  return requestJson<{ available: boolean; qnx_sdp_dir: string }>('/api/qemu/status');
}

export function triggerQemuCapture(): Promise<{ status: string; traces: string[] }> {
  return requestJson<{ status: string; traces: string[] }>('/api/qemu/capture', {
    method: 'POST',
  });
}
