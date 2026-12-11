"""Local AI Copilot integrating Docker Ollama with QNX-Lens MCP kernel tools."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .mcp_server import (
    compare_traces,
    detect_priority_inversions,
    get_trace_summary,
    inspect_ipc_bottlenecks,
    list_threads,
    list_traces,
)

SYSTEM_PROMPT = """You are QNX-Lens Copilot, a senior QNX OS 8.0 real-time systems engineer.
You diagnose microsecond jitter, MsgSend/MsgReply IPC bottlenecks, and priority inversions
from QNX `tracelogger` / `traceprinter` telemetry.

Rules:
1. ALWAYS call the provided QNX diagnostic tools before answering numeric questions.
2. Quote exact thread names, PIDs/TIDs, and microsecond (µs) numbers returned by tools.
3. Give concrete QNX 8.0 C/POSIX fixes (e.g., PTHREAD_PRIO_INHERIT, SCHED_FIFO priorities,
   CPU runmask pinning, or lock-free ring buffers). Never recommend APS (removed in QNX 8.0).
4. Keep answers structured, concise, and actionable."""

TOOL_DISPATCH: dict[str, Callable[..., dict[str, Any]]] = {
    "list_traces": list_traces,
    "get_trace_summary": get_trace_summary,
    "list_threads": list_threads,
    "detect_priority_inversions": detect_priority_inversions,
    "inspect_ipc_bottlenecks": inspect_ipc_bottlenecks,
    "compare_traces": compare_traces,
}

OLLAMA_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_traces",
            "description": "List all available QNX 8.0 kernel traces loaded in QNX-Lens.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_trace_summary",
            "description": "Get kernel metadata, dispatch jitter percentiles, mutex blocks, and IPC summary.",
            "parameters": {
                "type": "object",
                "properties": {"trace_id": {"type": "string"}},
                "required": ["trace_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_threads",
            "description": "List application threads ranked by mutex wait, ready wait, and CPU time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "trace_id": {"type": "string"},
                    "limit": {"type": "integer", "default": 12},
                },
                "required": ["trace_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "detect_priority_inversions",
            "description": "Detect priority inversions (THMUTEX) and long CPU preemption stalls.",
            "parameters": {
                "type": "object",
                "properties": {
                    "trace_id": {"type": "string"},
                    "limit": {"type": "integer", "default": 8},
                },
                "required": ["trace_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_ipc_bottlenecks",
            "description": "Inspect slowest QNX Neutrino MsgSend -> MsgReply IPC calls.",
            "parameters": {
                "type": "object",
                "properties": {
                    "trace_id": {"type": "string"},
                    "limit": {"type": "integer", "default": 10},
                },
                "required": ["trace_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_traces",
            "description": "Compare baseline vs candidate trace (e.g. demo_inversion vs demo_fixed).",
            "parameters": {
                "type": "object",
                "properties": {
                    "baseline_id": {"type": "string"},
                    "candidate_id": {"type": "string"},
                },
                "required": ["baseline_id", "candidate_id"],
            },
        },
    },
]


class ToolCallTrace(BaseModel):
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result_preview: str = ""


class CopilotRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    trace_id: str = "demo_inversion"
    compare_with: str | None = None
    interactive_tools: bool = Field(
        default=False,
        description="Enable multi-turn Ollama tool-calling loop (best with GPU or larger models).",
    )


class CopilotResponse(BaseModel):
    answer: str
    model: str
    used_ollama: bool
    tools_called: list[ToolCallTrace] = Field(default_factory=list)


def _deterministic_fallback(trace_id: str, compare_with: str | None, reason: str) -> str:
    summary_data = get_trace_summary(trace_id)
    if "error" in summary_data:
        return f"Trace `{trace_id}` not found. ({reason})"

    s = summary_data["summary"]
    inv = detect_priority_inversions(trace_id, limit=3).get("findings", [])
    lines = [
        f"### Deterministic Kernel Diagnosis (`{trace_id}`)",
        f"- **Dispatch Jitter:** p50 `{s['dispatch_p50_us']} us`, p99 `{s['dispatch_p99_us']} us`, max `{s['dispatch_max_us']} us`",
        f"- **Mutex Contention:** `{s['total_mutex_blocks']}` blocks, max `{s['mutex_max_us']} us`",
        f"- **IPC (`MsgSend->MsgReply`):** `{s['total_ipc_calls']}` calls, avg `{s['ipc_avg_us']} us`, max `{s['ipc_max_us']} us`",
    ]
    if inv:
        top = inv[0]
        lines.append(
            f"- **Top Finding ({top['severity']}):** {top['evidence']} "
            f"\n  - **Fix:** {top['recommendation']}"
        )
    if compare_with:
        cmp_data = compare_traces(trace_id, compare_with)
        if "error" not in cmp_data:
            lines.append(
                f"- **Comparison vs `{compare_with}`:** Spike max `{cmp_data['baseline_spike_max_us']} us` -> "
                f"`{cmp_data['candidate_spike_max_us']} us` ({cmp_data['spike_reduction_pct']}% reduction)."
            )
    lines.append(f"\n_Note: Ollama fallback active ({reason})._")
    return "\n".join(lines)


async def check_ollama_health(settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{cfg.ollama_base_url}/api/tags")
            resp.raise_for_status()
            models = [m.get("name") for m in resp.json().get("models", [])]
            return {"reachable": True, "url": cfg.ollama_base_url, "models": models}
    except (httpx.HTTPError, ValueError, OSError) as exc:
        err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        return {"reachable": False, "url": cfg.ollama_base_url, "error": err_msg, "models": []}


async def warmup_ollama(settings: Settings | None = None) -> bool:
    """Pre-load the configured Ollama model into memory on server startup."""
    cfg = settings or get_settings()
    try:
        timeout = httpx.Timeout(cfg.ollama_timeout_seconds, connect=1.5)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                f"{cfg.ollama_base_url}/api/chat",
                json={
                    "model": cfg.ollama_model,
                    "messages": [{"role": "user", "content": "ok"}],
                    "stream": False,
                    "keep_alive": "60m",
                    "options": {"num_ctx": 1536, "num_predict": 1},
                },
            )
            return resp.status_code == 200
    except (httpx.HTTPError, ValueError, OSError):
        return False


async def ask_copilot(
    req: CopilotRequest,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CopilotResponse:
    """Answer developer questions using Ollama tool-calling grounded by QNX-Lens MCP tools."""
    cfg = settings or get_settings()
    tools_called: list[ToolCallTrace] = []

    # Pre-fetch deterministic MCP tool outputs (<5ms) so even compact 3B CPU models
    # stay 100% grounded without hitting multi-round tool-schema timeouts.
    seed_summary = get_trace_summary(req.trace_id)
    seed_inversions = detect_priority_inversions(req.trace_id, limit=3)
    seed_ipc = inspect_ipc_bottlenecks(req.trace_id, limit=5)
    tools_called.extend(
        [
            ToolCallTrace(
                tool="get_trace_summary",
                arguments={"trace_id": req.trace_id},
                result_preview=json.dumps(seed_summary.get("summary", {}))[:240],
            ),
            ToolCallTrace(
                tool="detect_priority_inversions",
                arguments={"trace_id": req.trace_id, "limit": 3},
                result_preview=json.dumps(seed_inversions.get("findings", [])[:2])[:240],
            ),
            ToolCallTrace(
                tool="inspect_ipc_bottlenecks",
                arguments={"trace_id": req.trace_id, "limit": 5},
                result_preview=json.dumps(
                    {"ipc_avg_us": seed_ipc.get("ipc_avg_us"), "ipc_max_us": seed_ipc.get("ipc_max_us")}
                )[:240],
            ),
        ]
    )

    compare_block = ""
    if req.compare_with:
        cmp_data = compare_traces(req.trace_id, req.compare_with)
        tools_called.append(
            ToolCallTrace(
                tool="compare_traces",
                arguments={"baseline_id": req.trace_id, "candidate_id": req.compare_with},
                result_preview=json.dumps(cmp_data)[:240],
            )
        )
        compare_block = f"\nComparison vs `{req.compare_with}`: {json.dumps(cmp_data)}"

    context_msg = (
        f"Active trace_id: `{req.trace_id}`"
        + f"\nSummary: {json.dumps(seed_summary.get('summary', {}))}"
        + f"\nTop priority-inversion findings: {json.dumps(seed_inversions.get('findings', [])[:2])}"
        + f"\nIPC summary: avg={seed_ipc.get('ipc_avg_us')}us max={seed_ipc.get('ipc_max_us')}us"
        + compare_block
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"{context_msg}\n\nDeveloper Question: {req.question}"},
    ]

    try:
        async with httpx.AsyncClient(
            timeout=cfg.ollama_timeout_seconds,
            transport=transport,
        ) as client:
            if not req.interactive_tools:
                resp = await client.post(
                    f"{cfg.ollama_base_url}/api/chat",
                    json={
                        "model": cfg.ollama_model,
                        "messages": messages,
                        "stream": False,
                        "keep_alive": "60m",
                        "options": {
                            "temperature": 0.15,
                            "num_ctx": 1536,
                            "num_predict": 360,
                        },
                    },
                )
                resp.raise_for_status()
                content = (resp.json().get("message", {}).get("content") or "").strip()
                return CopilotResponse(
                    answer=content
                    or _deterministic_fallback(req.trace_id, req.compare_with, "empty model output"),
                    model=cfg.ollama_model,
                    used_ollama=True,
                    tools_called=tools_called,
                )

            for _ in range(2):
                payload = {
                    "model": cfg.ollama_model,
                    "messages": messages,
                    "tools": OLLAMA_TOOLS,
                    "stream": False,
                    "keep_alive": "10m",
                    "options": {
                        "temperature": 0.15,
                        "num_ctx": 4096,
                        "num_predict": 450,
                    },
                }
                resp = await client.post(f"{cfg.ollama_base_url}/api/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()
                assistant_msg = data.get("message", {})
                messages.append(assistant_msg)

                tool_calls = assistant_msg.get("tool_calls") or []
                if not tool_calls:
                    content = (assistant_msg.get("content") or "").strip()
                    if not content:
                        content = _deterministic_fallback(
                            req.trace_id, req.compare_with, "empty model output"
                        )
                    return CopilotResponse(
                        answer=content,
                        model=cfg.ollama_model,
                        used_ollama=True,
                        tools_called=tools_called,
                    )

                for tc in tool_calls:
                    fn = tc.get("function", {})
                    name = fn.get("name", "")
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}

                    handler = TOOL_DISPATCH.get(name)
                    if handler is None:
                        result: dict[str, Any] = {"error": f"Unknown tool: {name}"}
                    else:
                        try:
                            result = handler(**args)
                        except (TypeError, ValueError, KeyError) as exc:
                            result = {"error": str(exc)}

                    serialized = json.dumps(result)
                    tools_called.append(
                        ToolCallTrace(
                            tool=name,
                            arguments=args,
                            result_preview=serialized[:240],
                        )
                    )
                    messages.append({"role": "tool", "content": serialized[:4000]})

            # If model kept calling tools past max hops, ask for final synthesis without tools
            final_resp = await client.post(
                f"{cfg.ollama_base_url}/api/chat",
                json={
                    "model": cfg.ollama_model,
                    "messages": messages,
                    "stream": False,
                    "keep_alive": "10m",
                    "options": {
                        "temperature": 0.15,
                        "num_ctx": 4096,
                        "num_predict": 450,
                    },
                },
            )
            final_resp.raise_for_status()
            final_text = (final_resp.json().get("message", {}).get("content") or "").strip()
            return CopilotResponse(
                answer=final_text
                or _deterministic_fallback(req.trace_id, req.compare_with, "tool loop limit"),
                model=cfg.ollama_model,
                used_ollama=True,
                tools_called=tools_called,
            )
    except (httpx.HTTPError, ValueError, KeyError, OSError) as exc:
        err_msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        return CopilotResponse(
            answer=_deterministic_fallback(req.trace_id, req.compare_with, err_msg),
            model=cfg.ollama_model,
            used_ollama=False,
            tools_called=tools_called,
        )
