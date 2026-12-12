"""FastAPI HTTP API + mounted FastMCP server for QNX-Lens."""

from __future__ import annotations

import asyncio
import contextlib
import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .config import get_settings
from .copilot import (
    CopilotRequest,
    CopilotResponse,
    ask_copilot,
    check_ollama_health,
    warmup_ollama,
)
from .mcp_server import mcp
from .models import TraceAnalysisReport, TraceComparison
from .trace_store import TraceNotFoundError, get_trace_store

settings = get_settings()
mcp_http_app = mcp.http_app(path="/")


@contextlib.asynccontextmanager
async def app_lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
    warmup_task: asyncio.Task[bool] | None = None
    if settings.app_env != "test" and settings.ollama_warmup_on_startup:
        warmup_task = asyncio.create_task(warmup_ollama(settings))
    try:
        async with mcp_http_app.lifespan(fastapi_app):
            yield
    finally:
        if warmup_task is not None and not warmup_task.done():
            warmup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await warmup_task


app = FastAPI(
    title="QNX-Lens API",
    version=__version__,
    description="AI-Native Real-Time Kernel Trace, Jitter Flamegraph & MCP Workbench for QNX OS 8.0",
    lifespan=app_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict:
    store = get_trace_store()
    ollama_status = await check_ollama_health(settings)
    return {
        "status": "ok",
        "version": __version__,
        "traces": store.list_trace_ids(),
        "ollama": ollama_status,
        "configured_model": settings.ollama_model,
    }


@app.get("/api/traces")
def api_list_traces() -> dict:
    store = get_trace_store()
    items = []
    for tid in store.list_trace_ids():
        rep = store.get_report(tid)
        items.append(
            {
                "trace_id": tid,
                "trace_name": rep.metadata.trace_name,
                "sysname": rep.metadata.sysname,
                "sys_release": rep.metadata.sys_release,
                "cpu_count": rep.metadata.cpu_count,
                "total_events": rep.metadata.total_events,
                "duration_us": rep.metadata.duration_us,
                "summary": rep.summary.model_dump(),
            }
        )
    return {"traces": items}


@app.get("/api/traces/{trace_id}", response_model=TraceAnalysisReport)
def api_get_trace(trace_id: str) -> TraceAnalysisReport:
    store = get_trace_store()
    try:
        return store.get_report(trace_id)
    except TraceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/compare", response_model=TraceComparison)
def api_compare_traces(
    baseline: str = Query(default="demo_inversion"),
    candidate: str = Query(default="demo_fixed"),
) -> TraceComparison:
    store = get_trace_store()
    try:
        return store.compare(baseline, candidate)
    except TraceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/traces/upload")
async def api_upload_trace(file: Annotated[UploadFile, File(...)]) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    store = get_trace_store()
    try:
        trace_id, report = store.ingest_uploaded_file(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"trace_id": trace_id, "summary": report.summary.model_dump()}


@app.post("/api/copilot/ask", response_model=CopilotResponse)
async def api_ask_copilot(req: CopilotRequest) -> CopilotResponse:
    return await ask_copilot(req, settings=settings)


def _qemu_capture_capabilities() -> tuple[bool, Path, Path]:
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "run_qnx_qemu.ps1"
    sdp_bat = settings.qnx_sdp_dir / "qnxsdp-env.bat"
    has_ps = shutil.which("powershell.exe") is not None or shutil.which("powershell") is not None
    available = script_path.exists() and sdp_bat.exists() and has_ps
    return available, script_path, sdp_bat


@app.get("/api/qemu/status")
def api_qemu_status() -> dict:
    available, script_path, _ = _qemu_capture_capabilities()
    return {
        "available": available,
        "qnx_sdp_dir": str(settings.qnx_sdp_dir),
        "script": str(script_path),
    }


@app.post("/api/qemu/capture")
async def api_qemu_capture() -> dict:
    available, script_path, _ = _qemu_capture_capabilities()
    if not available:
        raise HTTPException(
            status_code=400,
            detail=(
                "Live QEMU capture requires Windows PowerShell, Docker, and local QNX SDP 8.0. "
                "Pre-captured QNX 8.0 traces remain available in offline mode."
            ),
        )

    ps_bin = shutil.which("powershell.exe") or "powershell"
    proc = await asyncio.create_subprocess_exec(
        ps_bin,
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-QnxSdpDir",
        str(settings.qnx_sdp_dir),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    stdout_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=180.0)
    output = stdout_bytes.decode("utf-8", errors="ignore")
    if proc.returncode != 0:
        raise HTTPException(status_code=500, detail=f"QEMU capture failed:\n{output[-1200:]}")

    store = get_trace_store()
    store.clear_cache()
    return {"status": "ok", "traces": store.list_trace_ids(), "log_tail": output[-800:]}


# Expose standard Streamable HTTP MCP endpoint at /mcp
app.mount("/mcp", mcp_http_app)
