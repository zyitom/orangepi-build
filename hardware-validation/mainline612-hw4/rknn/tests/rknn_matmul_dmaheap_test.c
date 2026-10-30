/* rknn_matmul_dmaheap_test.c — deterministic public C API MatMul validation
 * on rk3588 using IMPORTED Linux DMA-HEAP dma-bufs (zero-copy external memory).
 *
 * A,B,C are allocated by the test itself from /dev/dma_heap/system via
 * DMA_HEAP_IOCTL_ALLOC + mmap (NOT via internal rknn_create_mem NPU-only
 * buffers), CPU accesses are bracketed with DMA_BUF_IOCTL_SYNC START/END,
 * imported with rknn_create_mem_from_fd and attached with
 * rknn_matmul_set_io_mem; rknn_mem_sync used where applicable.
 *
 * Oracle/tolerance declared here, up-front, never changed after failures:
 *   reference = exact fp16 input values accumulated in fp32 on CPU;
 *   per element pass iff |out-ref| <= ATOL + RTOL*|ref| with
 *   ATOL = 2e-2 absolute, RTOL = 2e-2 relative.
 * Every iteration validates: C is NAN-prefilled before each run, and a fresh
 * deterministic input pattern (2 variants) is generated and re-verified per run.
 *
 * usage: rknn_matmul_dmaheap_test [--repeat N] [--core0|--core1|--core2]
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <errno.h>

#include <rknn_api.h>
#include <rknn_matmul_api.h>

#include <linux/dma-heap.h> /* provided isolated uapi header (see README) */

/* Minimal uapi dma-buf sync definitions (kernel <linux/dma-buf.h> absent from
 * the cross sysroot; do NOT add full kernel headers). */
#ifndef DMA_BUF_IOCTL_SYNC
struct dma_buf_sync {
    __u64 flags;
};
#define DMA_BUF_SYNC_READ     (1 << 0)
#define DMA_BUF_SYNC_WRITE    (2 << 0)
#define DMA_BUF_SYNC_RW       (DMA_BUF_SYNC_READ | DMA_BUF_SYNC_WRITE)
#define DMA_BUF_SYNC_START    (0 << 2)
#define DMA_BUF_SYNC_END      (1 << 2)
#define DMA_BUF_BASE          'b'
#define DMA_BUF_IOCTL_SYNC    _IOW(DMA_BUF_BASE, 0, struct dma_buf_sync)
#endif

#define ATOL 2e-2f
#define RTOL 2e-2f

#define MM_M 16
#define MM_K 64   /* 32-byte aligned for fp16 on rk3588 */
#define MM_N 32   /* 16-byte aligned for fp16 on rk3588 */

#ifndef IMPORT_NATIVE_B
#define IMPORT_NATIVE_B 0
#endif
#define N_VARIANTS 2
#define DMA_HEAP_PATH "/dev/dma_heap/system"

static const uint32_t variant_seed[N_VARIANTS] = { 20261028u, 0x9E3779B9u };

static uint32_t lcg_state;
static int cleanup_failed;
static uint32_t lcg(void)
{
    lcg_state = lcg_state * 1664525u + 1013904223u;
    return lcg_state >> 8;
}
static float det_float(void)
{
    /* deterministic float in [-1, 1) */
    return ((float)(lcg() % 2000) - 1000.0f) / 1000.0f;
}
static uint16_t fp32_to_fp16_bits(float f)
{
    _Float16 h = (_Float16)f;
    uint16_t bits;
    memcpy(&bits, &h, 2);
    return bits;
}
static uint64_t align_up(uint64_t v, uint64_t a)
{
    return (v + a - 1) / a * a;
}

/* One imported dma-buf allocation. */
typedef struct {
    int fd;              /* dma-buf fd owned by caller (this test) */
    void *map;           /* mmap of whole dma-buf */
    uint64_t map_len;    /* mmap length (page aligned) */
    rknn_tensor_mem *tm; /* wrapper from rknn_create_mem_from_fd (runtime-owned) */
} ext_buf;

static void dmabuf_cpu_sync(int fd, uint64_t flags)
{
    struct dma_buf_sync s;
    s.flags = flags;
    if (ioctl(fd, DMA_BUF_IOCTL_SYNC, &s) != 0) {
        fprintf(stderr, "DMA_BUF_IOCTL_SYNC(0x%llx) fd=%d: %s\n",
                (unsigned long long)flags, fd, strerror(errno));
        exit(2);
    }
}

static int ext_alloc(ext_buf *b, uint64_t len)
{
    int ret = -1;
    b->fd = -1;
    b->map = MAP_FAILED;
    b->map_len = 0;
    b->tm = NULL;

    int heap = open(DMA_HEAP_PATH, O_RDWR | O_CLOEXEC);
    if (heap < 0) {
        printf("FAIL open %s: %s (errno %d)\n", DMA_HEAP_PATH, strerror(errno), errno);
        return -1;
    }
    struct dma_heap_allocation_data ad;
    memset(&ad, 0, sizeof(ad));
    ad.len = align_up(len, 4096);
    ad.fd_flags = O_RDWR | O_CLOEXEC;
    ad.heap_flags = 0;
    if (ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &ad) != 0) {
        printf("FAIL DMA_HEAP_IOCTL_ALLOC(%llu): %s (errno %d)\n",
               (unsigned long long)ad.len, strerror(errno), errno);
        goto out;
    }
    b->fd = (int)ad.fd;
    b->map_len = ad.len;
    b->map = mmap(NULL, b->map_len, PROT_READ | PROT_WRITE, MAP_SHARED, b->fd, 0);
    if (b->map == MAP_FAILED) {
        printf("FAIL mmap dma-buf fd=%d len=%llu: %s (errno %d)\n",
               b->fd, (unsigned long long)b->map_len, strerror(errno), errno);
        goto out;
    }
    ret = 0;
out:
    close(heap);
    if (ret != 0 && b->fd >= 0) {
        close(b->fd);
        b->fd = -1;
    }
    return ret;
}

/* import into rknn runtime: MUST succeed; never silently fall back */
static int ext_import(rknn_matmul_ctx ctx, ext_buf *b, uint32_t size, const char *name)
{
    b->tm = rknn_create_mem_from_fd(ctx, b->fd, b->map, size, 0);
    if (!b->tm) {
        printf("FAIL rknn_create_mem_from_fd(%s) fd=%d size=%u\n", name, b->fd, size);
        return -1;
    }
    if (b->tm->fd < 0 || !b->tm->virt_addr || b->tm->size < size) {
        printf("FAIL import sanity %s: fd=%d virt=%p size=%u (want>=%u)\n",
               name, b->tm->fd, (void *)b->tm->virt_addr, b->tm->size, size);
        return -1;
    }
    printf("import %s: rknn_tensor_mem{fd=%d size=%u offset=%d flags=0x%x virt=%p phys=0x%llx} "
           "src dma-buf fd=%d map_len=%llu\n",
           name, b->tm->fd, b->tm->size, b->tm->offset, b->tm->flags,
           b->tm->virt_addr, (unsigned long long)b->tm->phys_addr,
           b->fd, (unsigned long long)b->map_len);
    return 0;
}

static void ext_release(rknn_matmul_ctx ctx, ext_buf *b)
{
    /* runtime owns the wrapper; caller owns the original fd/map.
     * Close/munmap only AFTER rknn_destroy_mem. */
    if (b->tm) {
        if (rknn_destroy_mem(ctx, b->tm) < 0) {
            printf("FAIL rknn_destroy_mem\n"); cleanup_failed = 1;
        }
        b->tm = NULL;
    }
    if (b->map != MAP_FAILED && munmap(b->map, b->map_len)) cleanup_failed = 1;
    if (b->fd >= 0 && close(b->fd)) cleanup_failed = 1;
    b->map = MAP_FAILED;
    b->fd = -1;
}

static const char *core_mask_name(rknn_core_mask m)
{
    switch (m) {
    case RKNN_NPU_CORE_0: return "core0";
    case RKNN_NPU_CORE_1: return "core1";
    case RKNN_NPU_CORE_2: return "core2";
    case RKNN_NPU_CORE_AUTO: return "auto";
    default: return "?";
    }
}

int main(int argc, char **argv)
{
    int repeat = 1;
    rknn_core_mask core = RKNN_NPU_CORE_AUTO;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--repeat") && i + 1 < argc) repeat = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--core0")) core = RKNN_NPU_CORE_0;
        else if (!strcmp(argv[i], "--core1")) core = RKNN_NPU_CORE_1;
        else if (!strcmp(argv[i], "--core2")) core = RKNN_NPU_CORE_2;
        else { fprintf(stderr, "usage: %s [--repeat N] [--core0|--core1|--core2]\n", argv[0]); return 64; }
    }
    if (repeat < 1) { fprintf(stderr, "repeat must be >= 1\n"); return 64; }

    int fail = 0;
    int rc;

    static float c_ref[MM_M * MM_N];

    rknn_matmul_info info;
    memset(&info, 0, sizeof(info));
    info.M = MM_M; info.K = MM_K; info.N = MM_N;
    info.type = RKNN_FLOAT16_MM_FLOAT16_TO_FLOAT32;
    info.B_layout = IMPORT_NATIVE_B;      /* normal layout */
    info.B_quant_type = 0;
    info.AC_layout = 0;
    info.AC_quant_type = 0;

    rknn_matmul_io_attr io_attr;
    memset(&io_attr, 0, sizeof(io_attr));
    rknn_matmul_ctx ctx = 0;
    rc = rknn_matmul_create(&ctx, &info, &io_attr);
    if (rc < 0) { printf("FAIL rknn_matmul_create %d\n", rc); return 1; }
    printf("matmul_create OK ctx=%llu C.size=%u\n", (unsigned long long)ctx, io_attr.C.size);

    if (io_attr.A.size < (uint32_t)(MM_M * MM_K * 2) ||
        io_attr.B.size < (uint32_t)(MM_K * MM_N * 2) ||
        io_attr.C.size < (uint32_t)(MM_M * MM_N * 4)) {
        printf("FAIL io_attr sizes too small (A=%u B=%u C=%u)\n",
               io_attr.A.size, io_attr.B.size, io_attr.C.size);
        fail = 1; goto out_ctx;
    }

    {
        ext_buf ba, bb, bc;
        ba.fd = -1; ba.map = MAP_FAILED; ba.map_len = 0; ba.tm = NULL;
        bb.fd = -1; bb.map = MAP_FAILED; bb.map_len = 0; bb.tm = NULL;
        bc.fd = -1; bc.map = MAP_FAILED; bc.map_len = 0; bc.tm = NULL;

        if (ext_alloc(&ba, io_attr.A.size) < 0 ||
            ext_alloc(&bb, io_attr.B.size) < 0 ||
            ext_alloc(&bc, io_attr.C.size) < 0) { fail = 1; goto out_mem; }
        printf("dma_heap alloc OK: A fd=%d len=%llu, B fd=%d len=%llu, C fd=%d len=%llu\n",
               ba.fd, (unsigned long long)ba.map_len,
               bb.fd, (unsigned long long)bb.map_len,
               bc.fd, (unsigned long long)bc.map_len);

        if (ext_import(ctx, &ba, io_attr.A.size, "A") < 0 ||
            ext_import(ctx, &bb, io_attr.B.size, "B") < 0 ||
            ext_import(ctx, &bc, io_attr.C.size, "C") < 0) { fail = 1; goto out_mem; }

        if (rknn_matmul_set_core_mask(ctx, core) < 0) {
            printf("FAIL rknn_matmul_set_core_mask(%s)\n", core_mask_name(core));
            fail = 1; goto out_mem;
        }
        printf("matmul_set_core_mask %s OK\n", core_mask_name(core));

        uint16_t *a_fp16 = (uint16_t *)ba.map;
        uint16_t b_normal[MM_K * MM_N];
        uint16_t *b_fp16 = b_normal;
        float *c_out = (float *)bc.map;

        for (int var = 0; var < N_VARIANTS && !fail; var++) {
            for (int it = 0; it < repeat && !fail; it++) {
                /* fresh deterministic pattern per (variant, iteration) */
                lcg_state = variant_seed[var] ^ ((uint32_t)it * 2654435761u + 1u);

                /* -- CPU writes A,B, bracketed by DMA_BUF_IOCTL_SYNC -- */
                dmabuf_cpu_sync(ba.fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW);
                dmabuf_cpu_sync(bb.fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW);
                for (int i = 0; i < MM_M * MM_K; i++) a_fp16[i] = fp32_to_fp16_bits(det_float());
                for (int i = 0; i < MM_K * MM_N; i++) b_fp16[i] = fp32_to_fp16_bits(det_float());
                /* CPU fp32 reference from the exact fp16 values just written */
                for (int m = 0; m < MM_M; m++)
                    for (int n = 0; n < MM_N; n++) {
                        float acc = 0.0f;
                        for (int k = 0; k < MM_K; k++) {
                            _Float16 ha, hb;
                            memcpy(&ha, &a_fp16[m * MM_K + k], 2);
                            memcpy(&hb, &b_fp16[k * MM_N + n], 2);
                            acc += (float)ha * (float)hb;
                        }
                        c_ref[m * MM_N + n] = acc;
                    }
                if (IMPORT_NATIVE_B) {
                    if (rknn_B_normal_layout_to_native_layout(b_normal, bb.map, MM_K, MM_N, &info) < 0) {
                        printf("FAIL B packing\n"); fail = 1;
                    }
                } else memcpy(bb.map, b_normal, sizeof(b_normal));
                dmabuf_cpu_sync(bb.fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_RW);
                dmabuf_cpu_sync(ba.fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_RW);

                /* producer(CPU) -> consumer(NPU) cache maintenance via runtime API */
                if (rknn_mem_sync(ctx, ba.tm, RKNN_MEMORY_SYNC_TO_DEVICE) < 0 ||
                    rknn_mem_sync(ctx, bb.tm, RKNN_MEMORY_SYNC_TO_DEVICE) < 0) {
                    printf("FAIL rknn_mem_sync TO_DEVICE (variant %d iter %d)\n", var, it);
                    fail = 1; break;
                }

                /* -- NAN-prefill C, bracketed -- */
                dmabuf_cpu_sync(bc.fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW);
                for (int j = 0; j < MM_M * MM_N; j++) c_out[j] = NAN;
                dmabuf_cpu_sync(bc.fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_RW);
                if (rknn_mem_sync(ctx, bc.tm, RKNN_MEMORY_SYNC_TO_DEVICE) < 0) {
                    printf("FAIL rknn_mem_sync C TO_DEVICE (variant %d iter %d)\n", var, it);
                    fail = 1; break;
                }

        if (rknn_matmul_set_io_mem(ctx, ba.tm, &io_attr.A) < 0) {
            printf("FAIL rknn_matmul_set_io_mem A\n"); fail = 1; goto out_mem;
        }
        if (rknn_matmul_set_io_mem(ctx, bb.tm, &io_attr.B) < 0) {
            printf("FAIL rknn_matmul_set_io_mem B\n"); fail = 1; goto out_mem;
        }
        if (rknn_matmul_set_io_mem(ctx, bc.tm, &io_attr.C) < 0) {
            printf("FAIL rknn_matmul_set_io_mem C\n"); fail = 1; goto out_mem;
        }
        printf("set_io_mem A/B/C OK (external dma-heap memory, no internal buffers)\n");


                if (rknn_matmul_run(ctx) < 0) {
                    printf("FAIL rknn_matmul_run (variant %d iter %d)\n", var, it);
                    fail = 1; break;
                }

                /* consumer(NPU) -> producer(CPU) */
                if (rknn_mem_sync(ctx, bc.tm, RKNN_MEMORY_SYNC_FROM_DEVICE) < 0) {
                    printf("FAIL rknn_mem_sync C FROM_DEVICE (variant %d iter %d)\n", var, it);
                    fail = 1; break;
                }
                dmabuf_cpu_sync(bc.fd, DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW);
                float max_abs = 0.0f, max_rel = 0.0f;
                int bad = 0, nonnan = 0;
                for (int i = 0; i < MM_M * MM_N; i++) {
                    if (!isnan(c_out[i])) nonnan++;
                    float e = fabsf(c_out[i] - c_ref[i]);
                    if (e > max_abs) max_abs = e;
                    float rel = e / (fabsf(c_ref[i]) + 1e-12f);
                    if (rel > max_rel) max_rel = rel;
                    if (!(e <= ATOL + RTOL * fabsf(c_ref[i]))) bad = 1;
                }
                dmabuf_cpu_sync(bc.fd, DMA_BUF_SYNC_END | DMA_BUF_SYNC_RW);
                printf("[v%d/iter%d/%s] non_nan=%d/%d max_abs_err=%.6g max_rel_err=%.6g (atol=%g rtol=%g) %s\n",
                       var, it, core_mask_name(core), nonnan, MM_M * MM_N,
                       (double)max_abs, (double)max_rel, (double)ATOL, (double)RTOL,
                       bad ? "FAIL" : "OK");
                if (bad) fail = 1;
            }
        }

out_mem:
        /* caller closes fds/maps AFTER rknn_destroy_mem (inside ext_release) */
        ext_release(ctx, &ba);
        ext_release(ctx, &bb);
        ext_release(ctx, &bc);
    }

out_ctx:
    fail |= cleanup_failed;
    rc = rknn_matmul_destroy(ctx);
    if (rc < 0) { printf("FAIL rknn_matmul_destroy %d\n", rc); fail = 1; }
    else printf("matmul_destroy OK\n");
    printf("%s (core=%s repeat=%d variants=%d)\n",
           fail ? "RESULT: FAIL" : "RESULT: PASS",
           core_mask_name(core), repeat, N_VARIANTS);
    return fail ? 1 : 0;
}
