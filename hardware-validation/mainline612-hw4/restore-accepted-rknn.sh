#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
P=/usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final
sha256sum --status -c <<'EXACT'
9acb351333a9447f21b8ebaade97de5a7c15990cb240ae8d80039086df7690b8  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/rknpu.ko
712b513c4fe126f8e9f4eab78b6be990591537d6cc77c507261820e3cc177b1c  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/load-rknpu.sh
12ad139f7c77dcd55d2ec0773f0a460cea94608070b60f8ee27b5b53d4a30181  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/matches-rknn-profile.sh
c7fb584dd4f44e59c7e2657397a755093149874e9c1c6ea224f23578d39b4b7d  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/profile-manifest.json
11824a1dd05839e380325caea5fde22ae3787ab291742e7c61c106e8214db492  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/matches-tested-cpu-profile.sh
bea54a1d40e72d5f72dcc195683197f855426609be0db7c8defb8bbeb47cc075  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/matches-rga3-hw4.sh
3372fc6cff86a253cedfbae49be77ba3adc9af8f7655a3da322d8615d1991e6d  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/load-mpp-hw4.sh
8a188a43e2b78d7a03d643d90a8d3024761f7c58ab37a55f3559cd537be0185d  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/rk3588-extra-hw4.service
1cb68641067fb1d7b15317fdc478abe142a6f2d68aff7f42df573074e6ad6787  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/rk3588-rknn-hw4.service
a19a52dee939a6706247209e6b7a57ed2e75ea692457adf956f8a076487d0720  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/rk3588-mpp-hw4.service
ccf733cc6e51a5ec18bbbda1dc9aba6e8b66b94a1588db249383f7c47da4e19d  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/with-rknn
6c6362f71464d19595dc67e7c1aee55a1dba6ad006ee92736e444f041e411e53  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/with-panthor
bbd5307e4fcb8fa583c7473213bd97da3aa9b4e5641bec34c60e40b96a94434e  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/with-panvk
bfad34c9db6cee031cc283ebd7f91f24095372ada2396188c46335fbf847e976  /usr/local/lib/rk3588-rknn-hw4/profiles/accepted-final/with-rga1106
2577c0f6c4ef7aab0328cf571e69f4854abf7265dcfd5084e8e3a0f5e2b01b98  /boot/vmlinuz-6.12.114-hw4-rknn13
18c2805fec1fd3d73f2a057ac87b1e5d09227d516ea603015bfb1d6072d76d5d  /boot/dtb-6.12.114-hw4-rknn13/rockchip/rk3588s-orangepi-5.dtb
9254a6d4fa45d98b97bb8368461333a756e6461db7445689be4de8764fe013ff  /boot/uInitrd-6.12.114-hw4
4b6cc575bedf8952b13db4b1190fa3b3d2ac213f00be774ff6ccd19d651970c0  /home/orangepi/rknn250-iso/lib/librknnrt.so
865e62fa92db4969da82eb4d61618b97d6cc7ba3e5fcb9eacfe1da4f032f2a42  /home/orangepi/mesa26-iso/usr/lib/aarch64-linux-gnu/libEGL_mesa.so.0
b69f5d6e2ffcf4ef2cff3fb76951f0fe1f6ebd39ee469779343a03b30ad847d9  /home/orangepi/mesa26-iso/usr/lib/aarch64-linux-gnu/libvulkan_panfrost.so
e150bda757fb5e8a649c429ec7cabaf851aa2a3be554ed494d5519e8790d943b  /home/orangepi/rga1106-iso/lib/librga.so
EXACT
/usr/local/lib/rk3588-hw4/restore-accepted-extended.sh --check-only
if [ "${1:-}" = --check-only ];then exit 0;fi
# Restore verified shared MPP/RGA/video modules before the RKNN profile.
/usr/local/lib/rk3588-hw4/restore-accepted-extended.sh
install -m644 "$P/rknpu.ko" "/usr/local/lib/rk3588-rknn-hw4/rknpu.ko"
install -m755 "$P/load-rknpu.sh" "/usr/local/lib/rk3588-rknn-hw4/load-rknpu.sh"
install -m755 "$P/matches-rknn-profile.sh" "/usr/local/lib/rk3588-rknn-hw4/matches-rknn-profile.sh"
install -m644 "$P/profile-manifest.json" "/usr/local/lib/rk3588-rknn-hw4/profile-manifest.json"
install -m755 "$P/matches-tested-cpu-profile.sh" "/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh"
install -m755 "$P/matches-rga3-hw4.sh" "/usr/local/lib/rk3588-rga3-hw4/matches-rga3-hw4.sh"
install -m755 "$P/load-mpp-hw4.sh" "/usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh"
install -m644 "$P/rk3588-extra-hw4.service" "/etc/systemd/system/rk3588-extra-hw4.service"
install -m644 "$P/rk3588-rknn-hw4.service" "/etc/systemd/system/rk3588-rknn-hw4.service"
install -m644 "$P/rk3588-mpp-hw4.service" "/etc/systemd/system/rk3588-mpp-hw4.service"
install -m755 "$P/with-rknn" "/usr/local/bin/with-rknn"
install -m755 "$P/with-panthor" "/usr/local/bin/with-panthor"
install -m755 "$P/with-panvk" "/usr/local/bin/with-panvk"
install -m755 "$P/with-rga1106" "/usr/local/bin/with-rga1106"
ln -sfn with-rga1106 /usr/local/bin/with-rga
ln -sfn vmlinuz-6.12.114-hw4-rknn13 /boot/Image
ln -sfn dtb-6.12.114-hw4-rknn13 /boot/dtb
ln -sfn uInitrd-6.12.114-hw4 /boot/uInitrd
systemctl daemon-reload
systemctl enable rk3588-rknn-hw4.service rk3588-extra-hw4.service rk3588-mpp-hw4.service rk3588-rga3-hw4.service rk3588-tested-cpu-hw4.service
sync
# Selects next ordinary boot only. No live unload or reboot.
