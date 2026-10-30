#!/usr/bin/env python3
"""JPEG baseline range/size checks and explicit unsupported-profile probes."""
import json,os,pathlib,subprocess,re
from PIL import Image
P=pathlib.Path('/home/orangepi/hw-verify-20261027/remaining/media-edge');P.mkdir(parents=True,exist_ok=True)
os.chown(P,1000,1000)
def call(args,log,timeout=60):
 with (P/log).open('w') as f:return subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,timeout=timeout).returncode
def irq(label):
 return sum(sum(map(int,l.split()[1:9])) for l in pathlib.Path('/proc/interrupts').read_text().splitlines() if label in l)
def decode(name,w,h,fmt):
 return call(['runuser','-u','orangepi','--','/usr/local/bin/with-mpp','timeout','15','/home/orangepi/mpp-native-iso/bin/mpi_dec_test','-i',str(P/(name+'.jpg')),'-o',str(P/(name+'.raw')),'-w',str(w),'-h',str(h),'-t','8','-f',str(fmt),'-n','1'],name+'.log',20)
results=[]
# Keep dimensions MCU aligned, so this test checks native samples without any
# implicit CPU colorspace conversion or guesses about padded capture layout.
for name,w,h,sub,fmt,cpu_fmt,denom in [('420-640',640,480,2,0,'yuvj420p',4),('420-1536',1536,1024,2,0,'yuvj420p',4),('422-640',640,480,1,2,'yuvj422p',2),('444-640',640,480,0,15,'yuvj444p',1)]:
 rgb=bytes(c for y in range(h) for x in range(w) for c in ((x*3+y)%256,(x+y*2)%256,(x*2+y*3)%256))
 Image.frombytes('RGB',(w,h),rgb).save(P/(name+'.jpg'),quality=90,subsampling=sub,progressive=False)
 assert call(['ffmpeg','-hide_banner','-v','error','-y','-hwaccel','none','-threads','1','-c:v','mjpeg','-i',str(P/(name+'.jpg')),'-frames:v','1','-pix_fmt',cpu_fmt,'-f','rawvideo',str(P/(name+'.cpu'))],name+'-cpu.log')==0
 b=(P/(name+'.cpu')).read_bytes();n=w*h;ch=n//denom;ref=(b[:n]+bytes(c for pair in zip(b[n:n+ch],b[n+ch:n+2*ch]) for c in pair)) if denom==4 else b
 before=irq('fdb90000.jpegd');rc=decode(name,w,h,fmt);delta=irq('fdb90000.jpegd')-before
 out=(P/(name+'.raw')).read_bytes();r={'case':name,'returncode':rc,'hardware_irq_delta':delta,'output_bytes':len(out),'reference_bytes':len(ref),'result':'FAIL'}
 if rc==0 and delta==1 and len(out)==len(ref):
  comparisons=[]
  for plane,a,z,step in ([('Y',0,n,1),('Cb',n,len(ref),2),('Cr',n+1,len(ref),2)] if denom==4 else [('Y',0,n,1),('Cb',n,n+ch,1),('Cr',n+ch,n+2*ch,1)]):
   errors=[abs(v-u) for v,u in zip(out[a:z:step],ref[a:z:step])];maximum=max(errors);mse=sum(e*e for e in errors)/len(errors);comparisons.append({'plane':plane,'max_abs':maximum,'mse':mse})
  r['comparisons']=comparisons;r['declared_limit']={'max_abs':2,'mse':1};r['result']='PASS' if all(x['max_abs']<=2 and x['mse']<=1 for x in comparisons) else 'FAIL'
 results.append(r);print(json.dumps(r),flush=True)
# The parser explicitly only supports baseline DCT; no hardware submission is
# expected for a valid progressive JPEG. A timeout is recorded as a CLI defect.
Image.new('RGB',(128,96),(32,100,200)).save(P/'progressive.jpg',progressive=True,quality=90)
before=irq('fdb90000.jpegd');rc=decode('progressive',128,96,0);delta=irq('fdb90000.jpegd')-before
text=(P/'progressive.log').read_text();size=(P/'progressive.raw').stat().st_size
r={'case':'progressive-jpeg-rejection','returncode':rc,'hardware_irq_delta':delta,'output_bytes':size,'parser_explicit_reject':bool(re.search('Only baseline|unsupported entropy',text,re.I)),'result':'UNSUPPORTED_REJECTED' if delta==0 and size==0 and re.search('Only baseline|unsupported entropy',text,re.I) else 'FAIL','cli_timeout':rc==124};results.append(r);print(json.dumps(r),flush=True)
# HEVC4:2:2 is outside the native upstream SPS guard; select an explicit hardware
# element rather than autoplugging a CPU decoder.
cmd=['runuser','-u','orangepi','--','/home/orangepi/hw-verify-20261027/remaining/media/with-v4l2-crop','timeout','15','/home/orangepi/v4l2-request-iso/bin/gst-launch-1.0','-q','-e','filesrc','location=/home/orangepi/hw-verify-20261027/remaining/media/assets/unsupported422.h265','!','h265parse','!','v4l2slh265dec','!','fakesink']
label='fdc48100.video-codec' if pathlib.Path('/sys/bus/platform/devices/fdc48100.video-codec').exists() else 'fdc38100.video-codec'
before=irq(label);rc=call(cmd,'hevc422.log',20);delta=irq(label)-before
r={'case':'HEVC422-rejection','returncode':rc,'hardware_irq_delta':delta,'result':'UNSUPPORTED_REJECTED' if rc not in (0,124) and delta==0 else 'FAIL'};results.append(r);print(json.dumps(r),flush=True)
(P/'result.json').write_text(json.dumps({'cases':results,'result':'PASS' if all(x['result'] in ('PASS','UNSUPPORTED_REJECTED') for x in results) else 'HAS_FAILURES'},indent=2)+'\n')

raise SystemExit(0 if all(x['result'] in ('PASS','UNSUPPORTED_REJECTED') for x in results) else 1)
