"""Parser for QNX SDP 8.0 `traceprinter` (.kev.txt) output and `pidin` snapshots."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .models import TraceMetadata

HEADER_KV_RE = re.compile(r"^\s*(TRACE_[A-Z0-9_]+)::\s*(.*?)\s*$")
EVENT_HEAD_RE = re.compile(
    r"^t:0x([0-9a-fA-F]+)\s+CPU:(\d+)\s+([A-Z0-9_]+)\s+:([^\s]+)\s*(.*)$"
)
KV_INT_RE = re.compile(r"\b(pid|tid|ppid):(\d+)\b")
KV_HEX_RE = re.compile(r"\b(msb|lsb\(offset\)|rcvid|coid|sync_p):0x([0-9a-fA-F]+)\b")
STR_FIELD_RE = re.compile(r'STR:"([^"]*)"')
NAME_FIELD_RE = re.compile(r"^\s*name:(.+?)\s*$")
PIDIN_LINE_RE = re.compile(
    r"^\s*(\d+)\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(.*?)\s*$"
)


@dataclass(slots=True)
class RawTraceEvent:
    timestamp_cycles: int
    timestamp_us: float
    cpu: int
    event_class: str
    event_name: str
    pid: int | None = None
    tid: int | None = None
    ppid: int | None = None
    name: str | None = None
    rcvid: str | None = None
    sync_p: str | None = None
    user_str: str | None = None
    event_code: int | None = None
    raw_tail: str = ""


@dataclass(slots=True)
class ParsedTraceStream:
    metadata: TraceMetadata
    events: list[RawTraceEvent] = field(default_factory=list)
    process_names: dict[int, str] = field(default_factory=dict)
    thread_names: dict[tuple[int, int], str] = field(default_factory=dict)
    thread_priorities: dict[tuple[int, int], str] = field(default_factory=dict)


def parse_pidin_snapshot(pidin_path: Path | None) -> tuple[dict[int, str], dict[tuple[int, int], str], dict[tuple[int, int], str]]:
    """Parse `pidin -F '%a %b %p %J %N %h'` output into process/thread maps."""
    proc_names: dict[int, str] = {}
    thread_names: dict[tuple[int, int], str] = {}
    thread_prios: dict[tuple[int, int], str] = {}

    if pidin_path is None or not pidin_path.exists():
        return proc_names, thread_names, thread_prios

    for line in pidin_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = PIDIN_LINE_RE.match(line)
        if not m:
            continue
        pid = int(m.group(1))
        tid = int(m.group(2))
        prio = m.group(3)
        pname = m.group(5).strip()
        tname = m.group(6).strip()
        proc_names[pid] = pname
        thread_prios[(pid, tid)] = prio
        if tname and not tname.isdigit():
            thread_names[(pid, tid)] = tname

    return proc_names, thread_names, thread_prios


def _parse_event_block(
    head_line: str,
    cont_lines: list[str],
    current_msb: int,
    last_lsb: int | None,
) -> tuple[RawTraceEvent | None, int, int | None]:
    m = EVENT_HEAD_RE.match(head_line)
    if not m:
        return None, current_msb, last_lsb

    lsb = int(m.group(1), 16)
    cpu = int(m.group(2))
    event_class = m.group(3)
    event_name = m.group(4)
    inline_tail = m.group(5).strip()

    full_tail = " ".join([inline_tail, *(c.strip() for c in cont_lines)]).strip()

    # Update 64-bit cycle epoch on CONTROL:TIME events
    if event_class == "CONTROL" and event_name == "TIME":
        for km in KV_HEX_RE.finditer(full_tail):
            if km.group(1) == "msb":
                current_msb = int(km.group(2), 16)
            elif km.group(1) == "lsb(offset)":
                lsb = int(km.group(2), 16)
        last_lsb = lsb
    else:
        # Handle 32-bit wrap-around if a buffer wraps slightly before next CONTROL:TIME
        if last_lsb is not None and lsb < last_lsb and (last_lsb - lsb) > 0x80000000:
            current_msb += 1
        last_lsb = lsb

    cycles = (current_msb << 32) | lsb

    pid: int | None = None
    tid: int | None = None
    ppid: int | None = None
    for im in KV_INT_RE.finditer(full_tail):
        key, val = im.group(1), int(im.group(2))
        if key == "pid":
            pid = val
        elif key == "tid":
            tid = val
        elif key == "ppid":
            ppid = val

    rcvid: str | None = None
    sync_p: str | None = None
    for hm in KV_HEX_RE.finditer(full_tail):
        if hm.group(1) == "rcvid":
            rcvid = f"0x{hm.group(2)}"
        elif hm.group(1) == "sync_p":
            sync_p = f"0x{hm.group(2)}"

    name: str | None = None
    for line in [inline_tail, *cont_lines]:
        nm = NAME_FIELD_RE.match(line)
        if nm:
            name = nm.group(1).strip()
            break

    user_str: str | None = None
    sm = STR_FIELD_RE.search(full_tail)
    if sm:
        user_str = sm.group(1)

    event_code: int | None = None
    if event_class == "USREVENT" and event_name.startswith("EVENT:"):
        try:
            event_code = int(event_name.split(":", 1)[1])
        except ValueError:
            event_code = None

    ev = RawTraceEvent(
        timestamp_cycles=cycles,
        timestamp_us=0.0,
        cpu=cpu,
        event_class=event_class,
        event_name=event_name,
        pid=pid,
        tid=tid,
        ppid=ppid,
        name=name,
        rcvid=rcvid,
        sync_p=sync_p,
        user_str=user_str,
        event_code=event_code,
        raw_tail=full_tail,
    )
    return ev, current_msb, last_lsb


def parse_traceprinter_text(
    text: str,
    trace_name: str = "trace",
    pidin_path: Path | None = None,
) -> ParsedTraceStream:
    """Parse decoded `traceprinter` text into normalized microsecond-indexed events."""
    meta = TraceMetadata(trace_name=trace_name)
    proc_names, thread_names, thread_prios = parse_pidin_snapshot(pidin_path)

    events: list[RawTraceEvent] = []
    in_events = False
    current_head: str | None = None
    current_cont: list[str] = []
    current_msb = 0
    last_lsb: int | None = None

    def flush_block() -> None:
        nonlocal current_head, current_cont, current_msb, last_lsb
        if current_head is None:
            return
        ev, current_msb, last_lsb = _parse_event_block(
            current_head, current_cont, current_msb, last_lsb
        )
        if ev is not None:
            events.append(ev)
            if ev.event_class == "PROCESS":
                if ev.event_name == "PROCCREATE_NAME" and ev.pid is not None and ev.name:
                    proc_names[ev.pid] = ev.name
                elif (
                    ev.event_name == "PROCTHREAD_NAME"
                    and ev.pid is not None
                    and ev.tid is not None
                    and ev.name
                ):
                    thread_names[(ev.pid, ev.tid)] = ev.name
        current_head = None
        current_cont = []

    for raw_line in text.splitlines():
        if not in_events:
            hm = HEADER_KV_RE.match(raw_line)
            if hm:
                key, val = hm.group(1), hm.group(2)
                if key == "TRACE_DATE":
                    meta.trace_date = val
                elif key == "TRACE_CYCLES_PER_SEC":
                    try:
                        meta.cycles_per_sec = max(1, int(val))
                    except ValueError:
                        pass
                elif key == "TRACE_CPU_NUM":
                    try:
                        meta.cpu_count = max(1, int(val))
                    except ValueError:
                        pass
                elif key == "TRACE_SYSNAME":
                    meta.sysname = val
                elif key == "TRACE_SYS_RELEASE":
                    meta.sys_release = val
                elif key == "TRACE_MACHINE":
                    meta.machine = val
                elif key == "TRACE_TRACELOGGER_ARGS":
                    meta.tracelogger_args = val
                continue

            if "-- KERNEL EVENTS --" in raw_line:
                in_events = True
            continue

        if raw_line.startswith("t:0x"):
            flush_block()
            current_head = raw_line
            current_cont = []
        elif raw_line.strip():
            current_cont.append(raw_line)

    flush_block()

    # Sort chronologically across CPUs and normalize relative timestamp_us to 0.0
    if events:
        events.sort(key=lambda e: e.timestamp_cycles)
        base_cycles = events[0].timestamp_cycles
        scale_us = 1_000_000.0 / float(meta.cycles_per_sec)
        for ev in events:
            ev.timestamp_us = round((ev.timestamp_cycles - base_cycles) * scale_us, 3)
        meta.duration_us = events[-1].timestamp_us
    meta.total_events = len(events)

    return ParsedTraceStream(
        metadata=meta,
        events=events,
        process_names=proc_names,
        thread_names=thread_names,
        thread_priorities=thread_prios,
    )


def parse_traceprinter_file(
    trace_txt_path: Path,
    pidin_path: Path | None = None,
) -> ParsedTraceStream:
    """Load and parse a `.kev.txt` file produced by QNX `traceprinter`."""
    if pidin_path is None:
        candidate = trace_txt_path.parent / "pidin_snapshot.txt"
        if candidate.exists():
            pidin_path = candidate
    text = trace_txt_path.read_text(encoding="utf-8", errors="ignore")
    return parse_traceprinter_text(text, trace_name=trace_txt_path.name, pidin_path=pidin_path)
