// ecat_phase_probe.c —— OPI5 原生 EtherCAT 周期相位分解探针（只测不改）
// 复刻 ecat_full_test 的配置/DC/周期序列（含 sync monitor），把每周期拆成
// 8 个相位分别统计直方图；顺带从 /proc/stat 差分审计 cpu4 的 irq/softirq
// 残留活动；记录 >10µs 工作尖刺的周期序号（验证 1kHz tick 对齐假设）。
// 自带 performance governor 设置与还原——裸跑不再受调频影响（教训见 HANDOFF）。
// 用法: sudo ecat_phase_probe [秒数，默认 30]
#include <ecrt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <time.h>
#include <inttypes.h>

#define SLAVE_POS 0
#define VID 0x00001097u
#define PID 0x00010002u
#define CYCLE_NS 500000
#define NPHASE 7
#define NBUCKET 8

static volatile sig_atomic_t stop_flag = 0;
static void onint(int sig){ (void)sig; stop_flag = 1; }

static long tsdiff(struct timespec *a, struct timespec *b)
{
    return (a->tv_sec - b->tv_sec) * 1000000000L + (a->tv_nsec - b->tv_nsec);
}

static const char *phname[NPHASE] = {
    "receive", "process", "mon_proc", "mon_queue", "domain_queue",
    "dc_times", "send"
};
static const int bucket_edge[NBUCKET] = {100, 250, 500, 1000, 2000, 5000, 10000};

typedef struct {
    long sum; long n; long max; long max_cycle;
    long hist[NBUCKET];
} phstat_t;
static phstat_t ph[NPHASE];

static void ph_add(int i, long dt, long cycle)
{
    ph[i].sum += dt; ph[i].n++;
    if (dt > ph[i].max) { ph[i].max = dt; ph[i].max_cycle = cycle; }
    for (int b = 0; b < NBUCKET; b++) {
        if (dt < (b < NBUCKET - 1 ? bucket_edge[b] : (1L << 60))) { ph[i].hist[b]++; return; }
    }
}

static void read_cpu4(long f[8])
{
    FILE *fp = fopen("/proc/stat", "r");
    char line[256];
    f[0] = f[1] = f[2] = f[3] = f[4] = f[5] = f[6] = f[7] = 0;
    if (!fp) return;
    while (fgets(line, sizeof(line), fp)) {
        if (strncmp(line, "cpu4 ", 5) == 0) {
            sscanf(line + 5, "%ld %ld %ld %ld %ld %ld %ld %ld",
                   &f[0], &f[1], &f[2], &f[3], &f[4], &f[5], &f[6], &f[7]);
            break;
        }
    }
    fclose(fp);
}

int main(int argc, char **argv)
{
    int secs = (argc > 1) ? atoi(argv[1]) : 30;

    /* 自带 governor 设置：performance（结束还原 ondemand）——裸跑教训 */
    for (int pol = 0; pol < 8; pol++) {
        char p[128];
        snprintf(p, sizeof(p), "/sys/devices/system/cpu/cpufreq/policy%d/scaling_governor", pol);
        FILE *fp = fopen(p, "w");
        if (fp) { fputs("performance\n", fp); fclose(fp); }
    }

    ec_master_t *master = ecrt_request_master(0);
    if (!master) { fprintf(stderr, "request_master failed\n"); return 1; }
    ec_domain_t *domain = ecrt_master_create_domain(master);
    if (!domain) return 1;
    ec_slave_config_t *sc = ecrt_master_slave_config(master, 0, SLAVE_POS, VID, PID);
    if (!sc) return 1;
    if (ecrt_slave_config_pdos(sc, EC_END, NULL)) { fprintf(stderr, "pdo cfg failed\n"); return 1; }
    ecrt_slave_config_dc(sc, 0x0300, CYCLE_NS, 0, 0, 0);
    if (ecrt_slave_config_sdo16(sc, 0x1c32, 1, 2)) { fprintf(stderr, "1c32 fail\n"); return 1; }
    if (ecrt_slave_config_sdo16(sc, 0x1c33, 1, 2)) { fprintf(stderr, "1c33 fail\n"); return 1; }
    int off_cw  = ecrt_slave_config_reg_pdo_entry(sc, 0x6040, 0, domain, NULL);
    int off_sw  = ecrt_slave_config_reg_pdo_entry(sc, 0x6041, 0, domain, NULL);
    int off_pos = ecrt_slave_config_reg_pdo_entry(sc, 0x6064, 0, domain, NULL);
    if (off_cw < 0 || off_sw < 0 || off_pos < 0) { fprintf(stderr, "pdo reg failed\n"); return 1; }

    if (ecrt_master_activate(master)) { fprintf(stderr, "activate failed\n"); return 1; }
    uint8_t *pd = ecrt_domain_data(domain);

    struct timespec rt;
    clock_gettime(CLOCK_REALTIME, &rt);
    uint64_t app_time = (uint64_t)rt.tv_sec * 1000000000ULL + rt.tv_nsec;

    signal(SIGINT, onint);
    long c4_before[8], c4_after[8];
    read_cpu4(c4_before);

    struct timespec next, now, t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &next);
    int cycles = secs * 1000000000L / CYCLE_NS;
    long total = 0;
    long jmax = 0, jsum = 0, jn = 0;
    long wmax = 0, wsum = 0, wn = 0;
    long spikes[64]; int nspikes = 0;
    long spike_cycles[64];
    long half_miss = 0;
    ec_domain_state_t ds;
    ec_master_state_t ms;
    unsigned last_wkc_live = 0;
    int op_seen = 0;

    while (total < cycles && !stop_flag) {
        next.tv_sec += (next.tv_nsec + CYCLE_NS) / 1000000000;
        next.tv_nsec = (next.tv_nsec + CYCLE_NS) % 1000000000;
        struct timespec wake = next;
        if (wake.tv_nsec >= 3000) wake.tv_nsec -= 3000;
        else { wake.tv_sec -= 1; wake.tv_nsec += 1000000000 - 3000; }
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &wake, NULL);
        do { clock_gettime(CLOCK_MONOTONIC, &now); } while (tsdiff(&now, &next) < 0);
        long over = tsdiff(&now, &next);
        if (over > 0) { jsum += over; jn++; if (over > jmax) jmax = over; if (over > CYCLE_NS / 2) half_miss++; }
        t0 = now;

        ecrt_master_receive(master);            clock_gettime(CLOCK_MONOTONIC, &t1); ph_add(0, tsdiff(&t1, &t0), total); t0 = t1;
        ecrt_domain_process(domain);            clock_gettime(CLOCK_MONOTONIC, &t1); ph_add(1, tsdiff(&t1, &t0), total); t0 = t1;
        if (total % 100 == 0) {
            ecrt_domain_state(domain, &ds);
            ecrt_master_state(master, &ms);
            last_wkc_live = ds.working_counter;
        }
        (void)ecrt_master_sync_monitor_process(master); clock_gettime(CLOCK_MONOTONIC, &t1); ph_add(2, tsdiff(&t1, &t0), total); t0 = t1;
        ecrt_master_sync_monitor_queue(master); clock_gettime(CLOCK_MONOTONIC, &t1); ph_add(3, tsdiff(&t1, &t0), total); t0 = t1;
        EC_WRITE_U16(pd + off_cw, 0x0000);
        ecrt_domain_queue(domain);              clock_gettime(CLOCK_MONOTONIC, &t1); ph_add(4, tsdiff(&t1, &t0), total); t0 = t1;
        /* app_time/DC 喂食必须无条件进行：从站要先收到 DC 参考时间才能进 OP，
         * 若等 op_seen 再喂就死锁（首版踩过：30s 全程进不了 OP）。 */
        if (!op_seen && (ms.al_states & 0x08)) op_seen = 1;
        app_time += CYCLE_NS;
        ecrt_master_application_time(master, app_time);
        ecrt_master_sync_reference_clock_to(master, app_time);
        ecrt_master_sync_slave_clocks(master);
        clock_gettime(CLOCK_MONOTONIC, &t1); ph_add(5, tsdiff(&t1, &t0), total); t0 = t1;
        ecrt_master_send(master);               clock_gettime(CLOCK_MONOTONIC, &t1); ph_add(6, tsdiff(&t1, &t0), total); t0 = t1;

        total++;
        long work = tsdiff(&t1, &next);
        if (work > wmax) wmax = work;
        wsum += work; wn++;
        if (work > 10000 && nspikes < 64) { spikes[nspikes] = work; spike_cycles[nspikes] = total; nspikes++; }
    }

    read_cpu4(c4_after);

    printf("\n== 相位分解 (n=%ld) ==\n", ph[0].n);
    for (int i = 0; i < NPHASE; i++) {
        if (!ph[i].n) continue;
        printf("%-12s mean=%5ldns max=%6ldns(max@%ld)  hist:", phname[i],
               ph[i].sum / ph[i].n, ph[i].max, ph[i].max_cycle);
        for (int b = 0; b < NBUCKET; b++)
            printf(" %s%s=%ld", b ? "/" : "", b < NBUCKET - 1 ? (char *[]){"<100","<250","<500","<1k","<2k","<5k","<10k","big"}[b] : "big", ph[i].hist[b]);
        printf("\n");
    }
    printf("唤醒超期 ns: max=%ld mean=%ld n=%ld, 半周期以上错失: %ld\n",
           jmax, jn ? jsum / jn : 0, jn, half_miss);
    printf("周期总工作 ns: max=%ld mean=%ld n=%ld\n", wmax, wn ? wsum / wn : 0, wn);
    printf("工作>10us 尖刺 %d 个, 周期序号:", nspikes);
    for (int i = 0; i < nspikes; i++) printf(" %ld(%ldns)", spike_cycles[i], spikes[i]);
    printf("\n");
    int odd = 0, even = 0;
    for (int i = 0; i < nspikes; i++) { if (spike_cycles[i] % 2) odd++; else even++; }
    printf("  tick 对齐判定: 奇序号=%d 偶序号=%d（1kHz tick 每 2 周期打一次，均匀分布则与 tick 无关）\n", odd, even);
    printf("cpu4 /proc/stat 差分: system=%ld irq=%ld softirq=%ld steal=%ld (10s 窗口内应≈0)\n",
           c4_after[2] - c4_before[2], c4_after[5] - c4_before[5],
           c4_after[6] - c4_before[6], c4_after[7] - c4_before[7]);
    printf("OP 进入: %s, 周期数: %ld\n", op_seen ? "yes" : "NO", total);
    if (!op_seen) printf("⚠️ 未进 OP：本帧相位数据不代表稳态，检查 DC/1c32 配置\n");

    ec_slave_config_state_t css; memset(&css, 0, sizeof(css));
    css.al_state = EC_AL_STATE_PREOP;
    ecrt_slave_config_state(sc, &css);
    for (int i = 0; i < 20; i++) {
        ecrt_master_receive(master);
        ecrt_domain_process(domain);
        EC_WRITE_U16(pd + off_cw, 0x0000);
        ecrt_domain_queue(domain);
        ecrt_master_send(master);
        usleep(10000);
    }
    /* governor 还原 ondemand（与 regression.sh 一致） */
    for (int pol = 0; pol < 8; pol++) {
        char p[128];
        snprintf(p, sizeof(p), "/sys/devices/system/cpu/cpufreq/policy%d/scaling_governor", pol);
        FILE *fp = fopen(p, "w");
        if (fp) { fputs("ondemand\n", fp); fclose(fp); }
    }
    ecrt_release_master(master);
    return 0;
}
