# QNX-Lens Architecture & Design Rationale

## 1. Why QNX 8.0 Needs QNX-Lens

QNX OS 8.0 runs a next-generation microkernel built for linear multi-core scalability and deterministic microsecond scheduling. When a real-time control loop experiences jitter or priority inversion, QNX already records exact kernel-level truth via `tracelogger` (`.kev` binary event logs), `pidin`, and `slog2info`.

**The Developer Pain Point:**
- Raw `traceprinter` output on a 1-second trace can contain **50,000+ kernel events** (`KER_CALL`, `THREAD`, `SYSTEM`, `COMM` `MsgSend`/`MsgReply`).
- Developers spend hours correlating `tid`/`pid` numbers, scheduling state transitions (`READY` -> `RUNNING` -> `REPLY` -> `MUTEX`), and priority boosts.
- Cloud LLMs cannot safely SSH into safety-critical targets or ingest raw 50MB text dumps reliably.

**The QNX-Lens Solution:**
1. **Deterministic Ingestion (`backend/trace_engine`):** Parses QNX `traceprinter` output and `pidin` snapshots into structured microsecond spans, computing exact `p50 / p95 / p99 / max` wake-to-run latency, CPU contention, and IPC (`MsgSend` -> `MsgReply`) round-trip times.
2. **Safe MCP Gateway (`backend/mcp_server`):** Exposes strictly read-only **Model Context Protocol (MCP)** tools (`list_threads`, `find_jitter_spikes`, `detect_priority_inversions`, `inspect_ipc_chain`) so AI agents (VS Code, Antigravity, Cursor, or local Ollama) inspect *verified kernel metrics*.
3. **Zero-Cost Local AI (`Docker Ollama`):** Runs completely offline on the developer's workstation (`http://localhost:11434`), ensuring IP/safety data never leaves the machine.
4. **Interactive Workbench (`frontend`):** React 19 + TypeScript + Apache ECharts renders thread timelines, latency histograms, and AI root-cause citations in real time.

## 2. QNX 8.0 Technologies Demonstrated

| QNX 8.0 Component | Role in QNX-Lens |
|---|---|
| **`tracelogger` & `traceprinter`** | Captures & decodes microsecond kernel events (thread state changes, interrupts, kernel calls) |
| **`MsgSend` / `MsgReceive` / `MsgReply` & Pulses** | Core synchronous Neutrino IPC measured end-to-end in our demo workload & IPC flamegraph |
| **QNX 8.0 Multi-Core Scheduler & Priority Inheritance** | Demonstrated live via deterministic high/medium/low priority thread contention scenarios |
| **`pidin` & `slog2info`** | Live process/thread metadata and system logger correlation |
| **`qcc` / QNX SDP 8.0 + QEMU QSTI** | Cross-compiled target binary & reproducible QEMU x86_64 execution |

> **QNX 8.0 Note:** QNX OS 8.0 removed the legacy Adaptive Partitioning Scheduler (APS) in favor of its redesigned constant-time multi-core scheduler and `SCHED_SPORADIC` / `secpol` mechanisms. QNX-Lens targets QNX 8.0's actual scheduler primitives accurately.
