# QNX-Lens

> **AI-Native Real-Time Kernel Trace, Jitter Flamegraph & MCP Workbench for QNX OS 8.0**

![QNX-Lens Hero Banner](./assets/qnx-lens-thumbnail.jpg)

[![CI](https://github.com/prabhattopi/qnx-lens/actions/workflows/ci.yml/badge.svg)](./.github/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![QNX Target](https://img.shields.io/badge/QNX-SDP%208.0-00A86B.svg)](https://www.qnx.com/getqnx)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB.svg)](https://www.python.org/)
[![React 19 + TS](https://img.shields.io/badge/React-19%20%2B%20TypeScript-61DAFB.svg)](https://react.dev/)

**QNX-Lens** turns raw QNX OS 8.0 `tracelogger` (`.kev` / `traceprinter`) kernel dumps into an interactive **microsecond timeline workbench**, deterministic **priority-inversion & `MsgSend` IPC analyzer**, and **MCP-grounded local AI copilot** powered by Docker Ollama (`qwen2.5-coder:3b`) and FastMCP.

---

## Why QNX-Lens?

Application logs only tell you *that* a real-time control loop missed its deadline. Only a QNX kernel trace (`.kev`) reveals *why* (`THMUTEX` stalls, `THREADY -> THRUNNING` preemption, `MsgSend -> MsgReply` waits) — yet a 2-second trace easily spans **5,500–7,000+ raw events** (and minutes-long traces hit 500k+ lines).

**QNX-Lens bridges that gap:**
1. **Minimal QNX 8.0 QEMU Target (`3.65 MB` IFS):** Custom `mkifs` image running `procnto-smp-instr` + our C11 Neutrino IPC & Priority-Inversion benchmark ([`qnx_lens_workload.c`](./qnx-target/src/qnx_lens_workload.c)) — **no 50 GB desktop image required**.
2. **Deterministic Python Trace Engine:** Parses 64-bit `CONTROL:TIME` cycle timestamps, `pidin` priorities, `MsgSend/MsgReply` pairs, and `THMUTEX` stalls into typed Pydantic v2 telemetry.
3. **Read-Only FastMCP Server (`/mcp`):** Exposes 6 verified kernel tools (`list_traces`, `get_trace_summary`, `list_threads`, `detect_priority_inversions`, `inspect_ipc_bottlenecks`, `compare_traces`) so AI IDEs & local Ollama cite real microsecond metrics with zero hallucination.
4. **Interactive React 19 + Apache ECharts Workbench:** Microsecond-zoom thread swimlane timeline, tail-latency histogram, IPC round-trip trend, Before/After delta comparison, `.kev`/`.kev.txt` upload, and 1-click live QEMU capture.

---

## Verified Benchmark (Captured on QNX OS 8.0.0 QEMU `x86_64`)

Comparing `--mode=inversion` (`PTHREAD_PRIO_NONE`) vs `--mode=fixed` (`PTHREAD_PRIO_INHERIT`) in [`sample-traces/`](./sample-traces/):

| Metric | Inversion (`demo_inversion`) | Fixed (`demo_fixed`) | Improvement |
|---|---|---|---|
| **Max Mutex Stall (`THMUTEX`)** | `20,054.12 µs` (`20.05 ms`) | `2,951.55 µs` (`2.95 ms`) | **85.28% drop** |
| **Max User Jitter Spike** | `21,710.0 µs` (`21.71 ms`) | `4,182.0 µs` (`4.18 ms`) | **80.74% drop** |
| **Max Dispatch Wait** | `112,196.04 µs` (`112.20 ms`) | `47,979.51 µs` (`47.98 ms`) | **57.24% drop** |
| **Median Dispatch Wait (`p50`)** | `324.46 µs` | `202.35 µs` | **37.63% faster** |

---

## Architecture

```mermaid
flowchart LR
  QNX["QNX OS 8.0 QEMU Target\n(procnto-smp-instr + tracelogger)"] -->|".kev via COM2 / upload"| TP["QNX traceprinter"]
  TP -->|".kev.txt + pidin"| ENG["Python 3.12 Trace Engine\n(trace_parser + analyzer)"]
  ENG -->|"REST /api/*"| UI["React 19 + Vite 6\nApache ECharts Workbench"]
  ENG -->|"MCP Tools"| MCP["FastMCP Server (/mcp)\n6 Read-Only Kernel Tools"]
  MCP -->|"Grounded Context"| OLL["Docker Ollama\n(qwen2.5-coder:3b)"]
  MCP -->|"Stdio / HTTP"| IDE["Antigravity / VS Code / Cursor"]
```

---

## Quick Start

### Option A: 1-Command Docker Compose (Works Without QNX SDP Installed!)

Pre-captured real QNX 8.0 traces (`demo_inversion` & `demo_fixed`) are included in [`sample-traces/`](./sample-traces/), so anyone can run the full workbench immediately:

```bash
# If Ollama is already running on host port 11434:
docker compose up --build

# Or start a bundled Ollama container alongside QNX-Lens:
docker compose --profile with-ollama up --build
```

Open **`http://localhost:5173`** (Frontend) · **`http://localhost:8000/docs`** (FastAPI) · **`http://localhost:8000/mcp`** (MCP).

### Option B: Local Windows Dev + Live QNX 8.0 QEMU Capture

Prerequisites: **QNX SDP 8.0** (`C:\Users\<user>\qnx800`), **Docker Desktop**, **Python 3.12+**, **Node.js 20+ / pnpm**.

1. **Setup Backend & Frontend once:**
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

   cd ..\frontend
   pnpm install
   ```
2. **Capture Fresh Traces from QNX 8.0 QEMU (Optional — pre-captured traces already included):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\run_qnx_qemu.ps1
   ```
3. **Launch Workbench + Docker Ollama Warm-up:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\start_workbench.ps1
   ```

---

## Running Tests & Linters

```bash
# Backend (Pytest + Ruff)
cd backend
./.venv/Scripts/python.exe -m pytest -v
./.venv/Scripts/python.exe -m ruff check qnx_lens tests

# Frontend (TypeScript + Vite 6 Production Build)
cd ../frontend
pnpm run build
```

---

## Codelab & Documentation

- **Step-by-Step Tutorial:** [`codelab/README.md`](./codelab/README.md) — *"Catching Priority Inversion & Microsecond Jitter on QNX OS 8.0"*
- **Architecture Deep Dive:** [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md)

## License

Released under the [MIT License](./LICENSE).
