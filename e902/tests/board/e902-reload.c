/*
 * e902-reload.c -- test whether R_CPUCFG+0x8 (ARM phys 0x07050008) bit0 is
 * the E902 RISC-V core reset (1 = running) and writable from Linux.
 *
 * Hypothesis: bit0 = 0 holds the E902 in reset, bit0 = 1 releases it to fetch
 * from RST_START (0x07032204, E902-view address).  E902 address X maps to ARM
 * phys 0x00040000 + (X - 0x40000000), valid X 0x40000000..0x40033FFF.  "run"
 * loads an image, points RST_START at it, releases the core, then watches the
 * scratch pair at E902 0x4001E000 (word0 magic 0xE902C0DE, word1 counter).
 *
 * RISK: this stops the vendor SCP -- suspend, poweroff and reboot may hang
 * afterwards; recovery is a power cycle.  SD card untouched.  See
 * e902/doc/e902/FINDINGS-LEDGER.md entry T40.
 *
 * Board (arm64, root): gcc -O2 -o e902-reload e902-reload.c
 */
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>

#define CPUCFG8_PA   UINT64_C(0x07050008) /* bit0: 1 = E902 out of reset (hypothesis) */
#define RST_START_PA UINT64_C(0x07032204) /* E902 reset PC, holds E902-view address */
#define RISCV_BGR_PA UINT64_C(0x0701021c) /* print only, never written */
#define SRAM_ARM_PA  UINT64_C(0x00040000) /* ARM phys of E902 0x40000000 */
#define E902_LO      UINT64_C(0x40000000)
#define E902_HI      UINT64_C(0x40034000) /* one past last valid E902 address */
#define SCRATCH_E    UINT64_C(0x4001E000) /* word0 = magic, word1 = counter */
#define MAGIC        0xE902C0DEu
#define IMG_MAX      0x30000              /* max image size in bytes */

static int mem_fd;

/* map [pa, pa+len) from /dev/mem (O_SYNC => uncached), page-aligned; exit on fail */
static volatile uint32_t *map_pa(uint64_t pa, size_t len)
{
    uint64_t base = pa & ~UINT64_C(0xfff);
    size_t off = (size_t)(pa - base);
    size_t mlen = (off + len + 0xfff) & ~(size_t)0xfff;
    void *v = mmap(NULL, mlen, PROT_READ | PROT_WRITE, MAP_SHARED, mem_fd, (off_t)base);
    if (v == MAP_FAILED) {
        fprintf(stderr, "mmap(phys 0x%08" PRIx64 ", %zu) failed\n", pa, len);
        exit(1);
    }
    return (volatile uint32_t *)((char *)v + off);
}

static uint64_t to_arm(uint64_t e902_addr) { return SRAM_ARM_PA + (e902_addr - E902_LO); }

static void msleep(int ms)
{
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static void print_status(void)
{
    volatile uint32_t *cfg = map_pa(CPUCFG8_PA, 4), *rst = map_pa(RST_START_PA, 4),
                      *bgr = map_pa(RISCV_BGR_PA, 4), *scr = map_pa(to_arm(SCRATCH_E), 8);
    printf("CPUCFG8   0x07050008 = 0x%08x  (bit0=%d, E902 %s)\n", *cfg, *cfg & 1u,
           (*cfg & 1u) ? "running" : "held");
    printf("RST_START 0x07032204 = 0x%08x\n", *rst);
    printf("RISCV_BGR 0x0701021c = 0x%08x  (print only)\n", *bgr);
    printf("scratch   E902 0x4001E000 (ARM 0x0005E000): word0=0x%08x word1=0x%08x\n",
           scr[0], scr[1]);
}

/* hold=1: hold the core in reset (bit0 := 0); hold=0: release it (bit0 := 1) */
static void set_reset(int hold)
{
    volatile uint32_t *cfg = map_pa(CPUCFG8_PA, 4);
    __sync_synchronize(); /* order after any SRAM / RST_START writes */
    if (hold)
        *cfg &= ~1u;
    else
        *cfg |= 1u;
    printf("%s: CPUCFG8 readback = 0x%08x (bit0=%d)\n",
           hold ? "hold" : "release", *cfg, *cfg & 1u);
}

/* word i of the image, last word zero-padded */
static uint32_t word_at(const uint8_t *b, size_t sz, size_t i)
{
    size_t off = 4 * i, n = sz - off < 4 ? sz - off : 4;
    uint32_t w = 0;
    memcpy(&w, b + off, n);
    return w;
}

/* validate image placement at addr; -1 (after printing why) if refused */
static int check_target(uint64_t addr, size_t sz)
{
    size_t rounded = (sz + 3) & ~(size_t)3;
    if (addr % 4u != 0u) {
        fprintf(stderr, "refused: e902_addr 0x%08" PRIx64 " not 4-byte aligned\n", addr);
        return -1;
    }
    if (addr < E902_LO || addr >= E902_HI || addr + rounded > E902_HI) {
        fprintf(stderr, "refused: image [0x%08" PRIx64 ", 0x%08" PRIx64 ")"
                        " outside E902 SRAM 0x40000000..0x40033FFF\n",
                addr, addr + rounded);
        return -1;
    }
    return 0;
}

static uint8_t *read_image(const char *path, size_t *sz_out)
{
    FILE *f = fopen(path, "rb");
    long n;
    uint8_t *buf;

    if (!f) { perror(path); return NULL; }
    fseek(f, 0, SEEK_END);
    n = ftell(f);
    rewind(f);
    if (n <= 0 || (size_t)n > (size_t)IMG_MAX) {
        fprintf(stderr, "refused: %s: %ld bytes (need 1..%u)\n",
                path, n, (unsigned)IMG_MAX);
        fclose(f);
        return NULL;
    }
    buf = malloc((size_t)n);
    if (!buf || fread(buf, 1, (size_t)n, f) != (size_t)n) {
        fprintf(stderr, "%s: read failed\n", path);
        exit(1);
    }
    fclose(f);
    *sz_out = (size_t)n;
    return buf;
}

/* word-wise copy into SRAM, read back, compare; returns mismatch count */
static size_t write_sram(const uint8_t *buf, size_t sz, uint64_t addr)
{
    size_t words = (sz + 3) / 4, i, bad = 0;
    volatile uint32_t *sram = map_pa(to_arm(addr), words * 4);
    for (i = 0; i < words; i++)
        sram[i] = word_at(buf, sz, i);
    __sync_synchronize();
    for (i = 0; i < words; i++)
        if (sram[i] != word_at(buf, sz, i))
            bad++;
    printf("load: %zu bytes -> E902 0x%08" PRIx64 " (ARM 0x%08" PRIx64 "), %zu words: ",
           sz, addr, to_arm(addr), words);
    if (bad)
        printf("verify FAILED, %zu words differ\n", bad);
    else
        printf("verify ok\n");
    return bad;
}

static int cmd_load(const char *path, uint64_t addr)
{
    size_t sz;
    uint8_t *buf = read_image(path, &sz);
    if (!buf || check_target(addr, sz)) { free(buf); return 1; }
    write_sram(buf, sz, addr);
    free(buf);
    return 0;
}

static int cmd_run(const char *path, uint64_t addr)
{
    size_t sz, i;
    uint8_t *buf = read_image(path, &sz);
    volatile uint32_t *scr, *rst;
    uint32_t w0 = 0, prev_w1 = 0;
    int started = 0;

    if (!buf || check_target(addr, sz)) { free(buf); return 1; }
    printf("--- 1: status ---\n");
    print_status();
    scr = map_pa(to_arm(SCRATCH_E), 8);
    printf("WARNING: the next step stops the vendor SCP.  Suspend/poweroff/reboot may\n"
           "hang afterwards; recovery is a POWER CYCLE.  SD card untouched.\n");
    printf("--- 3: hold E902 in reset, wait 50 ms ---\n");
    set_reset(1);
    msleep(50);
    /* only now: 0x4001E000 lies inside the running vendor SCP's own RAM */
    printf("--- 2: clear scratch (core held) ---\n");
    scr[0] = 0;
    scr[1] = 0;
    printf("scratch = 0x%08x 0x%08x\n", scr[0], scr[1]);
    printf("--- 4: load + verify ---\n");
    if (write_sram(buf, sz, addr)) {
        printf("verify failed, E902 left held in reset\n");
        free(buf);
        return 1;
    }
    free(buf);
    printf("--- 5: RST_START := 0x%08" PRIx64 " ---\n", addr);
    rst = map_pa(RST_START_PA, 4);
    *rst = (uint32_t)addr;
    printf("RST_START readback = 0x%08x\n", *rst);
    printf("--- 6: release E902 ---\n");
    set_reset(0);
    printf("--- 7: sample scratch x5, 100 ms apart ---\n");
    for (i = 0; i < 5; i++) {
        uint32_t w1;
        msleep(100);
        w0 = scr[0];
        w1 = scr[1];
        printf("sample %zu: word0=0x%08x word1=0x%08x\n", i, w0, w1);
        if (w0 == MAGIC && w1 > prev_w1)
            started = 1;
        prev_w1 = w1;
    }
    if (started)
        printf("RESULT: E902 restarted from 0x%08" PRIx64 "\n", addr);
    else
        printf("RESULT: no start (word0=0x%08x)\n", w0);
    return 0;
}

int main(int argc, char **argv)
{
    mem_fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (mem_fd < 0) { perror("open /dev/mem (run as root)"); return 1; }
    if (argc == 2 && !strcmp(argv[1], "status")) { print_status(); return 0; }
    if (argc == 2 && !strcmp(argv[1], "hold")) { set_reset(1); return 0; }
    if (argc == 2 && !strcmp(argv[1], "release")) { set_reset(0); return 0; }
    if (argc == 4 && !strcmp(argv[1], "load"))
        return cmd_load(argv[2], strtoull(argv[3], NULL, 0));
    if (argc == 4 && !strcmp(argv[1], "run"))
        return cmd_run(argv[2], strtoull(argv[3], NULL, 0));
    fprintf(stderr, "usage: %s status | hold | release | load <file.bin> <e902_addr>"
                    " | run <file.bin> <e902_addr>\n", argv[0]);
    return 1;
}
