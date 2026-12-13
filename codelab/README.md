# QNX 8.0 Codelab: Catching Priority Inversion & Microsecond Jitter with `tracelogger`, FastMCP & Local AI

**Estimated time:** 25 minutes  
**Target OS:** QNX OS 8.0 (QNX Everywhere — SDP 8.0) on QEMU `x86_64` (zero physical hardware required!)  
**What you'll build:** A **3.65 MB** instrumented QNX 8.0 boot image (`procnto-smp-instr`), a deterministic real-time C workload demonstrating classic Mars-Pathfinder-style Priority Inversion vs. `PTHREAD_PRIO_INHERIT`, and an AI-assisted **MCP (Model Context Protocol)** trace workbench.

---

## Learning Objectives

By the end of this codelab, you will know how to:
1. Build an ultra-lightweight **3.65 MB** QNX 8.0 Image File System (`ifs-x86_64.bin`) using `mkifs` — avoiding the 50 GB QSTI desktop image entirely.
2. Avoid common QNX 8.0 minimal-IFS traps (such as `ldqnx-64.so.2` dynamic linker mapping and `libfsnotify.so.1`).
3. Instrument C threads with QNX Neutrino IPC (`ChannelCreate`, `MsgSend`, `MsgReceive`, `MsgReply`, `MsgSendPulse`), CPU pinning (`_NTO_TCTL_RUNMASK`), and custom `trace_logf()` markers.
4. Capture binary `.kev` kernel traces using `tracelogger` inside headless QEMU and decode them with `traceprinter`.
5. Diagnose tail-latency jitter (`p99`, `THMUTEX` stalls) and verify an **85.28% mutex stall reduction** using `PTHREAD_PRIO_INHERIT`.
6. Connect an AI coding assistant (Antigravity, VS Code, Cursor, or local Ollama) safely via a **read-only FastMCP server**.

---

## Prerequisites

- **QNX SDP 8.0** via [QNX Everywhere](https://www.qnx.com/getqnx) (free non-commercial license)
- **Docker Desktop** (used to run headless `qemu-system-x86_64` + local Ollama)
- **Python 3.12+** and **Node.js 20+ / pnpm**

> **No QNX SDP installed yet?** You can still run Steps 4–6 immediately using our pre-captured QNX 8.0 `.kev` traces in [`../sample-traces/`](../sample-traces/)!

---

## Step 1: Understand Why App Logs Miss Real-Time Bugs

In real-time robotics, medical, and automotive systems, application-level logs only show **symptoms** (*"Control loop missed its 2 ms deadline"*). They cannot show **why** the OS kernel paused the thread — because while a thread sleeps in `THMUTEX` or `THREPLY`, application code is not executing.

QNX OS 8.0 solves this with **instrumented microkernel tracing**:
- **`procnto-smp-instr`**: Instrumented QNX 8.0 microkernel + process manager.
- **`tracelogger`**: Captures nanosecond-precision kernel events (thread state transitions, interrupts, `MsgSend`/`MsgReply` IPC, user markers) into a `.kev` binary file.
- **`traceprinter`**: Decodes `.kev` files into structured event logs.

> **QNX 8.0 Architecture Note:** QNX OS 8.0 removed the legacy Adaptive Partitioning Scheduler (APS) in favor of its constant-time multi-core scheduler, `SCHED_SPORADIC`, and `secpol`. Always design QNX 8.0 workloads around native scheduler priorities and mutex priority inheritance rather than APS.

---

## Step 2: Build a Minimal 3.65 MB QNX 8.0 QEMU Image (`mkifs`)

Instead of unpacking a 50 GB desktop image, look at [`../qnx-target/build/qnx-lens-x86_64.build`](../qnx-target/build/qnx-lens-x86_64.build):

```text
[image=20m]
[virtual=x86_64,multiboot] boot = {
    startup-x86 -v -D8250..115200
    PATH=/proc/boot:/bin
    LD_LIBRARY_PATH=/proc/boot:/lib:/usr/lib
    [+keeplinked uid=0 gid=0 perms=0700] CONFIG_PATH=/proc/boot procnto-smp-instr -v -m~r
}

[+script] startup-script = {
    procmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2
    procmgr_symlink /proc/boot/ksh /bin/ksh
    procmgr_symlink /proc/boot/ksh /bin/sh
    procmgr_symlink /dev/shmem /tmp
    ...
}
```

### Two Crucial QNX 8.0 Gotchas We Solved
1. **Separate `ldqnx-64.so.2` binary:** Unlike older QNX versions where `ldqnx-64.so.2` could be symlinked to `libc.so`, in QNX 8.0 `usr/lib/ldqnx-64.so.2` (`301 KB`) is a distinct ELF dynamic linker from `lib/libc.so.6` (`1 MB`). Mapping `procmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2` prevents `errno 83 (ELIBACC)` and `SIGSEGV` at startup.
2. **QEMU CPU Flag (`-cpu max`):** QNX 8.0 `x86_64` requires modern CPU features beyond QEMU's legacy `qemu64` model. Boot with `-cpu max` and `virtio-rng-pci`.

---

## Step 3: Inject & Fix Priority Inversion in QNX 8.0 C

Open [`../qnx-target/src/qnx_lens_workload.c`](../qnx-target/src/qnx_lens_workload.c). We spawn four `SCHED_FIFO` threads pinned to CPU 0 (`ThreadCtl(_NTO_TCTL_RUNMASK, (void *)0x1UL)`):

| Thread | Priority | Role |
|---|---|---|
| `safety_ctrl` | `50` | High-priority 200 Hz control loop; locks `shared_mutex` and calls `MsgSend()` |
| `sensor_ipc_srv` | `45` | Neutrino server (`ChannelCreate(0)` + `MsgReceive` + `MsgReply` + `MsgSendPulse`) |
| `telemetry_noise` | `35` | Medium-priority 12 ms CPU burst (does **not** use `shared_mutex`) |
| `low_logger` | `15` | Low-priority logger holding `shared_mutex` for 2.5 ms |

When `shared_mutex` uses `PTHREAD_PRIO_NONE` (`--mode=inversion`), `telemetry_noise` (prio 35) preempts `low_logger` (prio 15) while it holds the mutex — starving `safety_ctrl` (prio 50)!

Switching a single attribute (`--mode=fixed`) activates QNX 8.0 microkernel priority inheritance:

```c
pthread_mutexattr_t mattr;
pthread_mutexattr_init(&mattr);
pthread_mutexattr_setprotocol(
    &mattr,
    use_prio_inherit ? PTHREAD_PRIO_INHERIT : PTHREAD_PRIO_NONE
);
pthread_mutex_init(&ctx.shared_mutex, &mattr);
```

We also emit custom kernel trace markers directly into `.kev` via `trace_logf()`:

```c
if (elapsed_us > JITTER_SPIKE_US) {
    trace_logf(99, "JITTER_SPIKE cycle=%d latency_us=%llu",
               i, (unsigned long long)elapsed_us);
}
```

---

## Step 4: Compile, Boot Headless QEMU & Capture `.kev` Traces

Run the 1-command pipeline from the repo root (Windows PowerShell / Git Bash):

```bash
powershell.exe -ExecutionPolicy Bypass -File ./scripts/run_qnx_qemu.ps1
```

Under the hood, [`../scripts/run_qnx_qemu.ps1`](../scripts/run_qnx_qemu.ps1):
1. Compiles `qnx_lens_workload` and `b64_dump` with `qcc -Vgcc_ntox86_64`.
2. Builds `ifs-x86_64.bin` (`3.65 MB`) with `mkifs`.
3. Boots QNX 8.0 inside `qnx-lens-qemu` (`ubuntu:24.04` + `qemu-system-x86`).
4. Runs `tracelogger -f /dev/shmem/demo_inversion.kev -s 2` and `demo_fixed.kev`, streaming `.kev` files over COM2 (`/dev/ser2`) without needing a virtual hard disk.
5. Decodes both traces using `traceprinter` into `sample-traces/*.kev.txt`.

### Real Measured QNX 8.0 Results

| Metric (`demo_inversion` → `demo_fixed`) | Before (`PTHREAD_PRIO_NONE`) | After (`PTHREAD_PRIO_INHERIT`) | Improvement |
|---|---|---|---|
| **Max Mutex Stall (`THMUTEX`)** | `20,054.12 µs` (`20.05 ms`) | `2,951.55 µs` (`2.95 ms`) | **85.28% reduction** |
| **Max User Jitter Spike** | `21,710.0 µs` (`21.71 ms`) | `4,182.0 µs` (`4.18 ms`) | **80.74% reduction** |
| **Max Dispatch Wait (`THREADY -> THRUNNING`)** | `112,196.04 µs` (`112.20 ms`) | `47,979.51 µs` (`47.98 ms`) | **57.24% reduction** |
| **Median Dispatch Wait (`p50`)** | `324.46 µs` | `202.35 µs` | **37.63% faster** |

---

## Step 5: Launch the `QNX-Lens` Workbench

Start the full stack with Docker Compose (or `scripts/start_workbench.ps1` on Windows):

```bash
docker compose up --build
```

Open **`http://localhost:5173`** to explore:
- **Interactive Thread Timeline:** Zoom down from `2,000 ms` to microseconds (`THRUNNING`, `THREADY`, `THMUTEX`, `THREPLY`).
- **Tail-Latency Histogram & `MsgSend` IPC Trend** powered by Apache ECharts.
- **Priority Inversion Cards:** Exact culprit thread, mutex stall window, and C fix.
- **Local AI Copilot (`Ollama qwen2.5-coder:3b`):** Grounded by deterministic MCP tool calls.

---

## Step 6: Connect Antigravity / VS Code / Cursor via MCP (`/mcp`)

`QNX-Lens` mounts a read-only **FastMCP 4.x** server at `http://127.0.0.1:8000/mcp` (and supports stdio via `python -m qnx_lens.mcp_server`).

Add this to your IDE's MCP client configuration:

```json
{
  "mcpServers": {
    "qnx-lens": {
      "command": "C:/Users/YOUR_USER/qnx-lens/backend/.venv/Scripts/python.exe",
      "args": ["-m", "qnx_lens.mcp_server"],
      "cwd": "C:/Users/YOUR_USER/qnx-lens/backend"
    }
  }
}
```

Or connect via HTTP Streamable MCP to `http://127.0.0.1:8000/mcp`. Now ask your IDE agent:
> *"Use QNX-Lens MCP tools to inspect `demo_inversion` and tell me which mutex in my C code needs `PTHREAD_PRIO_INHERIT`."*

---

## Clean Up After Completing the Codelab

```bash
docker compose down
```
If you installed QNX SDP 8.0 solely for this codelab, you can cleanly uninstall it via QNX Software Center (`qnx800/`), and `QNX-Lens` will continue working offline with the included `sample-traces/`.
