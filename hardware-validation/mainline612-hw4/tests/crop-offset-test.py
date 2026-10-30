#!/usr/bin/env python3
import hashlib,json,os,pathlib,subprocess
P=pathlib.Path('/home/orangepi/hw-verify-20261027');D=pathlib.Path(os.environ.get('CROP_OUTPUT_DIR',str(P/'remaining/crop-offset')));D.mkdir(parents=True,exist_ok=True);os.chown(D,1000,1000)
wrapper=os.environ.get('CROP_WRAPPER','/usr/local/bin/with-v4l2-crop');G='/home/orangepi/v4l2-request-iso/bin/gst-launch-1.0'
def run(args,name):
 with (D/(name+'.log')).open('w') as f:return subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,timeout=90).returncode
results=[]
for name,asset,codec,filter,fmt,factories in [
 ('h264-offset','codec-assets/h264.h264','h264','h264_metadata=crop_left=8:crop_right=8:crop_top=4:crop_bottom=4','yuv420p',['v4l2slh264dec','v4l2slvideo4h264dec']),
 ('hevc-offset','codec-assets/hevc-inter-bframes.h265','hevc','hevc_metadata=crop_left=8:crop_right=8:crop_top=4:crop_bottom=4','yuv420p',['v4l2slh265dec']),
 ('main10-offset2','remaining/media/assets/main10-640-b12.h265','hevc','hevc_metadata=crop_left=2:crop_right=16:crop_top=2:crop_bottom=14','yuv420p10le',['v4l2slh265dec']),
 ('main10-offset','remaining/media/assets/main10-640-b12.h265','hevc','hevc_metadata=crop_left=8:crop_right=8:crop_top=4:crop_bottom=12','yuv420p10le',['v4l2slh265dec'])]:
 stream=D/(name+'.bitstream');cpu=D/(name+'.cpu')
 assert run(['ffmpeg','-hide_banner','-v','error','-y','-i',str(P/asset),'-c:v','copy','-bsf:v',filter,'-f',codec,str(stream)],name+'-metadata')==0
 assert run(['ffmpeg','-hide_banner','-v','error','-y','-threads','1','-flags','+unaligned','-c:v',codec,'-i',str(stream),'-c:v','rawvideo','-threads','1','-pix_fmt',fmt,'-f','rawvideo',str(cpu)],name+'-cpu')==0
 for decoder in factories:
  case=name+'-'+decoder;out=D/(case+'.raw');gstfmt='I420_10LE' if fmt.endswith('10le') else 'I420'
  rc=run(['runuser','-u','orangepi','--',wrapper,'timeout','60',G,'-q','-e','filesrc','location='+str(stream),'!',('h265parse' if codec=='hevc' else 'h264parse'),'!',decoder,'!','videoconvert','dither=none','!','video/x-raw,format='+gstfmt,'!','filesink','location='+str(out)],case)
  a,b=(out.read_bytes() if out.exists() else b''),cpu.read_bytes();
  if name=='main10-offset2' and rc==0:
   # GStreamer default I420_10LE aligns each plane stride to4 bytes. Width622
   # therefore has two padding bytes per chroma row; validate every active
   # sample against tight FFmpeg rawvideo, without comparing padding bytes.
   w,h,frames=622,352,12;ys=(w*2+3)//4*4;cs=(w+3)//4*4;frame_bytes=ys*h+2*cs*(h//2)
   assert len(a)==frame_bytes*frames,(len(a),frame_bytes*frames)
   parts=[]
   for f in range(frames):
    pos=f*frame_bytes
    for off,stride,row_bytes,rows in [(0,ys,w*2,h),(ys*h,cs,w,h//2),(ys*h+cs*(h//2),cs,w,h//2)]:
     for row in range(rows):parts.append(a[pos+off+row*stride:pos+off+row*stride+row_bytes])
   a=b''.join(parts)
  exact=a==b;r={'case':case,'result':'PASS' if rc==0 and exact else 'FAIL','returncode':rc,'bytes':len(a),'reference_bytes':len(b),'all_bits_exact':exact,'sha256':hashlib.sha256(a).hexdigest(),'wrapper':wrapper,'scope':'explicit hardware element, exact CPU active-sample reference; separate same-context tests gate own hardware IRQs'};results.append(r);print(json.dumps(r),flush=True)
(D/('result-'+pathlib.Path(wrapper).name+'.json')).write_text(json.dumps({'cases':results,'result':'PASS' if all(x['result']=='PASS' for x in results) else 'FAIL'},indent=2)+'\n')

raise SystemExit(0 if all(r['result']=='PASS' for r in results) else 1)
