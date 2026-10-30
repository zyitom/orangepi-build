from pathlib import Path
import numpy as np,json
from rknn.api import RKNN
p=Path(__file__).resolve().parent;r=RKNN(verbose=False);x=np.fromfile(p/'input_f32.bin',dtype=np.float32).reshape(1,3,224,224);ref=np.fromfile(p/'ref_f32.bin',dtype=np.float32)
try:
 assert r.config(target_platform='rk3588',optimization_level=0)==0
 assert r.load_onnx(model=str(p/'mobilenetv2-12.onnx'))==0
 assert r.build(do_quantization=False)==0
 assert r.export_rknn(str(p/'mobilenetv2_opt0_rk3588.rknn'))==0
 assert r.init_runtime()==0
 o=r.inference(inputs=[x],data_format=['nchw'])[0].reshape(-1).astype(np.float32);o.tofile(p/'simulator-opt0.bin');e=abs(o-ref);report={'max_abs_error':float(e.max()),'mean_abs_error':float(e.mean()),'top1':int(o.argmax()),'original_contract_pass':bool(np.all(e<=0.01+0.02*abs(ref)))};(p/'simulator-opt0.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
finally:r.release()
