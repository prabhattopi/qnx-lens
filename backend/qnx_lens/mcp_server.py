"""FastMCP server exposing read-only QNX 8.0 kernel trace inspection tools."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from .trace_store import TraceNotFoundError, get_trace_store

mcp = FastMCP(
    name="QNX-Lens Kernel Telemetry MCP",
    instructions=(
        "Read-only diagnostic gateway for QNX OS 8.0 kernel traces (.kev / traceprinter). "
        "Always cite exact microsecond latencies, PIDs, TIDs, and MsgSend/THMUTEX findings."
    ),
)


@mcp.tool()
def list_traces() -> dict[str, Any]:
    """List all available QNX 8.0 kernel traces loaded in QNX-Lens."""
    store = get_trace_store()
    items = []
    for tid in store.list_trace_ids():
        rep = store.get_report(tid)
        items.append(
            {
                "trace_id": tid,
                "sys_release": rep.metadata.sys_release,
                "total_events": rep.metadata.total_events,
                "duration_us": rep.metadata.duration_us,
                "inversions": rep.summary.inversion_count,
            }
        )
    return {"traces": items}


@mcp.tool()
def get_trace_summary(trace_id: str) -> dict[str, Any]:
    """Return kernel metadata, dispatch jitter percentiles, mutex blocks, and IPC stats for a trace."""
    store = get_trace_store()
    try:
        rep = store.get_report(trace_id)
    except TraceNotFoundError as exc:
        return {"error": str(exc), "available_traces": store.list_trace_ids()}
    return {
        "trace_id": trace_id,
        "metadata": rep.metadata.model_dump(),
        "summary": rep.summary.model_dump(),
        "latency_histogram": rep.latency_histogram,
    }


@mcp.tool()
def list_threads(trace_id: str, limit: int = 15) -> dict[str, Any]:
    """List top threads sorted by wait latency and CPU time (excluding idle/boot noise)."""
    store = get_trace_store()
    try:
        rep = store.get_report(trace_id)
    except TraceNotFoundError as exc:
        return {"error": str(exc)}

    ranked = sorted(
        [t for t in rep.threads if t.pid != 1],
        key=lambda t: (t.mutex_wait_max_us, t.ready_wait_max_us, t.running_us),
        reverse=True,
    )
    return {
        "trace_id": trace_id,
        "threads": [t.model_dump() for t in ranked[: max(1, min(limit, 50))]],
    }


@mcp.tool()
def detect_priority_inversions(trace_id: str, limit: int = 10) -> dict[str, Any]:
    """Return detected priority inversions (THMUTEX) and long CPU preemption stalls."""
    store = get_trace_store()
    try:
        rep = store.get_report(trace_id)
    except TraceNotFoundError as exc:
        return {"error": str(exc)}

    findings = rep.inversions[: max(1, min(limit, 50))]
    return {
        "trace_id": trace_id,
        "total_findings": len(rep.inversions),
        "findings": [f.model_dump() for f in findings],
    }


@mcp.tool()
def inspect_ipc_bottlenecks(trace_id: str, limit: int = 15) -> dict[str, Any]:
    """Return the slowest QNX Neutrino MsgSend -> MsgReply IPC transactions in microseconds."""
    store = get_trace_store()
    try:
        rep = store.get_report(trace_id)
    except TraceNotFoundError as exc:
        return {"error": str(exc)}

    slowest = sorted(rep.ipc_samples, key=lambda x: x.roundtrip_us, reverse=True)
    return {
        "trace_id": trace_id,
        "total_ipc_calls": rep.summary.total_ipc_calls,
        "ipc_avg_us": rep.summary.ipc_avg_us,
        "ipc_max_us": rep.summary.ipc_max_us,
        "slowest_calls": [c.model_dump() for c in slowest[: max(1, min(limit, 50))]],
    }


@mcp.tool()
def compare_traces(baseline_id: str, candidate_id: str) -> dict[str, Any]:
    """Compare two QNX 8.0 traces (e.g., demo_inversion vs demo_fixed) to quantify jitter reduction."""
    store = get_trace_store()
    try:
        diff = store.compare(baseline_id, candidate_id)
    except TraceNotFoundError as exc:
        return {"error": str(exc), "available_traces": store.list_trace_ids()}
    return diff.model_dump()


@mcp.resource("qnx://traces")
def traces_resource() -> str:
    """Human-readable index of QNX 8.0 traces registered in QNX-Lens."""
    store = get_trace_store()
    lines = ["QNX-Lens Registered Traces:"]
    for tid in store.list_trace_ids():
        rep = store.get_report(tid)
        lines.append(
            f"- {tid}: {rep.metadata.total_events} events, "
            f"dispatch_max={rep.summary.dispatch_max_us}us, "
            f"mutex_max={rep.summary.mutex_max_us}us"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
