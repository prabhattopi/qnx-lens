<#
.SYNOPSIS
  1-command launcher for QNX-Lens local development on Windows.
  Ensures Docker Ollama is running, starts FastAPI backend + Vite frontend.
#>
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$VenvPy = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPy)) {
    throw "Backend virtualenv not found at $VenvPy. Run python -m venv .venv and pip install -r requirements.txt first."
}

Write-Host "[1/3] Checking Docker Ollama container..." -ForegroundColor Cyan
docker start ollama 2>$null | Out-Null

Write-Host "[2/3] Starting FastAPI + FastMCP backend (http://127.0.0.1:8000)..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $VenvPy `
    -ArgumentList "-m", "uvicorn", "qnx_lens.api:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $BackendDir `
    -PassThru

Write-Host "[3/3] Starting React 19 + Vite workbench (http://localhost:5173)..." -ForegroundColor Cyan
Write-Host "      Press Ctrl+C in this window to stop frontend, then close backend PID $($BackendProc.Id)." -ForegroundColor Yellow

try {
    Push-Location $FrontendDir
    pnpm dev
} finally {
    Pop-Location
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
