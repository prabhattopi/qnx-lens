# QNX-Lens

> **AI-Native Real-Time Kernel Trace, Jitter Flamegraph & MCP Workbench for QNX OS 8.0**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![QNX Target](https://img.shields.io/badge/QNX-SDP%208.0-00A86B.svg)](https://www.qnx.com/getqnx)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB.svg)](https://www.python.org/)
[![React 19 + TS](https://img.shields.io/badge/React-19%20%2B%20TypeScript-61DAFB.svg)](https://react.dev/)

## What is QNX-Lens?

**QNX-Lens** bridges QNX OS 8.0's ultra-deterministic kernel instrumentation (`tracelogger`, `traceprinter`, `pidin`, `slog2info`) with modern AI developer tooling (**Model Context Protocol / FastMCP**, **local Docker Ollama LLMs**, and an interactive **React 19 + Apache ECharts** microsecond timeline workbench).

Instead of manually hunting through thousands of raw `traceprinter` lines or guessing why a real-time robotics/automotive thread missed its deadline, engineers can:
1. **Capture** live kernel traces (`.kev`) directly from a QNX 8.0 target (QEMU or Raspberry Pi 5).
2. **Visualize** microsecond thread scheduling, `MsgSend()` / `MsgReply()` IPC chains, priority inversions, and jitter histograms.
3. **Debug with AI (Local & Private)** via an **MCP Server** + **Ollama Copilot** that queries deterministic metrics rather than hallucinating logs.

## Architecture Overview

```text
qnx-lens/
├── qnx-target/        # QNX 8.0 C demo workloads (MsgSend IPC, Priority Inversion, tracelogger scripts)
├── backend/           # Python 3.12 + FastAPI + FastMCP Server + traceprinter parser + Ollama client
├── frontend/          # React 19 + Vite 6 + TypeScript + Tailwind v4 + Apache ECharts workbench
├── sample-traces/     # Reproducible curated QNX 8.0 .kev / parsed trace snapshots for instant demo
├── codelab/           # Step-by-step tutorial ("Catching Priority Inversion on QNX 8.0")
├── scripts/           # Host automation & QEMU bridge helpers
└── docs/              # Architecture & phase documentation
```

## Quick Start (Status: Phase 1 Scaffolded)

See [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) for the full design rationale and [`codelab/`](./codelab/) for the guided walkthrough.

## License

Licensed under the [MIT License](./LICENSE).
