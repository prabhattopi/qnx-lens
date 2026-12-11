"""Runtime configuration for QNX-Lens backend, MCP server, and Ollama copilot."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env", override=False)


@dataclass(frozen=True, slots=True)
class Settings:
    app_env: str
    backend_host: str
    backend_port: int
    cors_origins: list[str]
    ollama_base_url: str
    ollama_model: str
    ollama_timeout_seconds: float
    ollama_warmup_on_startup: bool
    sample_traces_dir: Path
    uploads_dir: Path
    qnx_sdp_dir: Path


def get_settings() -> Settings:
    raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

    default_qnx = Path.home() / "qnx800"
    qnx_dir = Path(os.getenv("QNX_SDP_DIR", str(default_qnx)))

    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        backend_host=os.getenv("BACKEND_HOST", "127.0.0.1"),
        backend_port=int(os.getenv("BACKEND_PORT", "8000")),
        cors_origins=origins,
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5-coder:3b"),
        ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180")),
        ollama_warmup_on_startup=os.getenv("OLLAMA_WARMUP_ON_STARTUP", "true").lower() == "true",
        sample_traces_dir=Path(
            os.getenv("SAMPLE_TRACES_DIR", str(REPO_ROOT / "sample-traces"))
        ),
        uploads_dir=Path(
            os.getenv("UPLOADS_DIR", str(REPO_ROOT / "backend" / "uploads"))
        ),
        qnx_sdp_dir=qnx_dir,
    )
