#!/usr/bin/env python3
"""SPS crop offsets change within one hardware decoder context, same dimensions."""
import pathlib,subprocess,os,json
P=pathlib.Path('/home/orangepi/hw-verify-20261027');D=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-media73/crop-switch');D.mkdir(exist_ok=True);os.chown(D,1000,1000)
def run(args,name):
 with (D/(name+'.log')).open('w') as f:subprocess.run(args,check=True,timeout=90,stdout=f,stderr=subprocess.STDOUT)
def irq(label):
 return sum(sum(map(int,l.split()[1:9])) for l in pathlib.Path('/proc/interrupts').read_text().splitlines() if label in l)
results=[]
for codec,asset,fmt,suffix,first,second,factories in [('h264','codec-assets/h264.h264','yuv420p','I420','crop_left=0:crop_right=16:crop_top=4:crop_bottom=4','crop_left=8:crop_right=8:crop_top=4:crop_bottom=4',['v4l2slh264dec','v4l2slvideo4h264dec']),('hevc','remaining/media/assets/main10-640-b12.h265','yuv420p10le','I420_10LE','crop_left=0:crop_right=16:crop_top=0:crop_bottom=16','crop_left=8:crop_right=8:crop_top=4:crop_bottom=12',['v4l2slh265dec'])]:
 streams=[];refs=[]
 for i,crop in enumerate([first,second]):
  s=D/(codec+str(i)+'.stream');r=D/(codec+str(i)+'.cpu');streams.append(s);refs.append(r)
  run(['ffmpeg','-hide_banner','-v','error','-y','-i',str(P/asset),'-c:v','copy','-bsf:v',('hevc_metadata' if codec=='hevc' else 'h264_metadata')+'='+crop,'-f',codec,str(s)],codec+str(i)+'-metadata')
  run(['ffmpeg','-hide_banner','-v','error','-y','-flags','+unaligned','-threads','1','-c:v',codec,'-i',str(s),'-c:v','rawvideo','-threads','1','-pix_fmt',fmt,'-f','rawvideo',str(r)],codec+str(i)+'-cpu')
 combined=D/(codec+'-combined.stream');combined.write_bytes(b''.join(p.read_bytes() for p in streams));reference=b''.join(p.read_bytes() for p in refs)
 for decoder in factories:
  label='fdb50000.video-codec' if decoder=='v4l2slh264dec' else os.environ.get('MEDIA_VDPU_DEVICE','fdc38100.video-codec');before=irq(label)
  out=D/(decoder+'.raw');run(['runuser','-u','orangepi','--',os.environ.get('CROP_WRAPPER','/usr/local/bin/with-v4l2-crop'),'timeout','60','/home/orangepi/v4l2-request-iso/bin/gst-launch-1.0','-q','-e','filesrc','location='+str(combined),'!',('h265parse' if codec=='hevc' else 'h264parse'),'!',decoder,'!','videoconvert','dither=none','!','video/x-raw,format='+suffix,'!','filesink','location='+str(out)],decoder)
  delta=irq(label)-before;expected=24 if codec=='hevc' else 6
  assert delta==expected,(decoder,delta,expected)
  a=out.read_bytes();r={'decoder':decoder,'result':'PASS' if a==reference else 'FAIL','bytes':len(a),'reference_bytes':len(reference),'all_bits_exact':a==reference,'hardware_irq_delta':delta,'scope':'twoSPS crop origins within one context, samecoded/displaydimensions, before/after zero-vs-nonzero origin'};results.append(r);print(json.dumps(r),flush=True)
result_dir=pathlib.Path(os.environ.get('CROP_SWITCH_RESULT_DIR',str(P/'remaining/crop-offset')));result_dir.mkdir(parents=True,exist_ok=True)
(result_dir/'switch-result.json').write_text(json.dumps({'cases':results,'result':'PASS' if all(r['result']=='PASS' for r in results) else 'FAIL'},indent=2)+'\n')

raise SystemExit(0 if all(r['result']=='PASS' for r in results) else 1)
