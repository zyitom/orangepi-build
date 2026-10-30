#!/bin/bash
# RK3588 Hantro JPEG: one enabled physical core per diagnostic boot.
# The native multi-core guard remains. Require the selected bus address and IRQ,
# luma MSE<=1/maxabs<=2, exact interior chroma quadrants, and no new faults.
# Failure collects read-only evidence; no forced resets or IRQ/PM bypasses.
set -u
set -o pipefail

EXPECT_KERNEL=${EXPECT_KERNEL:-6.12.114-hw4}
CORE=${HANTRO_ENCODER_CORE:?core0-3 required}
case "$CORE" in 0) EXPECTED_ADDR=fdba0000;; 1) EXPECTED_ADDR=fdba4000;; 2) EXPECTED_ADDR=fdba8000;; 3) EXPECTED_ADDR=fdbac000;; *) exit 2;; esac
W=128; H=96
V4L2_TIMEOUT=60          # 用户态有界超时（秒），只包 v4l2-ctl
BASE=${BASE:-/home/orangepi/hw-verify-20261027/hantro-other-cores/core$CORE}
TS=$(date +%Y%m%d-%H%M%S)
RUN="$BASE/jpeg-$TS"
mkdir -p "$RUN"
log(){ echo "[$(date -Is)] $*" | tee -a "$RUN/log.txt"; }

snap_irq(){ grep -E 'fdba0000|fdba0800|fdba4000|fdba8000|fdbac000|fdc70000|hantro|vepu|iomm' /proc/interrupts > "$1" 2>/dev/null || true; }

fail(){ # 仅采集既有日志，非零退出；不重试不 rmmod
  log "FAIL: $*"
  log "--- post-fail evidence (read-only) ---"
  snap_irq "$RUN/irq-after.txt"
  dmesg > "$RUN/dmesg-after.txt" 2>/dev/null || true
  diff "$RUN/dmesg-before.txt" "$RUN/dmesg-after.txt" > "$RUN/dmesg-delta.txt" 2>/dev/null || true
  cat "$RUN/dmesg-delta.txt" | tee -a "$RUN/log.txt"
  grep -E 'hantro-dbg|vb2-dc-dbg' "$RUN/dmesg-after.txt" | tee -a "$RUN/log.txt" || true
  exit 1
}

log "=== Hantro hw3 JPEG isolated test ==="
log "kernel=$(uname -r) boot_id=$(cat /proc/sys/kernel/random/boot_id)"
[ "$(uname -r)" = "$EXPECT_KERNEL" ] || fail "wrong kernel: expect $EXPECT_KERNEL got $(uname -r)"

# 0) 环境与绑定证据（只读）
dmesg > "$RUN/dmesg-before.txt" 2>/dev/null || true
snap_irq "$RUN/irq-before.txt"
{ ls -l /sys/bus/platform/devices/${EXPECTED_ADDR}.video-codec/driver /sys/bus/platform/devices/fdba0800.iommu/driver 2>&1;
  ls /sys/kernel/iommu_groups/ 2>/dev/null;
  for g in /sys/kernel/iommu_groups/*; do ls -l "$g/devices" 2>/dev/null; done; } > "$RUN/sysfs-bindings.txt" 2>&1 || true
log "sysfs bindings captured (sysfs-bindings.txt)"
grep -E 'hantro|Adding to iommu group' "$RUN/dmesg-before.txt" | tail -12 | tee -a "$RUN/log.txt" || true

# 1) 枚举并定位 JPEG 编码器节点：driver=hantro-vpu + CAPTURE 支持 JPEG
ENC_NODE=""
for v in /dev/video*; do
  [ -e "$v" ] || continue
  INFO=$(v4l2-ctl -d "$v" --info 2>/dev/null) || continue
  echo "$INFO" | grep -q 'Driver name.*hantro' || continue
  echo "$INFO" | grep -q "$EXPECTED_ADDR" || continue
  echo "$INFO" | tee -a "$RUN/log.txt" >/dev/null
  echo "$INFO" | grep -qiE 'vepu121|encoder-enc|enc' || continue
  v4l2-ctl -d "$v" --list-formats 2>/dev/null | tee -a "$RUN/log.txt" | grep -q JPEG || continue
  ENC_NODE="$v"; break
done
[ -n "$ENC_NODE" ] || fail "no hantro vepu121 JPEG encoder node found"
log "encoder node=$ENC_NODE"

# 2) enum OUTPUT 多平面格式（真实支持才可选，禁止硬塞单平面 NV12）
LIST_OUT=$(v4l2-ctl -d "$ENC_NODE" --list-formats-out --list-formats-out-ext 2>&1 | tee -a "$RUN/log.txt")
FMT=""
for c in NM12 YM12; do   # NM12=NV12M(2平面) YM12=YUV420M(3平面)
  echo "$LIST_OUT" | grep -q "'$c'" && { FMT=$c; break; }
done
[ -n "$FMT" ] || fail "encoder OUTPUT does not advertise NV12M/YUV420M multiplanar"
NPLANE=$([ "$FMT" = NM12 ] && echo 2 || echo 3)
log "chosen OUTPUT multiplanar format=$FMT planes=$NPLANE (from enum)"

# 3) 生成确定性彩色输入（Y 横向灰度渐变 + UV 四象限纯色块）
python3 - "$RUN/input.mplane" "$RUN/gen.expect" "$FMT" $W $H <<'PY'
import sys, json
out, exp, fmt, W, H = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
y = bytearray(W*H)
for j in range(H):
    for i in range(W):
        y[j*W+i] = (i*255)//max(W-1,1)
c = (W//2)*(H//2)
quads = [  # (Cb, Cr): 左上红 右上绿 左下蓝 右下黄
    ((128-84), (128+107)), ((128-29), (128-9)),
    ((128+30), (128-51)), ((128+64), (128+91)),
]
def uv_for(idx):
    q = quads[idx]
    return bytes([q[0]&0xff]), bytes([q[1]&0xff])
if fmt == 'NM12':
    u = bytearray(); v = bytearray()
    for row in range(H//2):
        for col in range(W//2):
            idx = 0 if row < H//4 else 2
            if col >= W//4: idx += 1
            cb, cr = uv_for(idx)
            u.append(cb[0]); v.append(cr[0])
    # NV12M: plane1 = interleaved CbCr
    inter = bytearray()
    for k in range(c): inter += bytes([u[k], v[k]])
    open(out,'wb').write(bytes(y)+bytes(inter))
    planes = {'layout':'NV12M','p0':list(y[:8]),'quad_cbcr':[[q[0] for q in quads[k:k+2]] for k in (0,2)]}
else:
    u = bytearray(); v = bytearray()
    for row in range(H//2):
        for col in range(W//2):
            idx = 0 if row < H//4 else 2
            if col >= W//4: idx += 1
            cb, cr = uv_for(idx)
            u.append(cb[0]); v.append(cr[0])
    open(out,'wb').write(bytes(y)+bytes(u)+bytes(v))
    planes = {'layout':'YUV420M','p0':list(y[:8]),'quad_cbcr':[[q[0] for q in quads[k:k+2]] for k in (0,2)]}
json.dump({'W':W,'H':H,'y_left':y[0],'y_right':y[W-1]}, open(exp,'w'))
open(out+'.desc.json','w').write(json.dumps(planes))
PY
[ $? -eq 0 ] || fail "input generation failed"
SZ=$(stat -c%s "$RUN/input.mplane")
log "input.mplane size=$SZ fmt=$FMT sha=$(sha256sum "$RUN/input.mplane" | cut -d' ' -f1)"

# 4) 单帧硬件编码（enum 出的格式 + get_fmt 复核；v4l2-ctl rc 只作参考）
# All per-filehandle controls/formats and STREAMON must use the same fd.
timeout "$V4L2_TIMEOUT" v4l2-ctl -d "$ENC_NODE" \
  --set-ctrl compression_quality=75 \
  --set-fmt-video-out=width=$W,height=$H,pixelformat=$FMT \
  --set-fmt-video=width=$W,height=$H,pixelformat=JPEG \
  --get-fmt-video-out --get-fmt-video \
  --stream-count=1 --stream-from="$RUN/input.mplane" --stream-to="$RUN/hw.jpg" \
  --stream-mmap=1 --stream-out-mmap=1 --stream-poll >> "$RUN/log.txt" 2>&1
RC_HW=$?
log "v4l2-ctl encode rc=$RC_HW (bounded timeout=${V4L2_TIMEOUT}s); rc=0 itself is NOT success"

# 5) 真实校验：非零 JPEG + 魔数 + PIL 软解码尺寸/逐像素误差
JSZ=$(stat -c%s "$RUN/hw.jpg" 2>/dev/null || echo 0)
log "hw.jpg size=$JSZ"
[ "$RC_HW" = 0 ] || fail "v4l2-ctl rc=$RC_HW (timeout/error) — evidence collected, no retry"
[ "$JSZ" -gt 0 ] || fail "hw.jpg is EMPTY (0 bytes) despite rc=0 — exactly the old hw1 symptom"
M=$(head -c2 "$RUN/hw.jpg" | xxd -p); T=$(tail -c2 "$RUN/hw.jpg" | xxd -p)
[ "$M" = "ffd8" ] || fail "not JPEG SOI magic ($M)"
[ "$T" = "ffd9" ] || fail "not JPEG EOI magic ($T)"

python3 - "$RUN/hw.jpg" "$RUN/input.mplane" "$FMT" $W $H > "$RUN/compare.txt" 2> "$RUN/compare.err" <<'PY'
import sys
from PIL import Image
hw, rawf, fmt, W, H = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
raw = open(rawf,'rb').read()
y = [raw[j*W+i] for j in range(H) for i in range(W)]
im = Image.open(hw); im.draft('YCbCr', im.size); im.load()
assert im.size == (W,H), f"decoded size {im.size} != {(W,H)}"
assert im.mode == 'YCbCr', f'native JPEG YCbCr decode unavailable: {im.mode}'
px = list(im.getdata())
dy = [p[0] for p in px]
n = len(y); se = sum((a-b)**2 for a,b in zip(y,dy)); mx = max(abs(a-b) for a,b in zip(y,dy))
mse = se/n
print(f"luma vs input gradient: mse={mse:.2f} maxdiff={mx}")
import statistics
def quad_mean(ch, qx, qy):
    # Sample inside the real half-frame quadrants, away from JPEG block edges.
    vals = [ch[j*W+i] for j in range(qy*H//2+8, (qy+1)*H//2-8)
                         for i in range(qx*W//2+8, (qx+1)*W//2-8)]
    return statistics.mean(vals)
cb = [p[1] for p in px]; cr = [p[2] for p in px]
expected = [(44,235),(99,119),(158,77),(192,219)]
for qy in (0,1):
    for qx in (0,1):
        actual = (quad_mean(cb,qx,qy),quad_mean(cr,qx,qy))
        target = expected[qy*2+qx]
        print(f"quad(qx={qx},qy={qy}) CbCr={actual} expected={target}")
        assert actual == target, 'chroma mismatch'
print(f"PASS criteria: mse<=1 and maxdiff<=2")
assert mse <= 1 and mx <= 2, f"luma mismatch beyond tolerance (mse={mse:.2f}, max={mx})"
import pathlib,json
pathlib.Path(hw).with_name('pixel-result.json').write_text(json.dumps({'luma_mse':mse,'max_luma_error':mx,'chroma_quadrants':'all four Cb/Cr values exact'},indent=2)+'\n')
print("COMPARE-PASS")
PY
RC_CMP=$?
cat "$RUN/compare.txt" | tee -a "$RUN/log.txt"
[ "$RC_CMP" = 0 ] || { cat "$RUN/compare.err" | tee -a "$RUN/log.txt"; fail "pixel verification failed rc=$RC_CMP"; }

# 6) 收尾证据：IRQ 增量 + dmesg 增量 + 诊断行
snap_irq "$RUN/irq-after.txt"
dmesg > "$RUN/dmesg-after.txt" 2>/dev/null || true
diff "$RUN/dmesg-before.txt" "$RUN/dmesg-after.txt" > "$RUN/dmesg-delta.txt" || true
grep -E 'hantro-dbg|vb2-dc-dbg|Page fault|hantro_watchdog|watchdog' "$RUN/dmesg-after.txt" | tee -a "$RUN/log.txt" || true
if grep -Eiq 'page fault|synchronous external abort|Oops:|WARNING:|BUG:|hantro_watchdog.*timeout' "$RUN/dmesg-delta.txt"; then
  fail "new kernel fault or watchdog timeout"
fi
ENC_IRQ_DIFF=$(diff "$RUN/irq-before.txt" "$RUN/irq-after.txt" || true)
echo "$ENC_IRQ_DIFF" | tee -a "$RUN/log.txt" || true

sha256sum "$RUN"/input.mplane "$RUN"/hw.jpg | tee "$RUN/SHA256SUMS.txt"
python3 - "$RUN" "$CORE" "$EXPECTED_ADDR" <<'INNER'
import pathlib,json,sys
p=pathlib.Path(sys.argv[1]);core=int(sys.argv[2]);addr=sys.argv[3]
def irq(file,address):
 return sum(sum(map(int,l.split()[1:9])) for l in (p/file).read_text().splitlines() if address+'.video-codec' in l)
deltas={a:irq('irq-after.txt',a)-irq('irq-before.txt',a) for a in ['fdba0000','fdba4000','fdba8000','fdbac000']}
assert deltas[addr]==1,deltas
assert all(v==0 for a,v in deltas.items() if a!=addr),deltas
r=json.loads((p/'pixel-result.json').read_text());r.update(result='PASS',physical_core=core,address=addr,irq_delta=deltas,jpeg_bytes=(p/'hw.jpg').stat().st_size,width=128,height=96,scope='one physical core enabled, mainline multi-core guard retained, no simultaneous scheduling claim',criterion='predeclared lumaMSE<=1/maxabs<=2 and exact interior Cb/Cr quadrants',new_kernel_faults=False)
(p/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
INNER
[ "$?" = 0 ] || fail "IRQ/quality acceptance failed"
log "HANTRO-JPEG-TEST-PASS (kernel $(uname -r), node $ENC_NODE, fmt $FMT, $JSZ bytes)"
exit 0
