from pathlib import Path
import json,hashlib,numpy as np,onnxruntime as ort
from rknn.api import RKNN
p=Path(__file__).resolve().parent
sess=ort.InferenceSession(str(p/'mobilenetv2-12.onnx'),providers=['CPUExecutionProvider']);inp=sess.get_inputs()[0]
x=np.random.default_rng(20261029).uniform(-1,1,(1,3,224,224)).astype(np.float32);ref=sess.run(None,{inp.name:x})[0].astype(np.float32)
x.tofile(p/'input_f32.bin');ref.tofile(p/'ref_f32.bin');prob=bool(np.min(ref)>=0 and abs(float(ref.sum())-1)<1e-4)
meta={'input_name':inp.name,'input_shape':list(x.shape),'output_shape':list(ref.shape),'cpu_top1':int(np.argmax(ref)),'cpu_min':float(ref.min()),'cpu_max':float(ref.max()),'cpu_sum':float(ref.sum()),'probability_output':prob,'atol':0.0005 if prob else 0.01,'rtol':0.01 if prob else 0.02,'onnxruntime':ort.__version__,'seed':20261029,'numeric_contract_declared_before_hardware':True}
(p/'reference.json').write_text(json.dumps(meta,indent=2)+'\n');print(json.dumps(meta),flush=True)
r=RKNN(verbose=False)
try:
 assert r.config(target_platform='rk3588')==0
 assert r.load_onnx(model=str(p/'mobilenetv2-12.onnx'))==0
 assert r.build(do_quantization=False)==0
 assert r.export_rknn(str(p/'mobilenetv2_rk3588.rknn'))==0
finally:r.release()
print('CONVERSION_PASS',flush=True)
