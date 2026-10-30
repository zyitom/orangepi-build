#!/usr/bin/env python3
# GPU-hw1 无头渲染探针 v5（只读系统，不装包；ctypes 绑定 EGL/GLES2/GBM）
# v3 修正（相对试启动版 v1=7a73973c…，详见 DIFF-probe-v3-from-v1.diff）：
#   1) EGL_PLATFORM_GBM_MESA 0x31D7（官方 eglext.h 1124行；v1 误写 0x31D6=EGL_PLATFORM_X11_SCREEN
#      属性值，导致 BAD_PARAMETER —— 该错误不能证明 Mesa 不兼容，此为探针bug）。
#   2) 每步输出 eglGetError。
#   3) EGL_EXTENSIONS=0x3055（v3 误 0x30AA=非该属性，致 display 扩展查询 BAD_PARAMETER、误判无 surfaceless_context）；
#      若 GBM display 成功但无 PBUFFER config：同一 display 上 EGL_KHR_surfaceless_context+FBO 渲染，必要时 EGL_KHR_no_config_context
#      并用 FBO 渲染回退（绝不是切 EGL_PLATFORM_SURFACELESS 默认设备回退，设备关联保持）。
# 判据（写死）：GPASS 仅当 (1)/dev/dri render 节点 driver=panthor (2)display 由该节点 gbm_device 创建
#   (3)实际 GLES2 绘制后 glReadPixels 与参考色一致 (4)GL_RENDERER 非 llvmpipe/softpipe/swrast。
# 退出码：0=GPU_PASS 2=无渲染节点/内核驱动不符 3=EGL/context 建立失败 4=软件渲染器拒绝
#         5=意外 renderer 6=绘制/读回校验失败 10=库缺失
# FV_PROBE_ALLOW_SOFTWARE=1 仅用于程序自身烟测（结果仍标 SOFTWARE_SELFTEST，绝不算板 GPU 通过）。
import ctypes, os, sys, glob
W, H = 64, 64
def log(*a): print(*a, flush=True)
def fail(code, why):
    log(f"PROBE_RESULT={why}")
    log(f"PROBE_EXIT={code}")
    sys.exit(code)
import ctypes.util
def findlib(name, fallback_dir="/usr/lib/aarch64-linux-gnu/", extra=None):
    # v5修：GLESv2 的 glvnd 库是 .so.2（.so.1 是 mali blob stub，会静默吞掉全部 GLES 调用）
    cands = [extra] if extra else []
    cands += [f"{fallback_dir}lib{name}.so.1", ctypes.util.find_library(name)]
    for c in cands:
        if c:
            try: return ctypes.CDLL(c), c
            except OSError: continue
    return None, None
lib = os.environ.get("GPU_PROBE_LIBRARY_DIR", "/usr/lib/aarch64-linux-gnu/")
if not lib.endswith("/"): lib += "/"
EGL, eglpath = findlib("EGL", lib); GLES, glpath = findlib("GLESv2", lib, extra=lib+"libGLESv2.so.2")
if not EGL or not GLES:
    fail(10, f"LIB_MISSING egl={eglpath} gles={glpath}")
log(f"LIBS egl={eglpath} gles={glpath}")

EGL_PLATFORM_SURFACELESS_MESA, EGL_PLATFORM_GBM_MESA = 0x31DD, 0x31D7
# 0x31D6 = EGL_PLATFORM_X11_SCREEN(EXT)/WL plane 属性值 —— 不是 GBM 平台，勿混用
EGL_NONE, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT = 0x3038, 0x3033, 0x0001
EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_OPENGL_ES_API = 0x3040, 0x0004, 0x30A0
EGL_RED_SIZE, EGL_GREEN_SIZE, EGL_BLUE_SIZE, EGL_ALPHA_SIZE = 0x3024, 0x3023, 0x3022, 0x3021
EGL_WIDTH, EGL_HEIGHT = 0x3057, 0x3056
EGL_VENDOR, EGL_VERSION, EGL_CLIENT_APIS, EGL_EXTENSIONS = 0x3053, 0x3054, 0x308D, 0x3055  # v4修：0x3055=官方egl.h:68（v3误0x30AA）
GL_RENDERER, GL_VERSION, GL_SHADING_LANGUAGE_VERSION = 0x1F01, 0x1F02, 0x8B8C
GL_FLOAT, GL_ARRAY_BUFFER, GL_STATIC_DRAW, GL_TRIANGLES = 0x1406, 0x8892, 0x88E5, 0x0004
GL_FRAGMENT_SHADER, GL_VERTEX_SHADER, GL_COMPILE_STATUS = 0x8B30, 0x8B31, 0x8B81
GL_RGBA, GL_UNSIGNED_BYTE, GL_COLOR_BUFFER_BIT = 0x1908, 0x1401, 0x4000
GL_TEXTURE_2D, GL_NEAREST = 0x0DE1, 0x2600
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER = 0x2801, 0x2800
GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_COMPLETE = 0x8D40, 0x8CE0, 0x8CD5

EGL.eglGetError.restype = ctypes.c_int
EGL.eglQueryString.restype = ctypes.c_char_p
EGL.eglQueryString.argtypes = [ctypes.c_void_p, ctypes.c_int]
GLES.glGetString.restype = ctypes.c_char_p
GLES.glGetString.argtypes = [ctypes.c_int]
GLES.glGetIntegerv.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
GLES.glClearColor.argtypes = [ctypes.c_float]*4
GLES.glVertexAttribPointer.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_ubyte, ctypes.c_int, ctypes.c_void_p]
GLES.glReadPixels.argtypes = [ctypes.c_int]*4 + [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
GLES.glBufferData.argtypes = [ctypes.c_uint, ctypes.c_long, ctypes.c_void_p, ctypes.c_uint]
# 64位句柄/指针函数显式声明（默认 c_int 会截断 64 位指针）
EGL.eglInitialize.restype = ctypes.c_int
EGL.eglInitialize.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
EGL.eglChooseConfig.restype = ctypes.c_int
EGL.eglChooseConfig.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
EGL.eglBindAPI.restype = ctypes.c_uint
EGL.eglBindAPI.argtypes = [ctypes.c_uint]
EGL.eglCreateContext.restype = ctypes.c_void_p
EGL.eglCreateContext.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
EGL.eglCreatePbufferSurface.restype = ctypes.c_void_p
EGL.eglCreatePbufferSurface.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
EGL.eglMakeCurrent.restype = ctypes.c_int
EGL.eglMakeCurrent.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
GLES.glCreateShader.restype = ctypes.c_uint
GLES.glCreateProgram.restype = ctypes.c_uint
GLES.glGetAttribLocation.restype = ctypes.c_int
GLES.glGetAttribLocation.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
GLES.glGenBuffers.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
GLES.glGetError.restype = ctypes.c_uint
GLES.glDrawArrays.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
GLES.glViewport.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
GLES.glClear.argtypes = [ctypes.c_uint]
GLES.glGenFramebuffers.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
GLES.glBindFramebuffer.argtypes = [ctypes.c_uint, ctypes.c_uint]
GLES.glGenTextures.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
GLES.glBindTexture.argtypes = [ctypes.c_uint, ctypes.c_uint]
GLES.glTexImage2D.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
GLES.glTexParameteri.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
GLES.glFramebufferTexture2D.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
GLES.glCheckFramebufferStatus.restype = ctypes.c_uint
GLES.glCheckFramebufferStatus.argtypes = [ctypes.c_uint]

nodes = sorted(glob.glob("/dev/dri/renderD*"))
log(f"RENDER_NODES={nodes}")
drivers = {}
for n in nodes:
    try:
        drv = os.path.basename(os.readlink(f"/sys/class/drm/{os.path.basename(n)}/device/driver"))
    except OSError as e:
        drv = f"READLINK_FAIL({e})"
    drivers[n] = drv
log(f"NODE_DRIVERS={drivers}")
if not nodes:
    fail(2, "KERNEL_NO_RENDER_NODE")
pan_nodes = [n for n, d in drivers.items() if d == "panthor"]
if not pan_nodes:
    fail(2, f"KERNEL_DRIVER_NOT_PANTHOR {drivers}")
node = pan_nodes[0]
log(f"PROBE_TARGET={node}")

gpath = ctypes.util.find_library("gbm") or lib + "libgbm.so.1"
try:
    GBM = ctypes.CDLL(gpath)
except OSError as e:
    fail(10, f"GBM_MISSING {e}")
GBM.gbm_create_device.restype = ctypes.c_void_p
GBM.gbm_create_device.argtypes = [ctypes.c_int]

EGL.eglGetProcAddress.restype = ctypes.c_void_p
gPA = EGL.eglGetProcAddress(b"eglGetPlatformDisplayEXT")
EGL.eglGetPlatformDisplayEXT = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int))(gPA) if gPA else None
if not EGL.eglGetPlatformDisplayEXT:
    fail(3, "EGL_GET_PLATFORM_DISPLAY_MISSING")
# 生产路径（设备关联证据）：display 必须从“已核 panthor 节点”的 gbm_device 创建；
# 不用 surfaceless 平台兜底 —— surfaceless 默认设备可能是 llvmpipe，与本节点无关联。
fd = os.open(node, os.O_RDWR | os.O_CLOEXEC)
gbm_dev = GBM.gbm_create_device(fd)
if not gbm_dev:
    fail(3, f"GBM_DEVICE_CREATE_FAILED node={node}")
log(f"GBM_DEVICE_OK node={node} fd={fd}")
disp = EGL.eglGetPlatformDisplayEXT(EGL_PLATFORM_GBM_MESA, gbm_dev, None)
EERR = EGL.eglGetError()
if not disp:
    fail(3, f"EGL_GBM_DISPLAY_FAILED (gbm on {node}; platform=0x{EGL_PLATFORM_GBM_MESA:x}; eglGetError=0x{EERR:x}; production has no surfaceless fallback)")
maj, mi = ctypes.c_int(), ctypes.c_int()
if not EGL.eglInitialize(disp, ctypes.byref(maj), ctypes.byref(mi)):
    fail(3, f"EGL_DISPLAY_INIT_FAILED eglGetError=0x{EGL.eglGetError():x}")
log(f"EGL_DISPLAY_OK platform=gbm(0x{EGL_PLATFORM_GBM_MESA:x}) version={maj.value}.{mi.value}")
log(f"EGL_DEVICE_ASSOCIATION display<-gbm_device<-fd({node})<-driver=panthor")
disp_ext = EGL.eglQueryString(disp, EGL_EXTENSIONS)
log(f"EGL_DISPLAY_EXTENSIONS={(disp_ext or b'').decode(errors='replace')}")
log(f"EGL_VENDOR={EGL.eglQueryString(disp, EGL_VENDOR).decode(errors='replace')}")
log(f"EGL_VERSION={EGL.eglQueryString(disp, EGL_VERSION).decode(errors='replace')}")
log(f"EGL_CLIENT_APIS={EGL.eglQueryString(disp, EGL_CLIENT_APIS).decode(errors='replace')}")

SURFACE_MODE = None; surf = None; cfg = ctypes.c_void_p()
ctxA = (ctypes.c_int * 3)(0x3098, 2, EGL_NONE)
# 首选 pbuffer；config 无 PBUFFER_BIT 或建面失败 → 同一 display 的 surfaceless_context+FBO（保持设备关联）
cfgA = (ctypes.c_int * 16)(EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
                           EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE)
ncfg = ctypes.c_int()
okc = EGL.eglChooseConfig(disp, cfgA, ctypes.byref(cfg), 1, ctypes.byref(ncfg))
log(f"PBUFFER_CHOOSE_CONFIG ok={okc} n={ncfg.value} err=0x{EGL.eglGetError():x}")
if okc and ncfg.value >= 1:
    EGL.eglBindAPI(EGL_OPENGL_ES_API)
    ctx = EGL.eglCreateContext(disp, cfg, None, ctxA)
    log(f"CTX_CREATE(pbuffer-config) err=0x{EGL.eglGetError():x}")
    if ctx:
        pbA = (ctypes.c_int * 5)(EGL_WIDTH, W, EGL_HEIGHT, H, EGL_NONE)
        surf = EGL.eglCreatePbufferSurface(disp, cfg, pbA)
        log(f"PBUFFER_CREATE err=0x{EGL.eglGetError():x}")
        if surf:
            if not EGL.eglMakeCurrent(disp, surf, surf, ctx):
                fail(3, f"EGL_MAKE_CURRENT_FAILED(pbuffer) eglGetError=0x{EGL.eglGetError():x}")
            SURFACE_MODE = "pbuffer"
if SURFACE_MODE is None:
    has_sl = bool(disp_ext) and b"EGL_KHR_surfaceless_context" in disp_ext
    log(f"PBUFFER_UNAVAILABLE -> surfaceless_context+FBO fallback available={has_sl}")
    if not has_sl:
        fail(3, f"EGL_NO_PBUFFER_AND_NO_SURFACELESS_CONTEXT (driver-fault vs config mismatch logged above)")
    cfgA2 = (ctypes.c_int * 12)(EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
                                EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE)
    cfg = ctypes.c_void_p(); ncfg = ctypes.c_int()
    okc2 = EGL.eglChooseConfig(disp, cfgA2, ctypes.byref(cfg), 1, ctypes.byref(ncfg))
    log(f"FBO_CHOOSE_CONFIG ok={okc2} n={ncfg.value} err=0x{EGL.eglGetError():x}")
    if (not okc2 or ncfg.value < 1):
        # EGL_KHR_no_config_context：无 config 也可建 context（同一 GBM display，不切设备）
        if b"EGL_KHR_no_config_context" in (disp_ext or b""):
            cfg = ctypes.c_void_p(0)
            log("NO_CONFIG_PATH using EGL_KHR_no_config_context (config=NULL)")
        else:
            fail(3, f"EGL_CHOOSE_CONFIG_FAILED(fbo, no no-config ext) eglGetError=0x{EGL.eglGetError():x}")
    EGL.eglBindAPI(EGL_OPENGL_ES_API)
    ctx = EGL.eglCreateContext(disp, cfg, None, ctxA)
    if not ctx:
        fail(3, f"EGL_CREATE_CONTEXT_FAILED(fbo) eglGetError=0x{EGL.eglGetError():x}")
    if not EGL.eglMakeCurrent(disp, 0, 0, ctx):
        fail(3, f"EGL_MAKE_CURRENT_FAILED(fbo/surfaceless) eglGetError=0x{EGL.eglGetError():x}")
    SURFACE_MODE = "fbo-surfaceless"
log(f"EGL_CONTEXT_CURRENT mode={SURFACE_MODE}")

log(f"GL_RENDERER={GLES.glGetString(GL_RENDERER).decode(errors='replace')}")
log(f"GL_VERSION={GLES.glGetString(GL_VERSION).decode(errors='replace')}")
log(f"GLSL_VERSION={GLES.glGetString(GL_SHADING_LANGUAGE_VERSION).decode(errors='replace')}")
rend = GLES.glGetString(GL_RENDERER).decode(errors="replace").lower()
SOFTWARE = any(s in rend for s in ("llvmpipe", "softpipe", "swrast"))
if SOFTWARE and os.environ.get("FV_PROBE_ALLOW_SOFTWARE") != "1":
    fail(4, f"SOFTWARE_RENDERER_REFUSED {rend}")
if SOFTWARE:
    log("SOFTWARE_SMOKE=1 (程序自证烟测，非板 GPU 硬件通过)")

# FBO 模式：渲染目标为屏幕外纹理（同一 GBM display / panthor 设备）
if SURFACE_MODE == "fbo-surfaceless":
    fbo, tex = ctypes.c_uint(), ctypes.c_uint()
    GLES.glGenFramebuffers(1, ctypes.byref(fbo))
    GLES.glGenTextures(1, ctypes.byref(tex))
    GLES.glBindTexture(GL_TEXTURE_2D, tex)
    GLES.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    GLES.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    GLES.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, W, H, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
    GLES.glBindFramebuffer(GL_FRAMEBUFFER, fbo)
    GLES.glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0)
    st = GLES.glCheckFramebufferStatus(GL_FRAMEBUFFER)
    log(f"FBO_STATUS=0x{st:x} (complete=0x{GL_FRAMEBUFFER_COMPLETE:x}) GL_ERR={GLES.glGetError()}")
    if st != GL_FRAMEBUFFER_COMPLETE:
        fail(6, f"FBO_INCOMPLETE status=0x{st:x}")

VS = b"attribute vec2 a_pos; void main(){ gl_Position = vec4(a_pos, 0.0, 1.0); }"
FS = b"precision mediump float; void main(){ gl_FragColor = vec4(1.0, 0.0, 0.0, 1.0); }"
def shader(t, src):
    s = GLES.glCreateShader(t)
    buf = ctypes.c_char_p(src)
    GLES.glShaderSource(s, 1, ctypes.byref(buf), None)
    GLES.glCompileShader(s)
    ok = ctypes.c_int()
    GLES.glGetShaderiv(s, GL_COMPILE_STATUS, ctypes.byref(ok))
    if not ok.value: fail(6, f"SHADER_COMPILE_FAIL type={t:#x}")
    return s
prog = GLES.glCreateProgram()
GLES.glAttachShader(prog, shader(GL_VERTEX_SHADER, VS))
GLES.glAttachShader(prog, shader(GL_FRAGMENT_SHADER, FS))
GLES.glLinkProgram(prog)
lst = ctypes.c_int()
GLES.glGetProgramiv(prog, 0x8B82, ctypes.byref(lst))
log(f"PROGRAM_LINK_STATUS={lst.value}")
GLES.glUseProgram(prog)
# 三角形 (-0.8,-0.8),(0.8,-0.8),(0,0.8)：NDC 原点严格在内部（中心取红，角落取蓝）
verts = (ctypes.c_float * 6)(-0.8, -0.8, 0.8, -0.8, 0.0, 0.8)
vbo = ctypes.c_uint()
GLES.glGenBuffers(1, ctypes.byref(vbo))
GLES.glBindBuffer(GL_ARRAY_BUFFER, vbo)
GLES.glBufferData(GL_ARRAY_BUFFER, 24, verts, GL_STATIC_DRAW)
log(f"GL_ERR_AFTER_BUFFERDATA={GLES.glGetError()} VBO={vbo.value}")
loc = GLES.glGetAttribLocation(prog, b"a_pos")
log(f"ATTR_LOC={loc}")
GLES.glEnableVertexAttribArray(loc)
GLES.glVertexAttribPointer(loc, 2, GL_FLOAT, 0, 0, None)
log(f"GL_ERR_AFTER_VAP={GLES.glGetError()}")
GLES.glViewport(0, 0, W, H)
GLES.glClearColor(0.0, 0.0, 1.0, 1.0)
GLES.glClear(GL_COLOR_BUFFER_BIT)
GLES.glDrawArrays(GL_TRIANGLES, 0, 3)
log(f"GL_ERROR_AFTER_DRAW={GLES.glGetError()}")
GLES.glFinish()
px = (ctypes.c_ubyte * (W * H * 4))()
GLES.glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, px)
def at(x, y): i = (y * W + x) * 4; return tuple(px[i:i+4])
reds = sum(1 for i in range(W*H) if px[i*4]==255 and px[i*4+1]==0 and px[i*4+2]==0)
log(f"RED_PIXEL_COUNT={reds} SAMPLE_AT(16,16)={at(16,16)} AT(48,48)={at(48,48)}")
center, corner = at(W//2, H//2), at(3, 3)
log(f"PIXEL_CENTER_RGBA={center} PIXEL_CORNER_RGBA={corner}")
ok_c = center == (255, 0, 0, 255); ok_b = corner == (0, 0, 255, 255)
log(f"CHECK_CENTER_RED={ok_c} CHECK_CORNER_BLUE={ok_b}")
if not (ok_c and ok_b):
    fail(6, "PIXEL_VERIFY_FAILED")
if SOFTWARE:
    log("PROBE_RESULT=SOFTWARE_SELFTEST_RENDER_VERIFIED (程序自测成功；非板 GPU 硬件通过)")
else:
    log(f"PROBE_RESULT=GPU_RENDER_VERIFIED (hw path: gbm display on panthor node {node}, mode={SURFACE_MODE}; renderer={rend})")
out = os.environ.get("GPU_PROBE_OUTPUT_DIR")
if out:
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "process-maps.txt"), "w") as f:
        with open("/proc/self/maps") as m: f.write(m.read())
    with open(os.path.join(out, "readback-64x64.rgba"), "wb") as f: f.write(bytes(px))
    log(f"GPU_PROBE_ARTIFACTS={out}")
log("PROBE_EXIT=0")
sys.exit(0)
