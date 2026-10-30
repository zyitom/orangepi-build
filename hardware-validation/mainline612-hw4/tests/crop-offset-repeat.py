import pathlib,subprocess,json,time,os
P=pathlib.Path('/home/orangepi/hw-verify-20261027/remaining/crop-offset');T=pathlib.Path('/run/hw4-crop-offset');T.mkdir(exist_ok=True);os.chown(T,1000,1000)
env=dict(os.environ,CROP_OUTPUT_DIR=str(T),CROP_WRAPPER=os.environ.get('CROP_WRAPPER','/usr/local/bin/with-v4l2-crop'))
start=time.monotonic();count=0
while time.monotonic()-start<600:
 with (T/'last-run.log').open('w') as f:subprocess.run(['python3',str(P/'crop-offset-test.py')],env=env,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=120)
 r=json.loads((T/('result-'+pathlib.Path(env['CROP_WRAPPER']).name+'.json')).read_text());assert r['result']=='PASS',r
 count+=1;(P/'repeat-progress.json').write_text(json.dumps({'elapsed_seconds':round(time.monotonic()-start,2),'rounds':count,'all5cases_exact':True})+'\n')
r={'result':'PASS','requested_seconds':600,'elapsed_seconds':round(time.monotonic()-start,3),'rounds':count,'data_verified_pipeline_runs':5*count,'all5cases_exact':True,'normal_user_hardware_pipelines':True,'temporary_outputs':'tmpfs; original streams and CPU references regenerated/checked each round','scope':'crop checks; independent mixed-soak runner supplies concurrent load when run separately; complete10bits, sourceROI x2/x8, packed-chroma alignment and width622 included'}
(P/'repeat-result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
