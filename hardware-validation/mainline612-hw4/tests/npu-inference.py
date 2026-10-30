#!/usr/bin/env python3
"""Compare a real Teflon/Rocket inference with a saved CPU reference."""
import argparse
import hashlib
import json
import pathlib
import time
import numpy as np
from tflite_runtime.interpreter import Interpreter, load_delegate

p = argparse.ArgumentParser()
p.add_argument('mode', choices=['cpu', 'npu'])
p.add_argument('--directory', default='/home/orangepi/hw-verify-20261027/npu-assets')
args = p.parse_args()
d = pathlib.Path(args.directory)
model = d / 'mobilenet_v1_1.0_224_quant.tflite'
delegates = []
if args.mode == 'npu':
    delegates = [load_delegate('/home/orangepi/mesa-rocket-iso/lib/libteflon.so')]
it = Interpreter(model_path=str(model), experimental_delegates=delegates, num_threads=1)
it.allocate_tensors()
inp = it.get_input_details()[0]
out = it.get_output_details()[0]
assert list(inp['shape']) == [1, 224, 224, 3], inp['shape']
assert inp['dtype'] == np.uint8, inp['dtype']
if args.mode == 'cpu':
    y, x = np.indices((224, 224))
    image = np.stack([x % 256, y % 256, (x + 2*y) % 256], axis=-1).astype(np.uint8)[None]
    np.save(d / 'input.npy', image)
else:
    image = np.load(d / 'input.npy')
ops = it._get_ops_details()
delegate_count = sum(op['op_name'] == 'DELEGATE' for op in ops)
if args.mode == 'npu':
    assert delegate_count > 0, 'model did not delegate any graph nodes'
it.set_tensor(inp['index'], image)
start = time.monotonic()
it.invoke()
elapsed = time.monotonic() - start
result = it.get_tensor(out['index'])
np.save(d / (args.mode + '-output.npy'), result)
report = {
    'mode': args.mode,
    'model_sha256': hashlib.sha256(model.read_bytes()).hexdigest(),
    'input_sha256': hashlib.sha256(image.tobytes()).hexdigest(),
    'invoke_ms': elapsed * 1000,
    'delegate_graph_nodes': delegate_count,
    'output_shape': list(result.shape),
    'output_dtype': str(result.dtype),
    'top10': np.argsort(result.reshape(-1))[-10:][::-1].tolist(),
    'maximum_score': int(result.max()),
}
if args.mode == 'npu':
    ref = np.load(d / 'cpu-output.npy')
    assert result.shape == ref.shape and result.dtype == ref.dtype
    diff = np.abs(result.astype(np.int32) - ref.astype(np.int32))
    report['max_absolute_difference'] = int(diff.max())
    report['mean_absolute_difference'] = float(diff.mean())
    report['reference_top1'] = int(ref.argmax())
    report['actual_top1'] = int(result.argmax())
    # Quantized inference may differ slightly in integer rounding.
    assert int(diff.max()) <= 3, report
    assert int(ref.argmax()) == int(result.argmax()), report
    report['output_comparison'] = 'PASS'
(d / (args.mode + '-result.json')).write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2), flush=True)
