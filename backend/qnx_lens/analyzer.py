"""Deterministic QNX 8.0 kernel trace analyzer: jitter, IPC chains & priority inversions."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

from .models import (
    IpcTransaction,
    JitterSummary,
    PriorityInversionFinding,
    ThreadInfo,
    TimelineSpan,
    TraceAnalysisReport,
    TraceComparison,
    UserMarker,
)
from .trace_parser import ParsedTraceStream, parse_traceprinter_file

SPIKE_KV_RE = re.compile(r"cycle=(\d+)\s+latency_us=(\d+)")

TRACKED_STATES = {
    "THRUNNING",
    "THREADY",
    "THMUTEX",
    "THREPLY",
    "THNANOSLEEP",
    "THRECEIVE",
    "THSEM",
    "THSEND",
}


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 3)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 3)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 3)


def _make_thread_label(
    pid: int,
    tid: int,
    proc_names: dict[int, str],
    thread_names: dict[tuple[int, int], str],
) -> str:
    pname = proc_names.get(pid, f"pid{pid}").rsplit("/", 1)[-1]
    tname = thread_names.get((pid, tid), f"tid{tid}")
    return f"{pname}/{tname} ({pid}:{tid})"


def analyze_trace_stream(
    stream: ParsedTraceStream,
    max_timeline_spans: int = 1200,
    inversion_threshold_us: float = 1000.0,
) -> TraceAnalysisReport:
    """Compute scheduling jitter, IPC latencies, timeline spans, and priority inversions."""
    proc_names = stream.process_names
    thread_names = stream.thread_names
    thread_prios = stream.thread_priorities

    # Track per-thread metrics
    event_counts: dict[tuple[int, int], int] = defaultdict(int)
    running_us: dict[tuple[int, int], float] = defaultdict(float)
    ready_waits: dict[tuple[int, int], list[float]] = defaultdict(list)
    mutex_waits: dict[tuple[int, int], list[float]] = defaultdict(list)
    reply_waits: dict[tuple[int, int], list[float]] = defaultdict(list)

    # Current state per (pid, tid) -> (state, start_us, cpu)
    current_state: dict[tuple[int, int], tuple[str, float, int]] = {}
    all_spans: list[TimelineSpan] = []
    running_spans_by_cpu: dict[int, list[TimelineSpan]] = defaultdict(list)
    mutex_blocks: list[tuple[tuple[int, int], float, float, int]] = []
    long_ready_waits: list[tuple[tuple[int, int], float, float, int]] = []

    # IPC tracking: rcvid -> (sender_pid, sender_tid, start_us)
    pending_ipc_by_pid_rcvid: dict[tuple[int, str], tuple[int, int, float]] = {}
    # Also track last SND_MESSAGE per sender pid
    last_snd_event: dict[int, tuple[str, float]] = {}
    ipc_transactions: list[IpcTransaction] = []

    user_markers: list[UserMarker] = []
    spike_latencies_us: list[float] = []
    mutex_unlock_events: list[tuple[float, int, str]] = []  # (ts_us, pid, sync_p)

    # Track which thread last emitted low_logger_mutex_enter / mutex unlock on each CPU
    recent_mutex_holder: tuple[int, int, float] | None = None

    for ev in stream.events:
        if ev.event_class == "USREVENT":
            msg = ev.user_str or ev.raw_tail
            cycle_val = None
            lat_val = None
            sm = SPIKE_KV_RE.search(msg)
            if sm:
                cycle_val = int(sm.group(1))
                lat_val = float(sm.group(2))
                spike_latencies_us.append(lat_val)

            user_markers.append(
                UserMarker(
                    timestamp_us=ev.timestamp_us,
                    cpu=ev.cpu,
                    event_code=ev.event_code or 0,
                    message=msg,
                    cycle=cycle_val,
                    reported_latency_us=lat_val,
                )
            )
            continue

        if ev.event_class == "KER_CALL" and ev.event_name.startswith("SYNC_MUTEX_UNLOCK"):
            if ev.sync_p:
                mutex_unlock_events.append((ev.timestamp_us, ev.pid or 0, ev.sync_p))
            continue

        # IPC message passing correlation
        if ev.event_class == "COMM":
            if ev.event_name == "SND_MESSAGE" and ev.pid is not None and ev.rcvid:
                last_snd_event[ev.pid] = (ev.rcvid, ev.timestamp_us)
            elif ev.event_name == "REC_MESSAGE" and ev.pid is not None and ev.rcvid:
                # Server pid received message
                pass
            elif ev.event_name == "REPLY_MESSAGE" and ev.pid is not None and ev.tid is not None:
                key = (ev.pid, f"0x{ev.tid:08x}")
                # Fallback: match any pending IPC for this target pid/tid
                matched_key = None
                for k, v in list(pending_ipc_by_pid_rcvid.items()):
                    if v[0] == ev.pid and v[1] == ev.tid:
                        matched_key = k
                        break
                if matched_key is not None:
                    spid, stid, start_us = pending_ipc_by_pid_rcvid.pop(matched_key)
                    rt = round(max(0.0, ev.timestamp_us - start_us), 3)
                    ipc_transactions.append(
                        IpcTransaction(
                            sender_pid=spid,
                            sender_tid=stid,
                            sender_label=_make_thread_label(spid, stid, proc_names, thread_names),
                            rcvid=matched_key[1],
                            start_us=start_us,
                            end_us=ev.timestamp_us,
                            roundtrip_us=rt,
                        )
                    )
                _ = key
            continue

        if ev.event_class != "THREAD" or ev.pid is None or ev.tid is None:
            continue

        key = (ev.pid, ev.tid)
        event_counts[key] += 1
        new_state = ev.event_name

        # Pair SND_MESSAGE with THREPLY for sender thread
        if new_state == "THREPLY" and ev.pid in last_snd_event:
            rcvid, snd_ts = last_snd_event.pop(ev.pid)
            pending_ipc_by_pid_rcvid[(ev.pid, rcvid)] = (ev.pid, ev.tid, snd_ts)

        prev = current_state.get(key)
        if prev is not None:
            prev_state, start_us, prev_cpu = prev
            dur_us = round(max(0.0, ev.timestamp_us - start_us), 3)

            if prev_state in TRACKED_STATES and dur_us > 0.0:
                span = TimelineSpan(
                    pid=ev.pid,
                    tid=ev.tid,
                    thread_label=_make_thread_label(ev.pid, ev.tid, proc_names, thread_names),
                    cpu=prev_cpu,
                    state=prev_state,
                    start_us=start_us,
                    end_us=ev.timestamp_us,
                    duration_us=dur_us,
                )
                all_spans.append(span)
                if prev_state == "THRUNNING":
                    running_us[key] += dur_us
                    running_spans_by_cpu[prev_cpu].append(span)
                    if thread_names.get(key) == "low_logger":
                        recent_mutex_holder = (ev.pid, ev.tid, ev.timestamp_us)

            if prev_state == "THREADY" and new_state == "THRUNNING":
                ready_waits[key].append(dur_us)
                pname = proc_names.get(ev.pid, "").rsplit("/", 1)[-1]
                is_infra = ev.pid == 1 or pname in {"tracelogger", "ksh", "slogger2", "pidin"}
                if dur_us >= inversion_threshold_us and not is_infra:
                    long_ready_waits.append((key, start_us, ev.timestamp_us, prev_cpu))
            elif prev_state == "THMUTEX" and new_state in {"THREADY", "THRUNNING"}:
                mutex_waits[key].append(dur_us)
                if dur_us >= inversion_threshold_us:
                    mutex_blocks.append((key, start_us, ev.timestamp_us, prev_cpu))
            elif prev_state == "THREPLY" and new_state in {"THREADY", "THRUNNING"}:
                reply_waits[key].append(dur_us)

        if new_state in TRACKED_STATES:
            current_state[key] = (new_state, ev.timestamp_us, ev.cpu)
        elif new_state in {"THDESTROY", "THDEAD"}:
            current_state.pop(key, None)

    # Detect Priority Inversions & CPU Contention Spikes
    inversions: list[PriorityInversionFinding] = []
    seen_windows: set[tuple[int, int, int]] = set()

    def find_overlapping_runners(cpu: int, start_us: float, end_us: float, victim: tuple[int, int]) -> list[tuple[str, float]]:
        totals: dict[str, float] = defaultdict(float)
        for sp in running_spans_by_cpu.get(cpu, []):
            if sp.end_us <= start_us or sp.start_us >= end_us:
                continue
            if (sp.pid, sp.tid) == victim or sp.pid == 1:
                continue
            overlap = min(sp.end_us, end_us) - max(sp.start_us, start_us)
            if overlap > 0:
                totals[sp.thread_label] += overlap
        return sorted(totals.items(), key=lambda x: x[1], reverse=True)

    for victim, b_start, b_end, cpu in mutex_blocks:
        stall_us = round(b_end - b_start, 3)
        runners = find_overlapping_runners(cpu, b_start, b_end, victim)
        victim_label = _make_thread_label(victim[0], victim[1], proc_names, thread_names)

        preemptor_label = runners[0][0] if runners else None
        holder_label = None
        for r_label, _ in runners:
            if "low" in r_label or "logger" in r_label:
                holder_label = r_label
            elif preemptor_label is None:
                preemptor_label = r_label
        if holder_label is None and len(runners) > 1:
            holder_label = runners[1][0]
        if holder_label is None and recent_mutex_holder is not None:
            holder_label = _make_thread_label(
                recent_mutex_holder[0], recent_mutex_holder[1], proc_names, thread_names
            )

        preempt_detail = (
            f"CPU {cpu} occupied by {preemptor_label} ({runners[0][1]:.1f} us)"
            if runners
            else f"blocked on mutex on CPU {cpu}"
        )
        inversions.append(
            PriorityInversionFinding(
                severity="critical" if stall_us >= 2000.0 else "warning",
                victim_label=victim_label,
                victim_pid=victim[0],
                victim_tid=victim[1],
                holder_label=holder_label,
                preemptor_label=preemptor_label,
                start_us=b_start,
                end_us=b_end,
                stall_duration_us=stall_us,
                cpu=cpu,
                evidence=(
                    f"{victim_label} entered THMUTEX for {stall_us:.1f} us; {preempt_detail}."
                ),
                recommendation=(
                    "Initialize shared pthread_mutex_t with PTHREAD_PRIO_INHERIT "
                    "(pthread_mutexattr_setprotocol) or decouple low-priority logging via lock-free ring buffer."
                ),
            )
        )
        seen_windows.add((victim[0], victim[1], int(b_start // 100)))

    for victim, r_start, r_end, cpu in long_ready_waits:
        if (victim[0], victim[1], int(r_start // 100)) in seen_windows:
            continue
        stall_us = round(r_end - r_start, 3)
        runners = find_overlapping_runners(cpu, r_start, r_end, victim)
        if not runners:
            continue
        victim_label = _make_thread_label(victim[0], victim[1], proc_names, thread_names)
        preemptor_label, preempt_us = runners[0]
        inversions.append(
            PriorityInversionFinding(
                severity="warning",
                victim_label=victim_label,
                victim_pid=victim[0],
                victim_tid=victim[1],
                holder_label=None,
                preemptor_label=preemptor_label,
                start_us=r_start,
                end_us=r_end,
                stall_duration_us=stall_us,
                cpu=cpu,
                evidence=(
                    f"{victim_label} waited in THREADY for {stall_us:.1f} us while "
                    f"{preemptor_label} ran for {preempt_us:.1f} us on CPU {cpu}."
                ),
                recommendation=(
                    "Raise critical thread priority above competing SCHED_FIFO tasks, "
                    "pin competing noise to a secondary core, or use sporadic scheduling."
                ),
            )
        )

    inversions.sort(key=lambda f: (0 if f.severity == "critical" else 1, -f.stall_duration_us))

    # Build ThreadInfo list
    all_keys = set(event_counts.keys()) | set(thread_names.keys())
    threads: list[ThreadInfo] = []
    all_ready_vals: list[float] = []
    all_mutex_vals: list[float] = []

    for pid, tid in sorted(all_keys):
        rw = sorted(ready_waits.get((pid, tid), []))
        mw = sorted(mutex_waits.get((pid, tid), []))
        pw = sorted(reply_waits.get((pid, tid), []))
        if pid != 1:
            all_ready_vals.extend(rw)
            all_mutex_vals.extend(mw)

        threads.append(
            ThreadInfo(
                pid=pid,
                tid=tid,
                process_name=proc_names.get(pid, f"pid:{pid}"),
                thread_name=thread_names.get((pid, tid), f"tid:{tid}"),
                priority=thread_prios.get((pid, tid)),
                event_count=event_counts.get((pid, tid), 0),
                running_us=round(running_us.get((pid, tid), 0.0), 3),
                ready_wait_count=len(rw),
                ready_wait_avg_us=round(sum(rw) / len(rw), 3) if rw else 0.0,
                ready_wait_p95_us=_percentile(rw, 95),
                ready_wait_p99_us=_percentile(rw, 99),
                ready_wait_max_us=round(max(rw), 3) if rw else 0.0,
                mutex_wait_count=len(mw),
                mutex_wait_total_us=round(sum(mw), 3),
                mutex_wait_max_us=round(max(mw), 3) if mw else 0.0,
                reply_wait_count=len(pw),
                reply_wait_avg_us=round(sum(pw) / len(pw), 3) if pw else 0.0,
                reply_wait_max_us=round(max(pw), 3) if pw else 0.0,
            )
        )

    all_ready_vals.sort()
    all_mutex_vals.sort()
    ipc_rts = [t.roundtrip_us for t in ipc_transactions]

    summary = JitterSummary(
        total_dispatch_waits=len(all_ready_vals),
        dispatch_p50_us=_percentile(all_ready_vals, 50),
        dispatch_p95_us=_percentile(all_ready_vals, 95),
        dispatch_p99_us=_percentile(all_ready_vals, 99),
        dispatch_max_us=round(max(all_ready_vals), 3) if all_ready_vals else 0.0,
        total_mutex_blocks=len(all_mutex_vals),
        mutex_max_us=round(max(all_mutex_vals), 3) if all_mutex_vals else 0.0,
        total_ipc_calls=len(ipc_transactions),
        ipc_avg_us=round(sum(ipc_rts) / len(ipc_rts), 3) if ipc_rts else 0.0,
        ipc_max_us=round(max(ipc_rts), 3) if ipc_rts else 0.0,
        user_jitter_spikes=len(spike_latencies_us),
        user_spike_max_us=round(max(spike_latencies_us), 3) if spike_latencies_us else 0.0,
        inversion_count=len(inversions),
    )

    # Latency histogram buckets (us) for ECharts distribution
    bucket_defs = [
        ("0-50 us", 0.0, 50.0),
        ("50-250 us", 50.0, 250.0),
        ("250-1000 us", 250.0, 1000.0),
        ("1-5 ms", 1000.0, 5000.0),
        ("5+ ms", 5000.0, float("inf")),
    ]
    combined_waits = all_ready_vals + all_mutex_vals
    histogram = []
    for label, lo, hi in bucket_defs:
        cnt = sum(1 for v in combined_waits if lo <= v < hi)
        histogram.append({"bucket": label, "count": cnt})

    # Prioritize interesting non-idle spans for timeline visualization
    non_idle_spans = [s for s in all_spans if s.pid != 1]
    selected_spans = non_idle_spans[:max_timeline_spans] if non_idle_spans else all_spans[:max_timeline_spans]

    return TraceAnalysisReport(
        metadata=stream.metadata,
        summary=summary,
        threads=threads,
        inversions=inversions[:50],
        ipc_samples=ipc_transactions[:200],
        user_markers=user_markers[:200],
        timeline_spans=selected_spans,
        latency_histogram=histogram,
    )


def analyze_trace_file(trace_txt_path: Path, pidin_path: Path | None = None) -> TraceAnalysisReport:
    """Convenience entrypoint: parse and analyze a `.kev.txt` file on disk."""
    stream = parse_traceprinter_file(trace_txt_path, pidin_path=pidin_path)
    return analyze_trace_stream(stream)


def compare_reports(baseline: TraceAnalysisReport, candidate: TraceAnalysisReport) -> TraceComparison:
    """Quantify latency/inversion improvements between two QNX traces (e.g., inversion vs fixed)."""
    def pct_reduction(before: float, after: float) -> float:
        if before <= 0.0:
            return 0.0
        return round(((before - after) / before) * 100.0, 2)

    return TraceComparison(
        baseline_name=baseline.metadata.trace_name,
        candidate_name=candidate.metadata.trace_name,
        baseline_dispatch_max_us=baseline.summary.dispatch_max_us,
        candidate_dispatch_max_us=candidate.summary.dispatch_max_us,
        baseline_mutex_max_us=baseline.summary.mutex_max_us,
        candidate_mutex_max_us=candidate.summary.mutex_max_us,
        baseline_spike_max_us=baseline.summary.user_spike_max_us,
        candidate_spike_max_us=candidate.summary.user_spike_max_us,
        baseline_inversions=baseline.summary.inversion_count,
        candidate_inversions=candidate.summary.inversion_count,
        spike_reduction_pct=pct_reduction(
            baseline.summary.user_spike_max_us, candidate.summary.user_spike_max_us
        ),
        mutex_reduction_pct=pct_reduction(
            baseline.summary.mutex_max_us, candidate.summary.mutex_max_us
        ),
    )
