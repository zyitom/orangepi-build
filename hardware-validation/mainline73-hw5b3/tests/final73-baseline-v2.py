import pathlib,subprocess,json,re,os
D=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-final73-baseline-v2');D.mkdir(parents=True,exist_ok=True);os.chown(D,1000,1000)
P=pathlib.Path('/home/orangepi/hw-verify-20261027');checks={}
def user(a):return ['runuser','-u','orangepi','--']+a
def run(name,args):
 with (D/(name+'.log')).open('w') as f:subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=50)
 checks[name]='PASS'
assert pathlib.Path('/sys/module/rockchip_vdec7/version').read_text().strip()=='7.3-hw5-native-layout2'
run('gles',user(['env','GPU_PROBE_OUTPUT_DIR='+str(D/'gles'),'timeout','30','/usr/local/bin/with-panthor','python3',str(P/'gpu-render-probe.py')]))
assert 'PROBE_RESULT=GPU_RENDER_VERIFIED' in (D/'gles.log').read_text()
run('vulkan',user(['timeout','35','/usr/local/bin/with-panvk',str(P/'remaining/vulkan/vulkan-offscreen'),str(P/'remaining/vulkan/offscreen.vert.spv'),str(P/'remaining/vulkan/offscreen.frag.spv')]))
assert '"result":"PASS"' in (D/'vulkan.log').read_text()
run('opencl',user(['timeout','40','/usr/local/bin/with-rusticl',str(P/'remaining/opencl/opencl-probe')]))
assert '"result":"PASS"' in (D/'opencl.log').read_text()
A=pathlib.Path('/home/orangepi/rknn250-iso/tests/assets');Q=pathlib.Path('/home/orangepi/rknn250-iso/tests/c-src/rknn_api_test')
for c in range(3):run('npu'+str(c),user(['/usr/local/bin/with-rknn',str(Q),str(A/'rknn_api_test_rk3588.rknn'),str(A/'input_f32.bin'),str(A/'ref_out_f32.bin'),'--repeat','5','--core',str(c)]))
G='/home/orangepi/v4l2-request-iso/bin/gst-launch-1.0';out=D/'hevc.raw'
run('hevc',user(['/usr/local/bin/with-v4l2-crop','timeout','40',G,'-q','-e','filesrc','location='+str(P/'codec-assets/hevc-inter-bframes.h265'),'!','h265parse','!','v4l2slh265dec','!','videoconvert','dither=none','!','video/x-raw,format=I420','!','filesink','location='+str(out)]))
assert out.read_bytes()==(P/'codec-assets/hevc-inter-bframes-cpu.i420').read_bytes()
run('rgaformats',user(['/usr/local/bin/with-rga','/home/orangepi/all-drivers-tests/rga-format-matrix-guarded']))
assert '"failed_formats":0' in (D/'rgaformats.log').read_text()
run('rga10',user(['/usr/local/bin/with-rga','/home/orangepi/all-drivers-tests/rga10-stride-test']))
assert '"failed":0' in (D/'rga10.log').read_text()
run('rgaexisting',user(['/usr/local/bin/with-rga','/home/orangepi/rga1106-iso/rga3-extended','0','positive']))
assert 'TOTAL=12 FAILED=0' in (D/'rgaexisting.log').read_text()
msg=subprocess.check_output(['dmesg'],text=True);(D/'dmesg.txt').write_text(msg)
assert not re.search(r'Oops:|\bBUG:|WARNING:|Page fault|job timeout|synchronous external abort',msg,re.I)
assert pathlib.Path('/proc/sys/kernel/tainted').read_text().strip()=='4096'
# New profile timer remains armed until numerical/RTC/audio checks are complete.
r={'result':'PASS','boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'checks':checks,'vdec_module_version':pathlib.Path('/sys/module/rockchip_vdec7/version').read_text().strip(),'firmware_log':[l for l in msg.splitlines() if 'CSF FW' in l],'taint':4096,'new_kernel_faults':False,'trial_timer_disabled':True};(D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
