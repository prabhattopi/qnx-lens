"""Unit and integration tests for the QNX-Lens kernel trace engine."""

from __future__ import annotations

from pathlib import Path

from qnx_lens.analyzer import analyze_trace_file, analyze_trace_stream, compare_reports
from qnx_lens.trace_parser import parse_traceprinter_text

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_TRACES = REPO_ROOT / "sample-traces"

SYNTHETIC_TRACE = """\
TRACEPRINTER version 1.02
 -- HEADER FILE INFORMATION --
           TRACE_CYCLES_PER_SEC:: 1000000
                  TRACE_CPU_NUM:: 1
                TRACE_SYSNAME:: QNX
            TRACE_SYS_RELEASE:: 8.0.0
 -- KERNEL EVENTS --
t:0x00000000 CPU:00 CONTROL         :TIME               msb:0x00000000 lsb(offset):0x00000000
t:0x0000000a CPU:00 PROCESS         :PROCCREATE_NAME
                       ppid:1
                        pid:500
                       name:proc/boot/robot_ctrl
t:0x00000014 CPU:00 PROCESS         :PROCTHREAD_NAME
                        pid:500
                        tid:1
                       name:safety_ctrl
t:0x0000001e CPU:00 PROCESS         :PROCTHREAD_NAME
                        pid:500
                        tid:3
                       name:low_logger
t:0x00000028 CPU:00 PROCESS         :PROCTHREAD_NAME
                        pid:500
                        tid:4
                       name:telemetry_noise
t:0x00000064 CPU:00 THREAD          :THMUTEX            pid:500 tid:1
t:0x000000c8 CPU:00 THREAD          :THRUNNING          pid:500 tid:4
t:0x00001f40 CPU:00 THREAD          :THNANOSLEEP        pid:500 tid:4
t:0x00001f4a CPU:00 THREAD          :THRUNNING          pid:500 tid:3
t:0x00001fae CPU:00 THREAD          :THREADY            pid:500 tid:1
t:0x00001fb8 CPU:00 THREAD          :THRUNNING          pid:500 tid:1
t:0x00001fc2 CPU:00 COMM            :SND_MESSAGE        rcvid:0x00000001 pid:500
t:0x00001fcc CPU:00 THREAD          :THREPLY            pid:500 tid:1
t:0x00002030 CPU:00 COMM            :REPLY_MESSAGE      tid:1 pid:500
t:0x0000203a CPU:00 THREAD          :THREADY            pid:500 tid:1
t:0x00002044 CPU:00 USREVENT        :EVENT:99           STR:"JITTER_SPIKE cycle=1 latency_us=7910"
"""


def test_synthetic_priority_inversion_and_ipc() -> None:
    stream = parse_traceprinter_text(SYNTHETIC_TRACE, trace_name="synthetic.kev.txt")
    assert stream.metadata.cycles_per_sec == 1_000_000
    assert stream.thread_names[(500, 1)] == "safety_ctrl"

    report = analyze_trace_stream(stream)
    assert report.summary.total_mutex_blocks == 1
    assert report.summary.mutex_max_us > 7000.0
    assert report.summary.total_ipc_calls == 1
    assert report.ipc_samples[0].roundtrip_us > 50.0
    assert report.summary.user_jitter_spikes == 1
    assert len(report.inversions) >= 1
    assert report.inversions[0].severity == "critical"
    assert "telemetry_noise" in (report.inversions[0].preemptor_label or "")


def test_real_qnx8_captured_traces_and_comparison() -> None:
    inv_path = SAMPLE_TRACES / "demo_inversion.kev.txt"
    fix_path = SAMPLE_TRACES / "demo_fixed.kev.txt"
    if not inv_path.exists() or not fix_path.exists():
        return

    inv_report = analyze_trace_file(inv_path)
    fix_report = analyze_trace_file(fix_path)

    assert inv_report.metadata.sysname == "QNX"
    assert inv_report.metadata.sys_release.startswith("8.0")
    assert inv_report.metadata.total_events > 1000
    assert inv_report.summary.total_ipc_calls > 10
    assert inv_report.summary.user_spike_max_us > fix_report.summary.user_spike_max_us

    cmp_res = compare_reports(inv_report, fix_report)
    assert cmp_res.spike_reduction_pct > 0.0
