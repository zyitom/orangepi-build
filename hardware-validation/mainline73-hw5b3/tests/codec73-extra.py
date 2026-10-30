from pathlib import Path
import subprocess,json,os,struct,hashlib
D=Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-codec73-extra');D.mkdir(exist_ok=False);os.chown(D,1000,1000);rows=[]
for name in ['vp8','mpeg2','h264']:
 def irq():return sum(sum(map(int,l.split()[1:9])) for l in Path('/proc/interrupts').read_text().splitlines() if 'fdb50000.video-codec' in l)
 before=irq();r=subprocess.run(['bash','/home/orangepi/all-drivers-tests/additional73-tests/'+name+'73.sh'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=50);(D/(name+'.log')).write_text(r.stdout);di=irq()-before;print(name,r.returncode,di,flush=True);assert r.returncode==0 and di==3;rows.append({'codec':name,'result':'PASS','irq_delta':di})
# Existing strict FP32 oracle remains unchanged. Preserve all1000 outputs.
P=Path('/home/orangepi/rknn250-iso/tests/mobilenetv2');out=[];ref=struct.unpack('<1000f',(P/'ref_f32.bin').read_bytes())
for core in range(3):
 f=D/f'mobilenet-core{core}.f32';r=subprocess.run(['runuser','-u','orangepi','--','env','RKNN_DUMP_OUTPUT='+str(f),'/usr/local/bin/with-rknn',str(P/'rknn_mobilenet_test'),str(P/'mobilenetv2_rk3588.rknn'),str(P/'input_f32.bin'),str(P/'ref_f32.bin'),'--repeat','1','--core',str(core)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=60);(D/f'mobilenet-core{core}.log').write_text(r.stdout)
 assert r.returncode==1 and 'FAIL tolerance' in r.stdout,r.stdout;v=f.read_bytes();assert len(v)==4000;out.append(v)
vals=struct.unpack('<1000f',out[0]);bad=[i for i,(a,b) in enumerate(zip(vals,ref)) if abs(a-b)>.01+.02*abs(b)];assert len(bad)==2,bad;assert out[0]==out[1]==out[2]
lim={'status':'KNOWN_STRICT_ORACLE_FAILURE','bad_elements':bad,'out_of':1000,'all_three_cores_bitwise_equal':True,'max_abs_error':max(abs(a-b) for a,b in zip(vals,ref)),'top1_npu':max(range(1000),key=lambda i:vals[i]),'top1_ref':max(range(1000),key=lambda i:ref[i]),'atol':.01,'rtol':.02,'tolerance_changed':False,'interpretation':'same pre-existing FP16 conversion/simulator limitation; does not qualify model FP32 numerical accuracy'}
(D/'result.json').write_text(json.dumps({'result':'PASS_FOR_CODEC_TESTS_WITH_MODEL_LIMITATION','boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'codec_tests':rows,'mobilenetv2':lim},indent=2));print(json.dumps(lim),flush=True)
