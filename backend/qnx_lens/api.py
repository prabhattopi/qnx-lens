"""FastAPI HTTP API + mounted FastMCP server for QNX-Lens."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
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


# Expose standard Streamable HTTP MCP endpoint at /mcp
app.mount("/mcp", mcp_http_app)
