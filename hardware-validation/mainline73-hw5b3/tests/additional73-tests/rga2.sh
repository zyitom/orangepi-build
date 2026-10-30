#!/bin/bash
set -euo pipefail
D=/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-additional73/rga2
mkdir -p "$D"
cd "$D"
v4l2-ctl -d /dev/video0 -D > identity.txt
grep -q 'rockchip-rga' identity.txt
python3 - <<'PY'
W,H=64,48
src=bytes(c for y in range(H) for x in range(W) for c in (x*4%256,y*5%256,(x+y)%256,255))
ref=bytearray()
for y in range(W):
    for x in range(H):
        off=((H-1-x)*W+y)*4
        ref.extend(src[off:off+4])
open('in.raw','wb').write(src)
open('ref-rot90cw.raw','wb').write(ref)
PY
timeout 20 v4l2-ctl -d /dev/video0 \
 --set-fmt-video-out=width=64,height=48,pixelformat=XR24 \
 --set-fmt-video=width=64,height=48,pixelformat=XR24 -c rotate=0 \
 --stream-out-mmap=4 --stream-mmap=4 --stream-from=in.raw --stream-to=out-copy.raw --stream-count=1
timeout 20 v4l2-ctl -d /dev/video0 \
 --set-fmt-video-out=width=64,height=48,pixelformat=XR24 \
 --set-fmt-video=width=48,height=64,pixelformat=XR24 -c rotate=90 \
 --stream-out-mmap=4 --stream-mmap=4 --stream-from=in.raw --stream-to=out-rot90.raw --stream-count=1
python3 - <<'PY'
import hashlib
for expected,actual in [('in.raw','out-copy.raw'),('ref-rot90cw.raw','out-rot90.raw')]:
    a=open(expected,'rb').read(); b=open(actual,'rb').read()
    assert len(a)==12288 and a==b,(expected,actual,len(a),len(b))
    print(actual,'PASS',len(b),'bytes',hashlib.sha256(b).hexdigest())
PY
sha256sum *.raw > SHA256SUMS
echo RGA_RETEST_PASS
