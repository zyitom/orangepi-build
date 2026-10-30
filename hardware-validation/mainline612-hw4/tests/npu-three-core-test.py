#!/usr/bin/env python3
import multiprocessing as mp,pathlib,json,time,traceback,os
BASE=pathlib.Path('/home/orangepi/hw-verify-20261027')
OUT=pathlib.Path(os.environ.get('NPU_TEST_OUTPUT_DIR',str(BASE/'npu-core3')))
def worker(n,barrier):
    import numpy as np
    from tflite_runtime.interpreter import Interpreter,load_delegate,OpResolverType
    rec={'worker':n,'pid':os.getpid(),'iterations':10,'tolerance':6,'tolerance_source':'Mesa26.2 test_teflon.cpp TOLERANCE=6','result':'FAIL'}
    try:
        model=str(BASE/'npu-assets/mobilenet_v1_1.0_224_quant.tflite');x=np.load(BASE/'npu-assets/input.npy')
        cpu=Interpreter(model_path=model,num_threads=1,experimental_op_resolver_type=OpResolverType.BUILTIN_REF)
        cpu.allocate_tensors();cpu.set_tensor(cpu.get_input_details()[0]['index'],x);cpu.invoke();ref=cpu.get_tensor(cpu.get_output_details()[0]['index']);del cpu
        hw=Interpreter(model_path=model,num_threads=1,experimental_delegates=[load_delegate('/home/orangepi/mesa-rocket-iso/lib/libteflon.so')])
        hw.allocate_tensors();hw.set_tensor(hw.get_input_details()[0]['index'],x)
        rec['delegate_nodes']=sum(v['op_name']=='DELEGATE' for v in hw._get_ops_details());assert rec['delegate_nodes']>0
        maps=pathlib.Path('/proc/self/maps').read_text();(OUT/f'worker-{n}-maps.txt').write_text(maps)
        assert '/home/orangepi/mesa-rocket-iso/lib/libteflon.so' in maps
        rec['max_difference']=0;rec['invoke_ms']=[]
        barrier.wait(timeout=20)
        for i in range(10):
            start=time.monotonic();hw.invoke();rec['invoke_ms'].append((time.monotonic()-start)*1000)
            y=hw.get_tensor(hw.get_output_details()[0]['index']);diff=int(np.abs(y.astype(np.int32)-ref.astype(np.int32)).max())
            rec['max_difference']=max(rec['max_difference'],diff)
            assert diff<=6 and y.argmax()==ref.argmax(),(diff,int(y.argmax()),int(ref.argmax()))
            if i==9:np.save(OUT/f'worker-{n}-final-output.npy',y)
        del hw
        rec['result']='PASS'
    except BaseException:rec['traceback']=traceback.format_exc()
    (OUT/f'worker-{n}-result.json').write_text(json.dumps(rec,indent=2)+'\n')
    print(json.dumps(rec),flush=True)
    if rec['result']!='PASS':raise SystemExit(2)
if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    ctx=mp.get_context('spawn');barrier=ctx.Barrier(3)
    jobs=[ctx.Process(target=worker,args=(n,barrier)) for n in range(3)]
    for p in jobs:p.start()
    for p in jobs:p.join(45)
    assert all(p.exitcode==0 for p in jobs),[(p.pid,p.exitcode) for p in jobs]
    print('THREE_CONCURRENT_NPU_WORKERS_PASS',flush=True)
