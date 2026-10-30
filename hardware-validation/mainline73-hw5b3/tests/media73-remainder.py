import pathlib,subprocess,os,time,json
P=pathlib.Path('/home/orangepi/all-drivers-tests/media73-tests');D=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-media73-remainder');D.mkdir(exist_ok=True);rows=[]
e=os.environ.copy();e.update(IEP_TEST_OUTPUT_DIR='/home/orangepi/t73iep/p',HANTRO_ENCODER_CORE='0',BASE=str(D/'jpeg'))
for name,script in [('iep-positive','iep2-test.sh'),('iep-negative','iep2-negative-short.sh'),('av1','av173.sh'),('jpeg-encode','jpeg73.sh')]:
 print('START',name,flush=True);t=time.monotonic()
 with (D/(name+'.log')).open('w') as f:r=subprocess.run(['bash',str(P/script)],stdout=f,stderr=subprocess.STDOUT,env=e,timeout=120)
 row=dict(test=name,rc=r.returncode,seconds=round(time.monotonic()-t,3));rows.append(row);print(json.dumps(row),flush=True);(D/'progress.json').write_text(json.dumps(rows,indent=2));assert r.returncode==0,row
 assert pathlib.Path('/proc/sys/kernel/tainted').read_text().strip()=='4096'
(D/'result.json').write_text(json.dumps(dict(result='PASS',boot_id=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),checks=rows),indent=2))
