"""Typed Pydantic v2 schemas for QNX 8.0 kernel trace analysis."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TraceMetadata(BaseModel):
    trace_name: str
    trace_date: str = ""
    cycles_per_sec: int = 254_000_000
    cpu_count: int = 1
    sysname: str = "QNX"
    sys_release: str = "8.0.0"
    machine: str = "x86pc"
    tracelogger_args: str = ""
    total_events: int = 0
    duration_us: float = 0.0


class ThreadInfo(BaseModel):
    pid: int
    tid: int
    process_name: str = "unknown"
    thread_name: str = ""
    priority: str | None = None
    event_count: int = 0
    running_us: float = 0.0
    ready_wait_count: int = 0
    ready_wait_avg_us: float = 0.0
    ready_wait_p95_us: float = 0.0
    ready_wait_p99_us: float = 0.0
    ready_wait_max_us: float = 0.0
    mutex_wait_count: int = 0
    mutex_wait_total_us: float = 0.0
    mutex_wait_max_us: float = 0.0
    reply_wait_count: int = 0
    reply_wait_avg_us: float = 0.0
    reply_wait_max_us: float = 0.0

    @property
    def label(self) -> str:
        tname = self.thread_name or f"tid:{self.tid}"
        pname = self.process_name.rsplit("/", 1)[-1]
        return f"{pname}/{tname} ({self.pid}:{self.tid})"


class TimelineSpan(BaseModel):
    pid: int
    tid: int
    thread_label: str
    cpu: int
    state: str
    start_us: float
    end_us: float
    duration_us: float


class IpcTransaction(BaseModel):
    sender_pid: int
    sender_tid: int
    sender_label: str
    server_pid: int | None = None
    server_tid: int | None = None
    server_label: str | None = None
    rcvid: str = ""
    start_us: float
    end_us: float
    roundtrip_us: float


class UserMarker(BaseModel):
    timestamp_us: float
    cpu: int
    event_code: int
    message: str
    cycle: int | None = None
    reported_latency_us: float | None = None


class PriorityInversionFinding(BaseModel):
    severity: str = Field(description="critical | warning | info")
    victim_label: str
    victim_pid: int
    victim_tid: int
    holder_label: str | None = None
    preemptor_label: str | None = None
    start_us: float
    end_us: float
    stall_duration_us: float
    cpu: int
    evidence: str
    recommendation: str


class JitterSummary(BaseModel):
    total_dispatch_waits: int = 0
    dispatch_p50_us: float = 0.0
    dispatch_p95_us: float = 0.0
    dispatch_p99_us: float = 0.0
    dispatch_max_us: float = 0.0
    total_mutex_blocks: int = 0
    mutex_max_us: float = 0.0
    total_ipc_calls: int = 0
    ipc_avg_us: float = 0.0
    ipc_max_us: float = 0.0
    user_jitter_spikes: int = 0
    user_spike_max_us: float = 0.0
    inversion_count: int = 0


class TraceAnalysisReport(BaseModel):
    metadata: TraceMetadata
    summary: JitterSummary
    threads: list[ThreadInfo] = Field(default_factory=list)
    inversions: list[PriorityInversionFinding] = Field(default_factory=list)
    ipc_samples: list[IpcTransaction] = Field(default_factory=list)
    user_markers: list[UserMarker] = Field(default_factory=list)
    timeline_spans: list[TimelineSpan] = Field(default_factory=list)
    latency_histogram: list[dict[str, float | int | str]] = Field(default_factory=list)


class TraceComparison(BaseModel):
    baseline_name: str
    candidate_name: str
    baseline_dispatch_max_us: float
    candidate_dispatch_max_us: float
    baseline_mutex_max_us: float
    candidate_mutex_max_us: float
    baseline_spike_max_us: float
    candidate_spike_max_us: float
    baseline_inversions: int
    candidate_inversions: int
    spike_reduction_pct: float
    mutex_reduction_pct: float
