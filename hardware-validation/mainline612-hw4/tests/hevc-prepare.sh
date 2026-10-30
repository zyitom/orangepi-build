#!/bin/bash
set -euo pipefail
D=/home/orangepi/hw-verify-20261027/codec-assets
cd "$D"
# CPU encoding/reference only. Include inter frames, B frames and multiple references.
ffmpeg -hide_banner -v error -y -stream_loop 9 -f rawvideo -pix_fmt yuv420p -s 128x96 -r 5 \
  -i input-128x96-3f.i420 -an -frames:v 30 -c:v libx265 -preset ultrafast \
  -x265-params 'keyint=12:min-keyint=12:scenecut=0:bframes=2:ref=3:pools=1:frame-threads=1:log-level=error' \
  -f hevc hevc-inter-bframes.h265
ffmpeg -hide_banner -v error -y -threads 1 -c:v hevc -i hevc-inter-bframes.h265 \
  -an -frames:v 30 -c:v rawvideo -pix_fmt yuv420p -f rawvideo hevc-inter-bframes-cpu.i420
sha256sum hevc-inter-bframes.h265 hevc-inter-bframes-cpu.i420
