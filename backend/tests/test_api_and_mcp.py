"""Tests for QNX-Lens FastAPI endpoints, FastMCP tools, and Ollama tool-calling loop."""

from __future__ import annotations

import asyncio
import json

import httpx
from fastapi.testclient import TestClient

from qnx_lens.api import app
from qnx_lens.copilot import CopilotRequest, ask_copilot
from qnx_lens.mcp_server import (
    compare_traces,
    detect_priority_inversions,
    get_trace_summary,
    inspect_ipc_bottlenecks,
    list_threads,
    mcp,
)


def test_fastapi_trace_endpoints() -> None:
    with TestClient(app) as client:
        res_list = client.get("/api/traces")
        assert res_list.status_code == 200
        ids = [t["trace_id"] for t in res_list.json()["traces"]]
        assert "demo_inversion" in ids
        assert "demo_fixed" in ids

        res_inv = client.get("/api/traces/demo_inversion")
        assert res_inv.status_code == 200
        body = res_inv.json()
        assert body["metadata"]["sysname"] == "QNX"
        assert body["summary"]["total_ipc_calls"] > 10

        res_cmp = client.get("/api/compare?baseline=demo_inversion&candidate=demo_fixed")
        assert res_cmp.status_code == 200
        assert res_cmp.json()["spike_reduction_pct"] > 0.0

        res_missing = client.get("/api/traces/does_not_exist")
        assert res_missing.status_code == 404

        res_qemu = client.get("/api/qemu/status")
        assert res_qemu.status_code == 200
        assert "available" in res_qemu.json()


def test_fastmcp_tools_registered_and_deterministic() -> None:
    tools = asyncio.run(mcp.list_tools())
    tool_names = {t.name for t in tools}
    assert {
        "list_traces",
        "get_trace_summary",
        "list_threads",
        "detect_priority_inversions",
        "inspect_ipc_bottlenecks",
        "compare_traces",
    }.issubset(tool_names)

    summary = get_trace_summary("demo_inversion")
    assert summary["summary"]["mutex_max_us"] > 1000.0

    threads = list_threads("demo_inversion", limit=5)
    assert len(threads["threads"]) >= 1

    inversions = detect_priority_inversions("demo_inversion", limit=5)
    assert len(inversions["findings"]) >= 1

    ipc = inspect_ipc_bottlenecks("demo_inversion", limit=5)
    assert len(ipc["slowest_calls"]) >= 1

    cmp_res = compare_traces("demo_inversion", "demo_fixed")
    assert cmp_res["baseline_name"] == "demo_inversion.kev.txt"


def test_copilot_ollama_tool_calling_loop() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "detect_priority_inversions",
                                    "arguments": {"trace_id": "demo_inversion", "limit": 2},
                                }
                            }
                        ],
                    }
                },
            )
        payload = json.loads(request.content.decode("utf-8"))
        assert any(m.get("role") == "tool" for m in payload["messages"])
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "safety_ctrl blocked in THMUTEX for 3006.5 us; enable PTHREAD_PRIO_INHERIT.",
                }
            },
        )

    transport = httpx.MockTransport(handler)
    resp = asyncio.run(
        ask_copilot(
            CopilotRequest(
                question="Why did safety_ctrl miss its deadline?",
                trace_id="demo_inversion",
                interactive_tools=True,
            ),
            transport=transport,
        )
    )
    assert resp.used_ollama is True
    assert "PTHREAD_PRIO_INHERIT" in resp.answer
    assert any(t.tool == "detect_priority_inversions" for t in resp.tools_called)
