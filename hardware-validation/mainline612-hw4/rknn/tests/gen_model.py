#!/usr/bin/env python3
"""Deterministic ONNX Conv/Relu/GlobalAveragePool/Gemm model + numpy CPU reference.

Declared numeric tolerances (fixed, must NOT be changed after failures):
    ATOL = 2e-2   RTOL = 2e-2
(fpin16-capable NPU inference on rk3588; tolerances chosen generously up front).
"""
import json
import os
import sys

import numpy as np

ATOL = 2e-2
RTOL = 2e-2
SEED = 20261028

import onnx
from onnx import helper, TensorProto


def build_and_save(out_dir):
    rng = np.random.default_rng(SEED)
    N, C, H, W = 1, 4, 16, 16
    OC, K = 8, 3
    FC_OUT = 16

    x = rng.standard_normal((N, C, H, W)).astype(np.float32)
    w = (rng.standard_normal((OC, C, K, K)) * 0.3).astype(np.float32)
    b = (rng.standard_normal(OC) * 0.1).astype(np.float32)
    fw = (rng.standard_normal((FC_OUT, OC)) * 0.3).astype(np.float32)
    fb = (rng.standard_normal(FC_OUT) * 0.1).astype(np.float32)

    # ---- numpy CPU reference ----
    # conv 3x3, pad 1, stride 1 (NCHW)
    xp = np.pad(x, ((0, 0), (0, 0), (1, 1), (1, 1)))
    conv = np.zeros((N, OC, H, W), np.float32)
    for oc in range(OC):
        for i in range(H):
            for j in range(W):
                conv[0, oc, i, j] = np.sum(xp[0, :, i:i + 3, j:j + 3] * w[oc]) + b[oc]
    relu = np.maximum(conv, 0.0)
    gap = relu.mean(axis=(2, 3), keepdims=True)          # (N,OC,1,1)
    flat = gap.reshape(N, OC)
    fc = flat @ fw.T + fb                                 # (N,FC_OUT)

    ref_out = fc.astype(np.float32)

    # ---- ONNX graph ----
    init = [
        helper.make_tensor("conv_w", TensorProto.FLOAT, list(w.shape), w.tobytes(), raw=True),
        helper.make_tensor("conv_b", TensorProto.FLOAT, list(b.shape), b.tobytes(), raw=True),
        helper.make_tensor("fc_w", TensorProto.FLOAT, list(fw.shape), fw.tobytes(), raw=True),
        helper.make_tensor("fc_b", TensorProto.FLOAT, list(fb.shape), fb.tobytes(), raw=True),
        helper.make_tensor("flat_shape", TensorProto.INT64, [2], np.array([N, OC], np.int64).tobytes(), raw=True),
    ]
    node = [
        helper.make_node("Conv", ["x", "conv_w", "conv_b"], ["conv_out"], kernel_shape=[K, K], pads=[1, 1, 1, 1]),
        helper.make_node("Relu", ["conv_out"], ["relu_out"]),
        helper.make_node("GlobalAveragePool", ["relu_out"], ["gap_out"]),
        helper.make_node("Reshape", ["gap_out", "flat_shape"], ["flat_out"]),
        helper.make_node("Gemm", ["flat_out", "fc_w", "fc_b"], ["y"], alpha=1.0, beta=1.0, transB=1),
    ]
    graph = helper.make_graph(
        node, "rknn_api_test_net",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [N, C, H, W])],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, [N, FC_OUT])],
        init)
    m = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    m.ir_version = 8
    onnx.checker.check_model(m)

    os.makedirs(out_dir, exist_ok=True)
    onnx_path = os.path.join(out_dir, "rknn_api_test.onnx")
    with open(onnx_path, "wb") as f:
        f.write(m.SerializeToString())
    x.tofile(os.path.join(out_dir, "input_f32.bin"))
    ref_out.tofile(os.path.join(out_dir, "ref_out_f32.bin"))
    meta = {
        "seed": SEED, "input_shape": [N, C, H, W], "output_shape": [N, FC_OUT],
        "input_bin": "input_f32.bin", "ref_output_bin": "ref_out_f32.bin",
        "atol": ATOL, "rtol": RTOL,
        "sha_model": __import__("hashlib").sha256(open(onnx_path, "rb").read()).hexdigest(),
    }
    with open(os.path.join(out_dir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=2)
    print("wrote", onnx_path)
    print("input", x.shape, "output", ref_out.shape,
          "absmax", float(np.abs(ref_out).max()))
    print("tolerances: atol=%g rtol=%g (FIXED)" % (ATOL, RTOL))


if __name__ == "__main__":
    build_and_save(sys.argv[1] if len(sys.argv) > 1 else "../assets")
