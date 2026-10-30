#!/bin/bash
# Build already configured cross tree with the supplied crop patch applied.
# No install, deployment, or modification of the board runtime.
set -euo pipefail
B=$(realpath -- "${1:?configured gst-plugins-bad1.28.8 cross build directory required}")
if [ -n "${MESON_PYTHONPATH:-}" ];then
 export PYTHONPATH="$MESON_PYTHONPATH${PYTHONPATH:+:$PYTHONPATH}"
fi
/usr/bin/python3 -c 'import mesonbuild.mesonmain' || {
 echo 'The configured build uses /usr/bin/python3; provide its Meson package via MESON_PYTHONPATH.' >&2
 exit 2
}
ninja -C "$B" -j2 sys/v4l2codecs/libgstv4l2codecs.so
