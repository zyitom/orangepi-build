#!/usr/bin/env python3
"""Run Mesa's quantized test models with its published test tolerance (6).
Original hand-written MobileNet maxdiff<=3 check is retained in separate evidence.
"""
import argparse,hashlib,json,pathlib,time
import numpy as np
from tflite_runtime.interpreter import Interpreter,load_delegate,OpResolverType
p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--full-only',action='store_true');a=p.parse_args()
base=pathlib.Path('/home/orangepi/hw-verify-20261027');out=pathlib.Path(a.out);out.mkdir(parents=True,exist_ok=True)
TOLERANCE=6 # Mesa26.2 src/gallium/targets/teflon/test_teflon.cpp line23
models=sorted((base/'npu-mesa-models').glob('[0-9][0-9][0-9].tflite')) if not a.full_only else []
models += [base/'npu-assets/mobilenet_v1_1.0_224_quant.tflite']
results=[]
for model in models:
    ref=Interpreter(model_path=str(model),num_threads=1,experimental_op_resolver_type=OpResolverType.BUILTIN_REF)
    hw=Interpreter(model_path=str(model),experimental_delegates=[load_delegate('/home/orangepi/mesa-rocket-iso/lib/libteflon.so')],num_threads=1)
    ref.allocate_tensors();hw.allocate_tensors()
    rng=np.random.default_rng(4)
    for detail in ref.get_input_details():
        shape=tuple(detail['shape']);dt=detail['dtype']
        if model.name.startswith('mobilenet_'):
            value=np.load(base/'npu-assets/input.npy')
        elif np.issubdtype(dt,np.integer):
            limits=np.iinfo(dt);lo=max(limits.min,-128);hi=min(limits.max,255)
            value=rng.integers(lo,hi+1,size=shape,dtype=dt)
        else:value=rng.uniform(-1,1,size=shape).astype(dt)
        ref.set_tensor(detail['index'],value);hw.set_tensor(detail['index'],value)
    ops=hw._get_ops_details();delegates=sum(x['op_name']=='DELEGATE' for x in ops)
    ref.invoke();start=time.monotonic();hw.invoke();ms=(time.monotonic()-start)*1000
    maxdiff=0;totaldiff=0;count=0;top1same=True
    for i,(rd,hd) in enumerate(zip(ref.get_output_details(),hw.get_output_details())):
        x=ref.get_tensor(rd['index']);y=hw.get_tensor(hd['index']);assert x.shape==y.shape and x.dtype==y.dtype
        diff=np.abs(x.astype(np.float64)-y.astype(np.float64));maxdiff=max(maxdiff,float(diff.max()));totaldiff+=float(diff.sum());count+=diff.size
        np.save(out/(model.stem+f'-cpu-ref-{i}.npy'),x);np.save(out/(model.stem+f'-npu-{i}.npy'),y)
        if model.name.startswith('mobilenet_'):top1same=bool(x.argmax()==y.argmax())
    rec={'model':model.name,'sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'delegate_graph_nodes':delegates,'invoke_ms':ms,'max_abs_difference':maxdiff,'mean_abs_difference':totaldiff/count,'tolerance':TOLERANCE,'top1_same':top1same,'status':'PASS' if maxdiff<=TOLERANCE and top1same else 'FAIL'}
    if delegates==0:rec['status']='CPU_ONLY_NOT_ACCELERATED'
    results.append(rec);print(json.dumps(rec),flush=True)
    (out/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    del ref,hw
    if rec['status']=='FAIL':raise SystemExit(2)
passed=[r for r in results if r['status']=='PASS'];assert passed
print('SUITE_PASS_ACCELERATED_MODELS',len(passed),'CPU_ONLY',sum(r['status']=='CPU_ONLY_NOT_ACCELERATED' for r in results),flush=True)
