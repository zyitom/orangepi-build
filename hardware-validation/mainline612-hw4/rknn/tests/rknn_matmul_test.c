/* rknn_matmul_test.c — independent genuine NPU MatMul API numeric test (rk3588).
 *
 * FP16(A) x FP16(B) -> FP32(C) via rknn_matmul_api on the NPU, compared
 * against an in-test float32 CPU reference with fixed, declared tolerances:
 *   ATOL 2e-2f, RTOL 2e-2f (same as the model test; NOT changed after failures).
 * Data is deterministic (fixed-seed LCG), no files needed.
 *
 * usage: rknn_matmul_test [--repeat N] [--core 0|1|2|auto]
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <rknn_api.h>
#include <rknn_matmul_api.h>

#define ATOL 2e-2f
#define RTOL 2e-2f

#define MM_M 16
#define MM_K 64   /* 32-byte aligned for fp16 on rk3588 */
#define MM_N 32   /* 16-byte aligned for fp16 on rk3588 */

static uint32_t lcg_state = 20261028u;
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
    /* simple exact-ish conversion for values in [-2, 2]: use compiler builtin */
    _Float16 h = (_Float16)f;
    uint16_t bits;
    memcpy(&bits, &h, 2);
    return bits;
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
        else if (!strcmp(argv[i], "--core") && i + 1 < argc) {
            const char *c = argv[++i];
            if (!strcmp(c, "0")) core = RKNN_NPU_CORE_0;
            else if (!strcmp(c, "1")) core = RKNN_NPU_CORE_1;
            else if (!strcmp(c, "2")) core = RKNN_NPU_CORE_2;
            else if (!strcmp(c, "auto")) core = RKNN_NPU_CORE_AUTO;
            else { fprintf(stderr, "invalid core '%s'\n", c); return 64; }
        } else { fprintf(stderr, "usage: %s [--repeat N] [--core 0|1|2|auto]\n", argv[0]); return 64; }
    }
    if (repeat < 1) { fprintf(stderr, "repeat must be >= 1\n"); return 64; }

    int fail = 0;

    /* deterministic inputs in fp16 */
    static float a_f32[MM_M * MM_K], b_f32[MM_K * MM_N], c_ref[MM_M * MM_N];
    static uint16_t a_fp16[MM_M * MM_K], b_fp16[MM_K * MM_N];
    for (int i = 0; i < MM_M * MM_K; i++) { a_f32[i] = det_float(); a_fp16[i] = fp32_to_fp16_bits(a_f32[i]); }
    for (int i = 0; i < MM_K * MM_N; i++) { b_f32[i] = det_float(); b_fp16[i] = fp32_to_fp16_bits(b_f32[i]); }
    /* CPU reference: exact fp16 values accumulated in fp32 */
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

    rknn_matmul_info info;
    memset(&info, 0, sizeof(info));
    info.M = MM_M; info.K = MM_K; info.N = MM_N;
    info.type = RKNN_FLOAT16_MM_FLOAT16_TO_FLOAT32;
    info.B_layout = 0;      /* normal layout */
    info.B_quant_type = 0;
    info.AC_layout = 0;
    info.AC_quant_type = 0;

    rknn_matmul_io_attr io_attr;
    memset(&io_attr, 0, sizeof(io_attr));
    rknn_matmul_ctx ctx = 0;
    int ret = rknn_matmul_create(&ctx, &info, &io_attr);
    if (ret < 0) { printf("FAIL rknn_matmul_create %d\n", ret); return 1; }
    printf("matmul_create OK ctx=%llu  A(%u dims:", (unsigned long long)ctx, io_attr.A.n_dims);
    for (uint32_t d = 0; d < io_attr.A.n_dims; d++) printf(" %u", io_attr.A.dims[d]);
    printf(") B(");
    for (uint32_t d = 0; d < io_attr.B.n_dims; d++) printf(" %u", io_attr.B.dims[d]);
    printf(") C(");
    for (uint32_t d = 0; d < io_attr.C.n_dims; d++) printf(" %u", io_attr.C.dims[d]);
    printf(") C.size=%u\n", io_attr.C.size);

    rknn_tensor_mem *mem_a = rknn_create_mem(ctx, io_attr.A.size);
    rknn_tensor_mem *mem_b = rknn_create_mem(ctx, io_attr.B.size);
    rknn_tensor_mem *mem_c = rknn_create_mem(ctx, io_attr.C.size);
    if (!mem_a || !mem_b || !mem_c) {
        printf("FAIL rknn_create_mem\n"); fail = 1; goto out;
    }
    if (io_attr.A.size < sizeof(a_fp16) || io_attr.B.size < sizeof(b_fp16) ||
        io_attr.C.size < sizeof(c_ref)) { fail = 1; goto out; }
    memcpy(mem_a->virt_addr, a_fp16, sizeof(a_fp16));
    memcpy(mem_b->virt_addr, b_fp16, sizeof(b_fp16));

    if (rknn_mem_sync(ctx, mem_a, RKNN_MEMORY_SYNC_TO_DEVICE) < 0 ||
        rknn_mem_sync(ctx, mem_b, RKNN_MEMORY_SYNC_TO_DEVICE) < 0) { fail = 1; goto out; }

    ret = rknn_matmul_set_io_mem(ctx, mem_a, &io_attr.A);
    if (ret < 0) { printf("FAIL set_io_mem A %d\n", ret); fail = 1; goto out; }
    ret = rknn_matmul_set_io_mem(ctx, mem_b, &io_attr.B);
    if (ret < 0) { printf("FAIL set_io_mem B %d\n", ret); fail = 1; goto out; }
    ret = rknn_matmul_set_io_mem(ctx, mem_c, &io_attr.C);
    if (ret < 0) { printf("FAIL set_io_mem C %d\n", ret); fail = 1; goto out; }

    ret = rknn_matmul_set_core_mask(ctx, core);
    if (ret < 0) { printf("FAIL matmul_set_core_mask(%s) %d\n", core_mask_name(core), ret); fail = 1; goto out; }
    printf("matmul_set_core_mask %s OK\n", core_mask_name(core));

    for (int it = 0; it < repeat; it++) {
        for (int j = 0; j < MM_M * MM_N; j++) ((float *)mem_c->virt_addr)[j] = NAN;
        if (rknn_mem_sync(ctx, mem_c, RKNN_MEMORY_SYNC_TO_DEVICE) < 0) { fail = 1; break; }
        ret = rknn_matmul_run(ctx);
        if (ret < 0) { printf("FAIL rknn_matmul_run %d (iter %d)\n", ret, it); fail = 1; break; }
        if (rknn_mem_sync(ctx, mem_c, RKNN_MEMORY_SYNC_FROM_DEVICE) < 0) { fail = 1; break; }
        {
            const float *out = (const float *)mem_c->virt_addr;
            float max_abs = 0.0f, max_rel = 0.0f;
            int bad = 0;
            for (int i = 0; i < MM_M * MM_N; i++) {
                float e = fabsf(out[i] - c_ref[i]);
                if (e > max_abs) max_abs = e;
                float rel = e / (fabsf(c_ref[i]) + 1e-12f);
                if (rel > max_rel) max_rel = rel;
                if (!(e <= ATOL + RTOL * fabsf(c_ref[i]))) bad = 1;
            }
            printf("[iter%d/%s] max_abs_err=%.6g max_rel_err=%.6g (atol=%g rtol=%g) %s\n",
                   it, core_mask_name(core), (double)max_abs, (double)max_rel,
                   (double)ATOL, (double)RTOL, bad ? "FAIL" : "OK");
            if (bad) fail = 1;
        }
    }

out:
    if (mem_a && rknn_destroy_mem(ctx, mem_a) < 0) fail = 1;
    if (mem_b && rknn_destroy_mem(ctx, mem_b) < 0) fail = 1;
    if (mem_c && rknn_destroy_mem(ctx, mem_c) < 0) fail = 1;
    ret = rknn_matmul_destroy(ctx);
    if (ret < 0) { printf("FAIL rknn_matmul_destroy %d\n", ret); fail = 1; }
    else printf("matmul_destroy OK\n");
    printf("%s (core=%s repeat=%d)\n", fail ? "RESULT: FAIL" : "RESULT: PASS",
           core_mask_name(core), repeat);
    return fail ? 1 : 0;
}
