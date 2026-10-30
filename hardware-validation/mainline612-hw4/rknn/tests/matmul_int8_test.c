/* RKNN2.5 matmul API minimal test: INT8xINT8->INT32 on real NPU datapath (RK3588).
 * DIM_M=16 DIM_K=64 DIM_N=32, B normal layout. Every int32 output must exactly match CPU reference. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "rknn_matmul_api.h"

#define DIM_M 16
#define DIM_K 64
#define DIM_N 32
#define NC (DIM_M * DIM_N) /* 512 outputs */

#define CHECK(ret, api)                                                        \
  do {                                                                         \
    if ((ret) != 0) {                                                          \
      fprintf(stderr, "FAIL: %s returned %d at %s:%d\n", api, (ret), __FILE__, \
              __LINE__);                                                       \
      return 1;                                                                \
    }                                                                          \
  } while (0)

static uint32_t lcg_state = 12345u; /* fixed seed */
static int8_t rand_int8(void)
{
  lcg_state = lcg_state * 1103515245u + 12345u;
  return (int8_t)((int)((lcg_state >> 16) & 15u) - 8); /* [-8,7] */
}

int main(int argc, char **argv)
{
  int core = 0;    /* --core DIM_N : 0/1/2, default 0 */
  int repeats = 20; /* --repeat DIM_N */
  for (int i = 1; i + 1 < argc; i++) {
    if (strcmp(argv[i], "--core") == 0) core = atoi(argv[++i]);
    else if (strcmp(argv[i], "--repeat") == 0) repeats = atoi(argv[++i]);
    else { fprintf(stderr, "unknown arg %s\n", argv[i]); return 1; }
  }
  if (core < 0 || core > 2 || repeats < 1) {
    fprintf(stderr, "usage: %s [--core 0|1|2] [--repeat DIM_N]\n", argv[0]);
    return 1;
  }

  rknn_matmul_info info;
  memset(&info, 0, sizeof(info));
  info.M = DIM_M; info.K = DIM_K; info.N = DIM_N; /* all aligned per RK3588 limits */
  info.type = RKNN_INT8_MM_INT8_TO_INT32;
  info.B_layout = RKNN_MM_LAYOUT_NORM; /* 0: normal layout */
  info.B_quant_type = 0;               /* per layer */
  info.AC_layout = RKNN_MM_LAYOUT_NORM;
  info.AC_quant_type = 0;

  rknn_matmul_io_attr io_attr;
  memset(&io_attr, 0, sizeof(io_attr));
  rknn_matmul_ctx ctx;
  CHECK(rknn_matmul_create(&ctx, &info, &io_attr), "rknn_matmul_create");

  rknn_tensor_mem *memA = rknn_create_mem(ctx, io_attr.A.size);
  rknn_tensor_mem *memB = rknn_create_mem(ctx, io_attr.B.size);
  rknn_tensor_mem *memC = rknn_create_mem(ctx, io_attr.C.size);
  if (!memA || !memB || !memC) { fprintf(stderr, "FAIL: rknn_create_mem\n"); return 1; }

  int8_t *A = (int8_t *)memA->virt_addr;
  int8_t *B = (int8_t *)memB->virt_addr;
  int32_t *C = (int32_t *)memC->virt_addr;

  /* fixed-seed inputs */
  for (int i = 0; i < DIM_M * DIM_K; i++) A[i] = rand_int8();
  for (int i = 0; i < DIM_K * DIM_N; i++) B[i] = rand_int8();

  /* CPU exact reference */
  int32_t ref[NC];
  for (int m = 0; m < DIM_M; m++)
    for (int n = 0; n < DIM_N; n++) {
      int32_t s = 0;
      for (int k = 0; k < DIM_K; k++) s += (int32_t)A[m * DIM_K + k] * (int32_t)B[k * DIM_N + n];
      ref[m * DIM_N + n] = s;
    }

  /* sync inputs to device BEFORE binding (B normal layout is captured/converted on binding) */
  CHECK(rknn_mem_sync(ctx, memA, RKNN_MEMORY_SYNC_TO_DEVICE), "rknn_mem_sync A TO_DEVICE");
  CHECK(rknn_mem_sync(ctx, memB, RKNN_MEMORY_SYNC_TO_DEVICE), "rknn_mem_sync B TO_DEVICE");

  CHECK(rknn_matmul_set_io_mem(ctx, memA, &io_attr.A), "set_io_mem A");
  CHECK(rknn_matmul_set_io_mem(ctx, memB, &io_attr.B), "set_io_mem B");
  CHECK(rknn_matmul_set_io_mem(ctx, memC, &io_attr.C), "set_io_mem C");

  rknn_core_mask mask = (core == 0) ? RKNN_NPU_CORE_0 : (core == 1) ? RKNN_NPU_CORE_1 : RKNN_NPU_CORE_2;
  CHECK(rknn_matmul_set_core_mask(ctx, mask), "rknn_matmul_set_core_mask");

  for (int r = 0; r < repeats; r++) {
    /* prefill C with distinct pattern, push to device before each run */
    uint32_t *Cbytes = (uint32_t *)C;
    for (int i = 0; i < NC; i++) Cbytes[i] = 0x7a7a7a7au;
    CHECK(rknn_mem_sync(ctx, memC, RKNN_MEMORY_SYNC_TO_DEVICE), "rknn_mem_sync C TO_DEVICE");

    CHECK(rknn_matmul_run(ctx), "rknn_matmul_run");
    CHECK(rknn_mem_sync(ctx, memC, RKNN_MEMORY_SYNC_FROM_DEVICE), "rknn_mem_sync C FROM_DEVICE");

    for (int i = 0; i < NC; i++) {
      if (C[i] != ref[i]) {
        fprintf(stderr, "FAIL run %d: C[%d] = %d, expected %d\n", r, i, C[i], ref[i]);
        return 1;
      }
    }
  }
  printf("PASS: core %d, %d runs, all %d int32 outputs exact\n", core, repeats, NC);

  int rc = 0;
  rknn_tensor_mem *all_mem[] = { memC, memB, memA };
  for (int i = 0; i < 3; i++) {
    if (rknn_destroy_mem(ctx, all_mem[i]) != 0) { fprintf(stderr,"FAIL: rknn_destroy_mem\n"); rc = 1; }
  }
  if (rknn_matmul_destroy(ctx) != 0) {
    fprintf(stderr, "FAIL: rknn_matmul_destroy\n");
    rc = 1;
  }
  return rc;
}