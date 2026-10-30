/* rknn_api_test.c — RK3588 librknnrt C API validation.
 *
 * Checks: rknn_init, version/tensor-attr queries, set_core_mask 0/1/2,
 * repeated float32 inference with rknn_inputs_set + rknn_outputs_get(want_float),
 * comparison vs reference binary, full error-checked cleanup, and a
 * deliberate negative test with an invalid model file.
 *
 * Declared, FIXED tolerances (must not be changed after failures):
 *   ATOL 2e-2f, RTOL 2e-2f.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <rknn_api.h>

#define ATOL 0.01f
#define RTOL 0.02f

static const char *type_name(rknn_tensor_type t)
{
    switch (t) {
    case RKNN_TENSOR_FLOAT32: return "FP32";
    case RKNN_TENSOR_FLOAT16: return "FP16";
    case RKNN_TENSOR_INT8: return "INT8";
    case RKNN_TENSOR_UINT8: return "UINT8";
    case RKNN_TENSOR_INT16: return "INT16";
    case RKNN_TENSOR_INT32: return "INT32";
    default: return "OTHER";
    }
}

static const char *qnt_name(rknn_tensor_qnt_type q)
{
    switch (q) {
    case RKNN_TENSOR_QNT_NONE: return "NONE";
    case RKNN_TENSOR_QNT_DFP: return "DFP";
    case RKNN_TENSOR_QNT_AFFINE_ASYMMETRIC: return "AFFINE_ASYM";
    default: return "OTHER";
    }
}

static const char *core_mask_name(rknn_core_mask m)
{
    switch (m) {
    case RKNN_NPU_CORE_0: return "core0";
    case RKNN_NPU_CORE_1: return "core1";
    case RKNN_NPU_CORE_2: return "core2";
    case RKNN_NPU_CORE_0_1: return "core0_1";
    case RKNN_NPU_CORE_0_1_2: return "core0_1_2";
    case RKNN_NPU_CORE_AUTO: return "auto";
    default: return "?";
    }
}

static uint8_t *read_file(const char *path, uint32_t *out_size)
{
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "cannot open %s\n", path); return NULL; }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (sz <= 0) { fclose(f); return NULL; }
    uint8_t *buf = malloc((size_t)sz);
    if (!buf) { fclose(f); return NULL; }
    if (fread(buf, 1, (size_t)sz, f) != (size_t)sz) {
        free(buf); fclose(f); return NULL;
    }
    fclose(f);
    *out_size = (uint32_t)sz;
    return buf;
}

static int compare_outputs(const float *out, uint32_t n_out, const float *ref,
                           const char *tag)
{
    float max_abs = 0.0f, max_rel = 0.0f;
    for (uint32_t i = 0; i < n_out; i++) {
        float e = fabsf(out[i] - ref[i]);
        if (e > max_abs) max_abs = e;
        float rel = e / (fabsf(ref[i]) + 1e-12f);
        if (rel > max_rel) max_rel = rel;
        if (!(e <= ATOL + RTOL * fabsf(ref[i]))) {
            printf("[%s] FAIL tolerance at [%u]: got %.6g ref %.6g (abs %.6g)\n",
                   tag, i, out[i], ref[i], e);
            return 1;
        }
    }
    printf("[%s] max_abs_err=%.6g max_rel_err=%.6g  (tolerance atol=%g rtol=%g)\n",
           tag, (double)max_abs, (double)max_rel, (double)ATOL, (double)RTOL);
    return 0;
}

static int run_inference(rknn_context ctx, const uint8_t *in_buf, uint32_t in_size,
                         const float *ref, uint32_t n_ref, const char *tag)
{
    rknn_input inputs[1];
    memset(inputs, 0, sizeof(inputs));
    inputs[0].index = 0;
    inputs[0].buf = (void *)in_buf;
    inputs[0].size = in_size;
    inputs[0].pass_through = 0;
    inputs[0].type = RKNN_TENSOR_FLOAT32;
    inputs[0].fmt = RKNN_TENSOR_NCHW;
    int ret = rknn_inputs_set(ctx, 1, inputs);
    if (ret < 0) { printf("[%s] FAIL rknn_inputs_set %d\n", tag, ret); return 1; }

    ret = rknn_run(ctx, NULL);
    if (ret < 0) { printf("[%s] FAIL rknn_run %d\n", tag, ret); return 1; }

    rknn_output outputs[1];
    memset(outputs, 0, sizeof(outputs));
    outputs[0].want_float = 1;
    outputs[0].is_prealloc = 0;
    outputs[0].index = 0;
    ret = rknn_outputs_get(ctx, 1, outputs, NULL);
    if (ret < 0) { printf("[%s] FAIL rknn_outputs_get %d\n", tag, ret); return 1; }

    int mismatch = 0;
    if (outputs[0].size != n_ref * (uint32_t)sizeof(float)) {
        printf("[%s] FAIL output size %u != expected %u\n", tag,
               outputs[0].size, n_ref * (uint32_t)sizeof(float));
        mismatch = 1;
    } else {
        mismatch = compare_outputs((const float *)outputs[0].buf,
                                   n_ref, ref, tag);
        const char *dump = getenv("RKNN_DUMP_OUTPUT");
        if (dump) {
            FILE *f = fopen(dump, "wb");
            if (!f) mismatch = 1;
            else { if (fwrite(outputs[0].buf, 1, outputs[0].size, f) != outputs[0].size) mismatch = 1; if (fclose(f)) mismatch = 1; }
        }
    }
    ret = rknn_outputs_release(ctx, 1, outputs);
    if (ret < 0) { printf("[%s] FAIL rknn_outputs_release %d\n", tag, ret); mismatch = 1; }
    return mismatch;
}

int main(int argc, char **argv)
{
    const char *usage =
        "usage: %s <model.rknn> <input_f32.bin> <ref_out_f32.bin>\n"
        "       [--repeat N] [--core 0|1|2|0_1|0_1_2|auto] [--negative]\n";
    if (argc < 4) { fprintf(stderr, usage, argv[0]); return 64; }
    const char *model_path = argv[1];
    const char *input_path = argv[2];
    const char *ref_path = argv[3];
    int repeat = 1;
    rknn_core_mask core = RKNN_NPU_CORE_AUTO;
    int negative = 0;

    for (int i = 4; i < argc; i++) {
        if (!strcmp(argv[i], "--repeat") && i + 1 < argc) {
            repeat = atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--core") && i + 1 < argc) {
            const char *c = argv[++i];
            if (!strcmp(c, "0")) core = RKNN_NPU_CORE_0;
            else if (!strcmp(c, "1")) core = RKNN_NPU_CORE_1;
            else if (!strcmp(c, "2")) core = RKNN_NPU_CORE_2;
            else if (!strcmp(c, "0_1")) core = RKNN_NPU_CORE_0_1;
            else if (!strcmp(c, "0_1_2")) core = RKNN_NPU_CORE_0_1_2;
            else if (!strcmp(c, "auto")) core = RKNN_NPU_CORE_AUTO;
            else { fprintf(stderr, "invalid core '%s'\n", c); return 64; }
        } else if (!strcmp(argv[i], "--negative")) {
            negative = 1;
        } else {
            fprintf(stderr, usage, argv[0]);
            return 64;
        }
    }
    if (repeat < 1) { fprintf(stderr, "repeat must be >= 1\n"); return 64; }

    int fail = 0;

    /* ---------- negative test: rknn_init must reject invalid model ---------- */
    if (negative) {
        printf("[negative] rknn_init on truncated garbage file must fail\n");
        unsigned char garbage[256] = "RKNN-GARBAGE-NOT-A-MODEL";
        rknn_context bad_ctx = 0;
        int ret = rknn_init(&bad_ctx, garbage, sizeof(garbage), 0, NULL);
        if (ret == RKNN_SUCC) {
            printf("[negative] FAIL rknn_init accepted invalid model (ctx=%llu)\n",
                   (unsigned long long)bad_ctx);
            rknn_destroy(bad_ctx);
            return 1;
        }
        printf("[negative] OK rknn_init rejected invalid model, ret=%d\n", ret);
        /* also expect rknn_run on an invalid (zero) context to fail */
        ret = rknn_run((rknn_context)0, NULL);
        if (ret == RKNN_SUCC) {
            printf("[negative] FAIL rknn_run on zero ctx succeeded\n"); return 1;
        }
        printf("[negative] OK rknn_run on zero ctx rejected, ret=%d\n", ret);
        printf("[negative] PASS\n");
        return 0;
    }

    /* ---------- load model ---------- */
    uint32_t model_size = 0;
    uint8_t *model_data = read_file(model_path, &model_size);
    if (!model_data) { printf("FAIL read model %s\n", model_path); return 1; }

    rknn_context ctx = 0;
    int ret = rknn_init(&ctx, model_data, model_size, 0, NULL);
    free(model_data);
    if (ret < 0) { printf("FAIL rknn_init %d\n", ret); return 1; }
    printf("rknn_init OK (ctx=%llu, model %u bytes)\n",
           (unsigned long long)ctx, model_size);

    /* ---------- version query ---------- */
    rknn_sdk_version ver;
    memset(&ver, 0, sizeof(ver));
    ret = rknn_query(ctx, RKNN_QUERY_SDK_VERSION, &ver, sizeof(ver));
    if (ret < 0) { printf("FAIL query SDK_VERSION %d\n", ret); fail = 1; }
    else printf("sdk_version: api=%s driver=%s\n", ver.api_version, ver.drv_version);

    /* ---------- io num ---------- */
    rknn_input_output_num io_num;
    memset(&io_num, 0, sizeof(io_num));
    ret = rknn_query(ctx, RKNN_QUERY_IN_OUT_NUM, &io_num, sizeof(io_num));
    if (ret < 0) { printf("FAIL query IN_OUT_NUM %d\n", ret); fail = 1; }
    else printf("io_num: in=%u out=%u\n", io_num.n_input, io_num.n_output);
    if (io_num.n_input < 1 || io_num.n_output < 1) {
        printf("FAIL expected >=1 input and output\n"); fail = 1;
    }

    /* ---------- tensor attrs ---------- */
    rknn_tensor_attr in_attr;
    memset(&in_attr, 0, sizeof(in_attr));
    in_attr.index = 0;
    ret = rknn_query(ctx, RKNN_QUERY_INPUT_ATTR, &in_attr, sizeof(in_attr));
    if (ret < 0) { printf("FAIL query INPUT_ATTR %d\n", ret); fail = 1; }
    else {
        printf("input[0]: name=%s n_dims=%u dims=[", in_attr.name, in_attr.n_dims);
        for (uint32_t d = 0; d < in_attr.n_dims; d++)
            printf("%u%s", in_attr.dims[d], d + 1 < in_attr.n_dims ? "," : "");
        printf("] n_elems=%u size=%u type=%s qnt=%s\n", in_attr.n_elems,
               in_attr.size,
               type_name(in_attr.type), qnt_name(in_attr.qnt_type));
    }

    rknn_tensor_attr out_attr;
    memset(&out_attr, 0, sizeof(out_attr));
    out_attr.index = 0;
    ret = rknn_query(ctx, RKNN_QUERY_OUTPUT_ATTR, &out_attr, sizeof(out_attr));
    if (ret < 0) { printf("FAIL query OUTPUT_ATTR %d\n", ret); fail = 1; }
    else {
        printf("output[0]: name=%s n_dims=%u n_elems=%u size=%u type=%s\n",
               out_attr.name, out_attr.n_dims, out_attr.n_elems, out_attr.size,
               type_name(out_attr.type));
    }

    /* ---------- input/reference data ---------- */
    uint32_t in_size = 0, ref_size = 0;
    uint8_t *in_buf = read_file(input_path, &in_size);
    float *ref = (float *)read_file(ref_path, &ref_size);
    if (!in_buf || !ref) { printf("FAIL read input/ref\n"); fail = 1; goto cleanup; }
    if (in_size != in_attr.n_elems * sizeof(float)) {
        printf("FAIL input bin %u bytes != model input %u bytes\n",
               in_size, in_attr.n_elems * (unsigned)sizeof(float));
        fail = 1; goto cleanup;
    }

    /* ---------- core mask ---------- */
    ret = rknn_set_core_mask(ctx, core);
    if (ret < 0) {
        printf("FAIL rknn_set_core_mask(%s) %d\n", core_mask_name(core), ret);
        fail = 1; goto cleanup;
    }
    printf("set_core_mask %s OK\n", core_mask_name(core));

    /* ---------- repeated inference ---------- */
    uint32_t n_ref = ref_size / (uint32_t)sizeof(float);
    for (int i = 0; i < repeat; i++) {
        char tag[32];
        snprintf(tag, sizeof(tag), "iter%d/%s", i, core_mask_name(core));
        if (run_inference(ctx, in_buf, in_size, ref, n_ref, tag)) fail = 1;
    }

cleanup:
    free(in_buf);
    free(ref);
    ret = rknn_destroy(ctx);
    if (ret < 0) { printf("FAIL rknn_destroy %d\n", ret); fail = 1; }
    else printf("rknn_destroy OK\n");

    printf("%s (core=%s repeat=%d)\n", fail ? "RESULT: FAIL" : "RESULT: PASS",
           core_mask_name(core), repeat);
    return fail ? 1 : 0;
}
