#!/bin/sh
# Runs inside QNX 8.0 QEMU to capture BOTH Priority Inversion and Fixed kernel traces.

echo "[qnx-lens] Booted QNX OS 8.0 instrumented microkernel."
uname -a

echo "[qnx-lens] === Scenario 1: Priority Inversion (PTHREAD_PRIO_NONE) ==="
tracelogger -f /dev/shmem/demo_inversion.kev -s 2 &
TRACE_PID=$!
sleep 1
qnx_lens_workload --mode=inversion --cycles=120
wait $TRACE_PID

pidin -F "%a %b %p %J %N %h" > /dev/shmem/pidin_snapshot.txt
slog2info > /dev/shmem/slog2_snapshot.txt

echo "[qnx-lens] Streaming inversion .kev trace to COM2 (/dev/ser2)..."
b64_dump /dev/shmem/demo_inversion.kev demo_inversion.kev /dev/ser2
b64_dump /dev/shmem/pidin_snapshot.txt pidin_snapshot.txt /dev/ser2
b64_dump /dev/shmem/slog2_snapshot.txt slog2_snapshot.txt /dev/ser2

echo "[qnx-lens] === Scenario 2: Priority Inheritance Fixed (PTHREAD_PRIO_INHERIT) ==="
tracelogger -f /dev/shmem/demo_fixed.kev -s 2 &
TRACE_PID=$!
sleep 1
qnx_lens_workload --mode=fixed --cycles=120
wait $TRACE_PID

echo "[qnx-lens] Streaming fixed .kev trace to COM2 (/dev/ser2)..."
b64_dump /dev/shmem/demo_fixed.kev demo_fixed.kev /dev/ser2

echo "===QNX_LENS_DONE==="
