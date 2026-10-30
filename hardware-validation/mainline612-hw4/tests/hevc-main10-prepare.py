#!/usr/bin/env python3
"""Create a small, changing 10-bit fixture; CPU encode and decode a reference."""
import array
import hashlib
import json
import pathlib
import subprocess
import sys

d = pathlib.Path(sys.argv[1])
d.mkdir(parents=True, exist_ok=True)
samples = array.array('H')
for frame in range(12):
    for width, height, seed in [(128, 96, 0), (64, 48, 137), (64, 48, 389)]:
        samples.extend(64 + ((x * 7 + y * 5 + frame * 19 + seed) % 877)
                       for y in range(height) for x in range(width))
if sys.byteorder != 'little':
    samples.byteswap()
(d / 'input.yuv420p10le').write_bytes(samples.tobytes())
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt',
                'yuv420p10le', '-s', '128x96', '-r', '5', '-i',
                str(d / 'input.yuv420p10le'), '-an', '-frames:v', '12',
                '-c:v', 'libx265', '-profile:v', 'main10', '-preset', 'ultrafast',
                '-x265-params', 'qp=20:keyint=12:min-keyint=12:scenecut=0:bframes=2:ref=3:pools=1:frame-threads=1:log-level=error',
                '-f', 'hevc', str(d / 'main10.h265')], check=True, timeout=45)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-threads', '1', '-c:v', 'hevc',
                '-i', str(d / 'main10.h265'), '-frames:v', '12', '-an', '-c:v',
                'rawvideo', '-pix_fmt', 'yuv420p10le', '-f', 'rawvideo',
                str(d / 'cpu.i420-10le')], check=True, timeout=30)
probe = json.loads(subprocess.check_output(
    ['ffprobe', '-v', 'error', '-show_streams', '-show_frames', '-of', 'json',
     str(d / 'main10.h265')], timeout=15))
stream = probe['streams'][0]
assert stream['profile'] == 'Main 10' and stream['pix_fmt'] == 'yuv420p10le', stream
assert len(probe['frames']) == 12
assert {'I', 'P', 'B'} <= {f['pict_type'] for f in probe['frames']}
raw = (d / 'cpu.i420-10le').read_bytes()
assert len(raw) == 128 * 96 * 3 * 12
words = array.array('H', raw)
if sys.byteorder != 'little':
    words.byteswap()
assert max(words) > 255 and all(x <= 1023 for x in words)
assert any(x & 3 for x in words), 'Reference must exercise the two low bits'
probe['sha256'] = {n: hashlib.sha256((d / n).read_bytes()).hexdigest()
                   for n in ['input.yuv420p10le', 'main10.h265', 'cpu.i420-10le']}
(d / 'fixture.json').write_text(json.dumps(probe, indent=2) + '\n')
print('CPU_MAIN10_IPB_REFERENCE_READY')
