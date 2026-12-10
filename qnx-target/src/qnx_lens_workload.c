/*
 * qnx_lens_workload.c
 *
 * QNX OS 8.0 Real-Time Kernel Telemetry & Priority-Inversion Benchmark
 * -------------------------------------------------------------------
 * Demonstrates core QNX Neutrino microkernel primitives:
 *   1. Synchronous Message Passing (ChannelCreate / ConnectAttach / MsgSend / MsgReceive / MsgReply)
 *   2. Asynchronous Pulses (MsgSendPulse)
 *   3. Real-Time FIFO Scheduling (SCHED_FIFO) + CPU Runmask Pinning (_NTO_TCTL_RUNMASK)
 *   4. Mutex Priority Inheritance vs Priority Inversion (PTHREAD_PRIO_INHERIT vs PTHREAD_PRIO_NONE)
 *   5. Kernel Trace Instrumentation Markers (trace_logf -> .kev trace)
 *
 * Modes:
 *   --mode=inversion : Uses PTHREAD_PRIO_NONE mutex so telemetry_noise (prio 35)
 *                      preempts low_logger (prio 15), starving safety_ctrl (prio 50).
 *   --mode=fixed     : Uses PTHREAD_PRIO_INHERIT so QNX 8.0 boosts low_logger to
 *                      prio 50 while holding the mutex, eliminating jitter spikes.
 */

#include <errno.h>
#include <inttypes.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/netmgr.h>
#include <sys/neutrino.h>
#include <sys/trace.h>
#include <time.h>
#include <unistd.h>

#define MSG_TYPE_SENSOR_READ   1
#define PULSE_CODE_HEARTBEAT   (_PULSE_CODE_MINAVAIL + 1)
#define PULSE_CODE_SHUTDOWN    (_PULSE_CODE_MINAVAIL + 99)

#define PRIO_SAFETY_CTRL       50
#define PRIO_SENSOR_SERVER     45
#define PRIO_TELEMETRY_NOISE   35
#define PRIO_LOW_LOGGER        15

#define JITTER_SPIKE_US        2000ULL

typedef struct {
    int type;
    uint32_t seq;
    uint64_t client_ts_ns;
} sensor_req_t;

typedef struct {
    int status;
    uint32_t seq;
    uint64_t server_ts_ns;
    int32_t simulated_lidar_mm;
} sensor_resp_t;

typedef union {
    struct _pulse pulse;
    sensor_req_t req;
} ipc_msg_t;

typedef struct {
    int use_prio_inherit;
    int cycles;
    int chid;
    int coid;
    volatile int running;
    pthread_mutex_t shared_mutex;
} app_ctx_t;

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

static void sleep_us(uint64_t us) {
    struct timespec ts;
    ts.tv_sec = (time_t)(us / 1000000ULL);
    ts.tv_nsec = (long)((us % 1000000ULL) * 1000ULL);
    nanosleep(&ts, NULL);
}

/* Deterministic CPU burn loop measured against CLOCK_MONOTONIC. */
static void busy_burn_us(uint64_t us) {
    uint64_t deadline = now_ns() + us * 1000ULL;
    volatile uint64_t acc = 0;
    while (now_ns() < deadline) {
        acc += 1;
    }
    (void)acc;
}

/* Pin all workload threads to CPU 0 so priority contention is deterministic on SMP QEMU. */
static void configure_rt_thread(const char *name, int priority) {
    pthread_setname_np(pthread_self(), name);

    /* Pin to CPU 0 bitmask (0x1) */
    unsigned long runmask = 0x1UL;
    ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)runmask);

    struct sched_param param;
    memset(&param, 0, sizeof(param));
    param.sched_priority = priority;
    if (pthread_setschedparam(pthread_self(), SCHED_FIFO, &param) != 0) {
        perror("pthread_setschedparam");
    }
}

static int cmp_u64(const void *a, const void *b) {
    uint64_t va = *(const uint64_t *)a;
    uint64_t vb = *(const uint64_t *)b;
    if (va < vb) return -1;
    if (va > vb) return 1;
    return 0;
}

/* Thread 2: QNX Neutrino IPC Server (MsgReceive + MsgReply + Pulse handling). */
static void *sensor_ipc_server_thread(void *arg) {
    app_ctx_t *ctx = (app_ctx_t *)arg;
    configure_rt_thread("sensor_ipc_srv", PRIO_SENSOR_SERVER);

    ipc_msg_t msg;
    while (1) {
        rcvid_t rcvid = MsgReceive(ctx->chid, &msg, sizeof(msg), NULL);
        if (rcvid == -1) {
            if (errno == EINTR) continue;
            break;
        }
        if (rcvid == 0) {
            if (msg.pulse.code == PULSE_CODE_SHUTDOWN) {
                break;
            }
            if (msg.pulse.code == PULSE_CODE_HEARTBEAT) {
                trace_logi(10, (unsigned)msg.pulse.value.sival_int, 0);
            }
            continue;
        }

        if (msg.req.type == MSG_TYPE_SENSOR_READ) {
            sensor_resp_t resp;
            resp.status = 0;
            resp.seq = msg.req.seq;
            resp.server_ts_ns = now_ns();
            resp.simulated_lidar_mm = 1200 + (int32_t)(msg.req.seq % 250U);
            MsgReply(rcvid, 0, &resp, sizeof(resp));
        } else {
            MsgError(rcvid, ENOSYS);
        }
    }
    return NULL;
}

/* Thread 3: Low-priority logger holding shared_mutex across simulated flash write. */
static void *low_logger_thread(void *arg) {
    app_ctx_t *ctx = (app_ctx_t *)arg;
    configure_rt_thread("low_logger", PRIO_LOW_LOGGER);

    while (ctx->running) {
        pthread_mutex_lock(&ctx->shared_mutex);
        trace_logf(20, "low_logger_mutex_enter");
        busy_burn_us(2500); /* 2.5 ms inside critical section */
        trace_logf(21, "low_logger_mutex_exit");
        pthread_mutex_unlock(&ctx->shared_mutex);

        sleep_us(4000);
    }
    return NULL;
}

/* Thread 4: Medium-priority CPU burst thread (triggers priority inversion when PRIO_NONE). */
static void *telemetry_noise_thread(void *arg) {
    app_ctx_t *ctx = (app_ctx_t *)arg;
    configure_rt_thread("telemetry_noise", PRIO_TELEMETRY_NOISE);

    while (ctx->running) {
        trace_logf(30, "telemetry_noise_burst_start");
        busy_burn_us(12000); /* 12 ms CPU work without touching shared_mutex */
        trace_logf(31, "telemetry_noise_burst_end");

        sleep_us(6000);
    }
    return NULL;
}

int main(int argc, char **argv) {
    int use_prio_inherit = 0;
    int cycles = 120;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--mode=fixed") == 0) {
            use_prio_inherit = 1;
        } else if (strcmp(argv[i], "--mode=inversion") == 0) {
            use_prio_inherit = 0;
        } else if (strncmp(argv[i], "--cycles=", 9) == 0) {
            cycles = atoi(argv[i] + 9);
            if (cycles < 10) cycles = 10;
            if (cycles > 2000) cycles = 2000;
        }
    }

    app_ctx_t ctx;
    memset(&ctx, 0, sizeof(ctx));
    ctx.use_prio_inherit = use_prio_inherit;
    ctx.cycles = cycles;
    ctx.running = 1;

    pthread_mutexattr_t mattr;
    pthread_mutexattr_init(&mattr);
    pthread_mutexattr_setprotocol(
        &mattr,
        use_prio_inherit ? PTHREAD_PRIO_INHERIT : PTHREAD_PRIO_NONE
    );
    pthread_mutex_init(&ctx.shared_mutex, &mattr);
    pthread_mutexattr_destroy(&mattr);

    ctx.chid = ChannelCreate(0);
    if (ctx.chid == -1) {
        perror("ChannelCreate");
        return 1;
    }
    ctx.coid = ConnectAttach(ND_LOCAL_NODE, 0, ctx.chid, _NTO_SIDE_CHANNEL, 0);
    if (ctx.coid == -1) {
        perror("ConnectAttach");
        return 1;
    }

    /* Configure main thread as High-Priority Safety Control Loop */
    configure_rt_thread("safety_ctrl", PRIO_SAFETY_CTRL);

    pthread_t srv_tid, low_tid, med_tid;
    pthread_create(&srv_tid, NULL, sensor_ipc_server_thread, &ctx);
    pthread_create(&low_tid, NULL, low_logger_thread, &ctx);
    pthread_create(&med_tid, NULL, telemetry_noise_thread, &ctx);

    /* Give worker threads 10 ms to initialize and start contending */
    sleep_us(10000);

    uint64_t *latencies_us = (uint64_t *)calloc((size_t)cycles, sizeof(uint64_t));
    if (!latencies_us) {
        perror("calloc");
        return 1;
    }

    uint64_t sum_us = 0;
    int spikes = 0;

    trace_logf(1, "qnx_lens_benchmark_start mode=%s cycles=%d",
               use_prio_inherit ? "fixed" : "inversion", cycles);

    for (int i = 0; i < cycles; i++) {
        uint64_t t_start = now_ns();

        /* Critical section shared with low_logger (prio 15) */
        pthread_mutex_lock(&ctx.shared_mutex);

        sensor_req_t req = {
            .type = MSG_TYPE_SENSOR_READ,
            .seq = (uint32_t)i,
            .client_ts_ns = t_start
        };
        sensor_resp_t resp;
        if (MsgSend(ctx.coid, &req, sizeof(req), &resp, sizeof(resp)) == -1) {
            perror("MsgSend");
        }

        pthread_mutex_unlock(&ctx.shared_mutex);

        uint64_t elapsed_us = (now_ns() - t_start) / 1000ULL;
        latencies_us[i] = elapsed_us;
        sum_us += elapsed_us;

        if (elapsed_us > JITTER_SPIKE_US) {
            spikes++;
            trace_logf(99, "JITTER_SPIKE cycle=%d latency_us=%llu",
                       i, (unsigned long long)elapsed_us);
        }

        if ((i % 20) == 0) {
            MsgSendPulse(ctx.coid, PRIO_SAFETY_CTRL, PULSE_CODE_HEARTBEAT, i);
        }

        sleep_us(5000); /* 200 Hz safety control period */
    }

    trace_logf(2, "qnx_lens_benchmark_end spikes=%d", spikes);

    /* Clean shutdown */
    ctx.running = 0;
    MsgSendPulse(ctx.coid, PRIO_SAFETY_CTRL, PULSE_CODE_SHUTDOWN, 0);

    pthread_join(med_tid, NULL);
    pthread_join(low_tid, NULL);
    pthread_join(srv_tid, NULL);

    ConnectDetach(ctx.coid);
    ChannelDestroy(ctx.chid);
    pthread_mutex_destroy(&ctx.shared_mutex);

    qsort(latencies_us, (size_t)cycles, sizeof(uint64_t), cmp_u64);
    uint64_t min_us = latencies_us[0];
    uint64_t p50_us = latencies_us[cycles / 2];
    uint64_t p99_us = latencies_us[(cycles * 99) / 100];
    uint64_t max_us = latencies_us[cycles - 1];
    uint64_t avg_us = sum_us / (uint64_t)cycles;

    printf("[QNX-LENS-SUMMARY] mode=%s cycles=%d min_us=%" PRIu64
           " p50_us=%" PRIu64 " avg_us=%" PRIu64 " p99_us=%" PRIu64
           " max_us=%" PRIu64 " spikes=%d\n",
           use_prio_inherit ? "fixed" : "inversion",
           cycles, min_us, p50_us, avg_us, p99_us, max_us, spikes);
    fflush(stdout);

    free(latencies_us);
    return 0;
}
