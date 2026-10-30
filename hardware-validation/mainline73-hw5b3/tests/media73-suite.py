import pathlib,subprocess,json,os,time,re
D=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-media73');D.mkdir(parents=True,exist_ok=True);P=pathlib.Path('/home/orangepi/all-drivers-tests/media73-tests');rows=[]
base=os.environ.copy();base.update(MEDIA_OUTPUT_DIR=str(D/'extended'),MEDIA_ASSETS_DIR='/home/orangepi/hw-verify-20261027/remaining/media/assets',MEDIA_GST_WRAPPER='/usr/local/bin/with-v4l2-crop',MEDIA_VDPU_DEVICE='fdc38100.video-codec',CROP_OUTPUT_DIR=str(D/'crop-offset'),CROP_WRAPPER='/usr/local/bin/with-v4l2-crop',CROP_SWITCH_RESULT_DIR=str(D/'crop-switch'),IEP_TEST_OUTPUT_DIR=str(D/'iep-positive'),VDEC_CONTROLS_OUTPUT=str(D/'controls'))
for name,args in [('controls',['python3','/home/orangepi/all-drivers-tests/vdec-controls-negative.py']),('extended',['python3',str(P/'media-extended.py'),'execute']),('crop-offset',['python3',str(P/'crop-offset-test.py')]),('crop-switch',['python3',str(P/'crop-switch.py')]),('edge',['python3',str(P/'media-edge.py')]),('iep-positive',['bash',str(P/'iep2-test.sh')]),('iep-negative',['bash',str(P/'iep2-negative.sh')])]:
 print('MEDIA_START',name,flush=True);start=time.monotonic()
 with (D/(name+'.log')).open('w') as f:r=subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,env=base,timeout=240)
 row={'test':name,'returncode':r.returncode,'elapsed_seconds':round(time.monotonic()-start,3),'result':'PASS' if r.returncode==0 else 'FAIL'};rows.append(row);(D/'progress.json').write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps(row),flush=True)
 assert r.returncode==0,name
 assert pathlib.Path('/proc/sys/kernel/tainted').read_text().strip()=='4096'
(D/'result.json').write_text(json.dumps({'result':'PASS','boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'tests':rows},indent=2)+'\n')
