#!/usr/bin/env python3
"""RKNNLite (rknn-toolkit-lite2 2.5.0) inference on the BOARD (rk3588, aarch64 only).

Runs the .rknn model, validates against reference binary with the declared,
fixed tolerances. Isolated imports: relies only on the rknnlite package that
ships on the board's system python (or RK358x OS image); no host packages.

Usage (on board):
  python3 rknnlite_test.py <model.rknn> <input_f32.bin> <ref_out_f32.bin> [--repeat N]

Exit code 0 only if all outputs match within atol=2e-2 / rtol=2e-2.
"""
import argparse
import os
import struct
import sys

ATOL = 2e-2   # fixed, do not change after failures
RTOL = 2e-2   # fixed, do not change after failures

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model"); ap.add_argument("input"); ap.add_argument("ref")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--core", type=int, default=0, choices=[0, 1, 2],
                    help="NPU core: 0/1/2")
    args = ap.parse_args()

    # isolated import path: rknn-toolkit-lite2 lives in system site-packages on board
    sys.path.insert(0, "/usr/lib/python3/dist-packages")
    from rknnlite.api import RKNNLite

    with open(args.input, "rb") as f:
        x = f.read()
    with open(args.ref, "rb") as f:
        ref = f.read()

    rknn = RKNNLite()
    ret = rknn.load_rknn(args.model)
    if ret != 0:
        print("FAIL load_rknn", ret); return 1
    core = {0: RKNNLite.NPU_CORE_0, 1: RKNNLite.NPU_CORE_1, 2: RKNNLite.NPU_CORE_2}[args.core]
    ret = rknn.init_runtime(core_mask=core)
    if ret != 0:
        print("FAIL init_runtime", ret); return 1

    import numpy as np
    xin = np.frombuffer(x, dtype=np.float32).reshape(1, 4, 16, 16)
    last = None
    for i in range(args.repeat):
        last = rknn.inference(inputs=[xin], data_format=["nchw"])
        if last is None or len(last) != 1:
            print("FAIL inference at iter", i); rknn.release(); return 1
        ref_iter = np.frombuffer(ref, dtype=np.float32)
        if not np.allclose(last[0].reshape(-1), ref_iter, atol=ATOL, rtol=RTOL):
            print("FAIL tolerance at iter", i); rknn.release(); return 2
    out = last[0].astype(np.float32).reshape(-1)

    refv = np.frombuffer(ref, dtype=np.float32)
    if out.shape[0] != refv.shape[0]:
        print("FAIL size mismatch", out.shape, refv.shape); return 1
    err = np.abs(out - refv)
    ok = err <= (ATOL + RTOL * np.abs(refv))
    print("repeat=%d core=%d  max_abs_err=%.6g  max_rel_err=%.6g" %
          (args.repeat, args.core, float(err.max()),
           float((err / (np.abs(refv) + 1e-12)).max())))
    rknn.release()
    if not ok.all():
        print("FAIL tolerance check"); return 2
    print("PASS (atol=%g rtol=%g)" % (ATOL, RTOL))
    return 0

if __name__ == "__main__":
    sys.exit(main())
