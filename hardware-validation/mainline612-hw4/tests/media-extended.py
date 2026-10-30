#!/usr/bin/env python3
"""Larger codec fixtures and CPU references, without changing driver guards."""
import array
import hashlib
import json
import math
import os
import pathlib
import subprocess
import sys

p = pathlib.Path(os.environ.get('MEDIA_OUTPUT_DIR','/home/orangepi/hw-verify-20261027/remaining/media'))
p.mkdir(parents=True,exist_ok=True)
a = pathlib.Path(os.environ.get('MEDIA_ASSETS_DIR',str(p / 'assets')))
a.mkdir(parents=True, exist_ok=True)

def call(argv, log, timeout=120):
    with log.open('w') as f:
        subprocess.run(argv, stdout=f, stderr=subprocess.STDOUT, timeout=timeout, check=True)

def ff(args, log):
    call(['ffmpeg', '-hide_banner', '-v', 'error', '-y'] + args, log)

def irq():
    result = {}
    for line in pathlib.Path('/proc/interrupts').read_text().splitlines():
        fields = line.split()
        if len(fields) >= 10 and all(n.isdigit() for n in fields[1:9]):
            result[fields[-1]] = sum(map(int, fields[1:9]))
    return result

def prepare():
    ff(['-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=10', '-frames:v', '30',
        '-c:v', 'rawvideo', '-threads', '1', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', str(a/'1080p30.i420')], a/'raw-prepare.log')
    ff(['-f', 'rawvideo', '-s', '1920x1080', '-pix_fmt', 'yuv420p', '-i', str(a/'1080p30.i420'),
        '-frames:v', '30', '-c:v', 'rawvideo', '-threads', '1', '-pix_fmt', 'nv12', '-f', 'rawvideo', str(a/'1080p30.nv12')], a/'nv12-prepare.log')
    ff(['-f', 'rawvideo', '-s', '1920x1080', '-r', '10', '-pix_fmt', 'yuv420p', '-i', str(a/'1080p30.i420'),
        '-frames:v', '30', '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '20', '-g', '12', '-bf', '2', '-refs', '3', '-threads', '2', '-f', 'h264', str(a/'h264-1080-b30.h264')], a/'x264-prepare.log')
    ff(['-f', 'rawvideo', '-s', '1920x1080', '-r', '10', '-pix_fmt', 'yuv420p', '-i', str(a/'1080p30.i420'),
        '-frames:v', '12', '-c:v', 'libx265', '-preset', 'ultrafast', '-x265-params',
        'qp=20:keyint=12:min-keyint=12:scenecut=0:bframes=2:ref=3:pools=1:frame-threads=1:log-level=error', '-f', 'hevc', str(a/'hevc-1080-b12.h265')], a/'x265-prepare.log')
    samples = array.array('H')
    for frame in range(12):
        for width, height, seed in [(640, 360, 0), (320, 180, 137), (320, 180, 389)]:
            samples.extend(64 + ((x*7+y*5+frame*19+seed) % 877) for y in range(height) for x in range(width))
    if sys.byteorder != 'little':
        samples.byteswap()
    (a/'main10-640-input.yuv').write_bytes(samples.tobytes())
    ff(['-f', 'rawvideo', '-s', '640x360', '-r', '10', '-pix_fmt', 'yuv420p10le', '-i', str(a/'main10-640-input.yuv'),
        '-frames:v', '12', '-c:v', 'libx265', '-profile:v', 'main10', '-preset', 'ultrafast', '-x265-params',
        'qp=20:keyint=12:min-keyint=12:scenecut=0:bframes=2:ref=3:pools=1:frame-threads=1:log-level=error', '-f', 'hevc', str(a/'main10-640-b12.h265')], a/'main10-prepare.log')
    # This profile is explicitly rejected by the upstream validate_sps guard.
    ff(['-f', 'rawvideo', '-s', '640x360', '-r', '10', '-pix_fmt', 'yuv420p10le', '-i', str(a/'main10-640-input.yuv'),
        '-vf', 'scale=128:96', '-pix_fmt', 'yuv422p10le', '-frames:v', '3', '-c:v', 'libx265', '-profile:v', 'main422-10',
        '-preset', 'ultrafast', '-x265-params', 'bframes=0:pools=1:frame-threads=1:log-level=error', '-f', 'hevc', str(a/'unsupported422.h265')], a/'422-prepare.log')
    streams = [('h264-1080-b30.h264', 'h264', 'yuv420p', 30), ('hevc-1080-b12.h265', 'hevc', 'yuv420p', 12),
               ('main10-640-b12.h265', 'hevc', 'yuv420p10le', 12)]
    for filename, codec, fmt, frames in streams:
        ff(['-threads', '1', '-c:v', codec, '-i', str(a/filename), '-frames:v', str(frames), '-c:v', 'rawvideo', '-threads', '1',
            '-pix_fmt', fmt, '-f', 'rawvideo', str(a/(filename+'.cpu'))], a/(filename+'.reference.log'))
        j = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', str(a/filename)]))
        assert len(j['frames']) == frames
        assert {'I', 'P', 'B'} <= {f['pict_type'] for f in j['frames']}
        (a/(filename+'.json')).write_text(json.dumps(j, indent=2)+'\n')
    print('MEDIA_EXTENDED_CPU_REFERENCES_READY')

def execute():
    assert os.geteuid() == 0
    cases = [
        ('hantro-h264-1080-b30', 'h264-1080-b30.h264', 'h264parse', 'v4l2slh264dec', 'I420', 'fdb50000.video-codec', 1920,1080,30,1),
        ('vdpu381-h264-1080-b30', 'h264-1080-b30.h264', 'h264parse', 'v4l2slvideo4h264dec', 'I420', 'fdc38100.video-codec',1920,1080,30,1),
        ('vdpu381-hevc-1080-b12', 'hevc-1080-b12.h265', 'h265parse', 'v4l2slh265dec', 'I420', 'fdc38100.video-codec',1920,1080,12,1),
        ('vdpu381-main10-640-b12', 'main10-640-b12.h265', 'h265parse', 'v4l2slh265dec', 'I420_10LE', 'fdc38100.video-codec',640,360,12,2)]
    results = []
    cases=[(n,f,pa,de,fmt,os.environ.get('MEDIA_VDPU_DEVICE',dev) if 'vdpu381' in n else dev,w,h,fr,sb) for n,f,pa,de,fmt,dev,w,h,fr,sb in cases]
    only = os.environ.get("MEDIA_ONLY_CASE", "")
    for name, filename, parser, decoder, fmt, device, width, height, frames, sample_bytes in cases:
        if only and name != only:
            continue
        d = p/name
        d.mkdir(exist_ok=True)
        os.chown(d, 1000, 1000)
        before = irq()
        call(['runuser', '-u', 'orangepi', '--', os.environ.get('MEDIA_GST_WRAPPER', '/usr/local/bin/with-v4l2-request'), 'timeout', '90',
              '/home/orangepi/v4l2-request-iso/bin/gst-launch-1.0', '-q', '-e', 'filesrc', 'location='+str(a/filename), '!', parser, '!', decoder,
              '!', 'videoconvert', 'dither=none', '!', 'video/x-raw,format='+fmt, '!', 'filesink', 'location='+str(d/'hardware.raw')], d/'pipeline.log', 100)
        after = irq()
        x, y = (d/'hardware.raw').read_bytes(), (a/(filename+'.cpu')).read_bytes()
        assert len(x) == len(y) == width*height*3//2*frames*sample_bytes, (name,len(x),len(y))
        assert x == y, name+' pixels mismatch'
        delta = after[device]-before[device]
        assert delta == frames, (name,delta)
        r = {'result':'PASS','case':name,'decoder':decoder,'device':device,'width':width,'height':height,'frames':frames,
             'format':fmt,'all_sample_bits_byte_exact':True,'hardware_irq_delta':delta,'normal_user':True,'output_sha256':hashlib.sha256(x).hexdigest()}
        (d/'result.json').write_text(json.dumps(r,indent=2)+'\n');results.append(r);print(json.dumps(r),flush=True)
    for codec, kind in [('h264',7),('hevc',16777220)]:
        if only and 'encode1080-'+codec != only:
            continue
        d=p/('encode1080-'+codec);d.mkdir(exist_ok=True);os.chown(d,1000,1000);before=irq()
        call(['runuser','-u','orangepi','--','/usr/local/bin/with-mpp','timeout','120','/home/orangepi/mpp-native-iso/bin/mpi_enc_test',
              '-i',str(a/'1080p30.nv12'),'-o',str(d/('hardware.'+codec)),'-w','1920','-h','1080','-f','0','-t',str(kind),'-n','30','-rc','2','-qc','10:10:10:10:10','-g','0:12:0'],d/'encoder.log',130)
        after=irq();ff(['-threads','1','-c:v',codec,'-i',str(d/('hardware.'+codec)),'-frames:v','30','-c:v','rawvideo','-threads','1','-pix_fmt','yuv420p','-f','rawvideo',str(d/'cpu-decoded.i420')],d/'cpu-decode.log')
        x,y=(d/'cpu-decoded.i420').read_bytes(),(a/'1080p30.i420').read_bytes();frame_bytes=1920*1080*3//2;assert len(x)==len(y)==frame_bytes*30
        errors=[]
        for f in range(30):
            for plane,offset,size in [('Y',0,1920*1080),('Cb',1920*1080,1920*1080//4),('Cr',1920*1080*5//4,1920*1080//4)]:
                start=f*frame_bytes+offset;mse=math.dist(x[start:start+size],y[start:start+size])**2/size;assert mse<=25,(codec,f,plane,mse);errors.append(mse)
        delta=after['fdbd0000.rkvenc-core']-before['fdbd0000.rkvenc-core'];assert delta>=30,delta
        j=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_frames','-show_streams','-of','json',str(d/('hardware.'+codec))]));types=[v['pict_type'] for v in j['frames']];assert len(types)==30 and types.count('I')>=3,types
        r={'result':'PASS','codec':codec,'width':1920,'height':1080,'frames':30,'input':'NV12 limited','qp':10,'requested_gop':12,'I_frames':types.count('I'),'max_per_frame_plane_mse':max(errors),'declared_mse_limit':25,'hardware_irq_delta':delta,'normal_user':True,'scope':'quality/function at existing200MHz request; no realtime1080p30 throughput claim'}
        (d/'result.json').write_text(json.dumps(r,indent=2)+'\n');results.append(r);print(json.dumps(r),flush=True)
    (p/'result.json').write_text(json.dumps({'result':'PASS','cases':results},indent=2)+'\n')

if sys.argv[1] == 'prepare':
    prepare()
else:
    execute()
