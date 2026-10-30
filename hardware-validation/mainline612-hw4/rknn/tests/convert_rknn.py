#!/usr/bin/env python3
"""Convert the deterministic ONNX model to rk3588 .rknn via RKNN Toolkit2 2.5.0 (fp, no quantization)."""
import os
import sys

from rknn.api import RKNN

ATOL = 2e-2
RTOL = 2e-2

def main():
    asset_dir = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "../assets")
    onnx_path = os.path.join(asset_dir, "rknn_api_test.onnx")
    rknn_path = os.path.join(asset_dir, "rknn_api_test_rk3588.rknn")

    rknn = RKNN(verbose=False)
    print("--> config")
    ret = rknn.config(target_platform="rk3588")   # fp inference, no quantization
    if ret != 0:
        print("config failed", ret); return 1
    print("--> load_onnx", onnx_path)
    ret = rknn.load_onnx(model=onnx_path)
    if ret != 0:
        print("load_onnx failed", ret); return 1
    print("--> build (no do_quantization => fp)")
    ret = rknn.build(do_quantization=False)
    if ret != 0:
        print("build failed", ret); return 1
    ret = rknn.export_rknn(rknn_path)
    if ret != 0:
        print("export failed", ret); return 1
    rknn.release()
    print("exported", rknn_path)
    print("declared tolerances (unchanged): atol=%g rtol=%g" % (ATOL, RTOL))
    return 0

if __name__ == "__main__":
    sys.exit(main())
