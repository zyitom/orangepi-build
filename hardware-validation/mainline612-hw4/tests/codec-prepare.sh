#!/bin/bash
set -euo pipefail
D=/home/orangepi/hw-verify-20261027/codec-assets
cd "$D"
ffmpeg -hide_banner -v error -y -f rawvideo -pix_fmt yuv420p -s 128x96 -r 5 -i input-128x96-3f.i420 -an -frames:v 3 -c:v libaom-av1 -cpu-used 8 -threads 1 -g 1 -crf 30 -b:v 0 -f ivf av1.ivf
ffmpeg -hide_banner -v error -y -c:v libdav1d -i av1.ivf -an -frames:v 3 -c:v rawvideo -pix_fmt yuv420p -f rawvideo av1-cpu.i420
ffmpeg -hide_banner -v error -y -f rawvideo -pix_fmt yuv420p -s 128x96 -r 5 -i input-128x96-3f.i420 -an -frames:v 3 -c:v libx264 -preset ultrafast -profile:v baseline -bf 0 -g 1 -refs 1 -crf 22 -f h264 h264.h264
ffmpeg -hide_banner -v error -y -c:v h264 -i h264.h264 -an -frames:v 3 -c:v rawvideo -pix_fmt yuv420p -f rawvideo h264-cpu.i420
ffmpeg -hide_banner -v error -y -f rawvideo -pix_fmt yuv420p -s 128x96 -r 5 -i input-128x96-3f.i420 -an -frames:v 3 -c:v libvpx -deadline realtime -cpu-used 8 -threads 1 -g 1 -b:v 400k -f ivf vp8.ivf
ffmpeg -hide_banner -v error -y -c:v vp8 -i vp8.ivf -an -frames:v 3 -c:v rawvideo -pix_fmt yuv420p -f rawvideo vp8-cpu.i420
stat -c '%n %s' *
sha256sum * > SHA256SUMS
echo SOFTWARE_REFERENCE_READY
