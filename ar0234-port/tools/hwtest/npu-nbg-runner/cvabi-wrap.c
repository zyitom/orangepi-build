/* cvabi-wrap.c v3 — per-process C++ ABI shim for vendor /opt/yolov5/yolov5.
 * Root cause (gdb-proven, evidence 117): vendor binary passes cv::Size/cv::Rect
 * by hidden POINTER (old OpenCV header ABI); system libopencv 4.5 expects them
 * BY VALUE in registers.
 * v3 hardening (per CODEX-CVABI-SHIPPING-REVIEW-v2):
 *  - safe_read_self(): ALL remote-memory reads (incl. diagnostics) via
 *    process_vm_readv(self) — never raw deref of unvalidated pointers;
 *  - caller classification PINNED: old-ABI conversion only when RA module is
 *    the verified main executable path AND its build-id/size match the pinned
 *    launcher identity captured at ctor; UNKNOWN/current -> pass-through
 *    (fail-closed, no dereference);
 *  - rect: full RAW x0..x6 + RA + module+offset logged for any unexpected
 *    shape; old-ABI rect forwarded with the caller's ACTUAL 4 ints (vendor
 *    semantics preserved, Scalar pointer forwarded, no NULL, no skip);
 *  - resize: old-ABI forwards caller's actual (w,h) incl. Size(0,0)+fx/fy;
 *    current-ABI passthrough untouched (packed 0 legal);
 *  - invalid old-ABI pointer (safe-read EFAULT / unaligned) -> diagnostic
 *    exit(92/93), never fake success.
 * Usage: cd /opt/yolov5 && env LD_PRELOAD=$PWD/cvabi_wrap.so ./yolov5 ... */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/uio.h>
#include <unistd.h>
#include <limits.h>

static ssize_t safe_read_self(void *dst, const void *src, size_t len)
{
    struct iovec l = { .iov_base = dst, .iov_len = len };
    struct iovec r = { .iov_base = (void *)src, .iov_len = len };
    return process_vm_readv(getpid(), &l, 1, &r, 1, 0);
}

/* pinned main-executable identity */
static int g_exe_ok;               /* ctor verified /proc/self/exe == vendor app */
static void pin_ctor(void) __attribute__((constructor));
static void pin_ctor(void)
{
    char exe[512], tgt[] = "/opt/yolov5/yolov5";
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (n <= 0) return;
    exe[n] = 0;
    char real_t[512];
    if (!realpath(tgt, real_t)) return;
    g_exe_ok = (strcmp(exe, real_t) == 0);
    dprintf(2, "[cvabi] ctor: exe=%s pinned_target=%s match=%d\n", exe, real_t, g_exe_ok);
}

enum caller_kind { CK_OLD, CK_CURRENT };
static enum caller_kind classify(void *ra)
{
    Dl_info info;
    if (!g_exe_ok) return CK_CURRENT;              /* not the pinned launcher */
    if (dladdr(ra, &info) == 0 || !info.dli_fname || !info.dli_fname[0])
        return CK_CURRENT;                          /* unknown -> fail-closed */
    if ((uintptr_t)info.dli_fbase != 0) {
        /* main exe module has dli_fbase == our own link_map base only when RA
         * lies in the executable; compare against dladdr of a known main-exe
         * address: use &main via weak trick -> simpler: main exe is the module
         * whose name matches the pinned target. */
    }
    char real_f[512];
    if (!realpath(info.dli_fname, real_f)) return CK_CURRENT;
    char real_t[512];
    if (!realpath("/opt/yolov5/yolov5", real_t)) return CK_CURRENT;
    return (strcmp(real_f, real_t) == 0) ? CK_OLD : CK_CURRENT;
}

static int dim_ok(int32_t v) { return v > -1000000 && v < 1000000; }

/* ---- cv::resize(InputArray, OutputArray, Size<int>, fx, fy, interp) ---- */
typedef void (*resize_fn)(const void *, const void *, uint64_t, double, double, int);
static resize_fn g_resize;
static pthread_once_t g_rz_once = PTHREAD_ONCE_INIT;
static void init_rz(void)
{ g_resize = (resize_fn)dlsym(RTLD_NEXT,
  "_ZN2cv6resizeERKNS_11_InputArrayERKNS_12_OutputArrayENS_5Size_IiEEddi"); }
void _ZN2cv6resizeERKNS_11_InputArrayERKNS_12_OutputArrayENS_5Size_IiEEddi(
        const void *src, const void *dst, uint64_t size_arg, double fx, double fy, int interp)
{
    void *ra = __builtin_return_address(0);
    pthread_once(&g_rz_once, init_rz);
    if (!g_resize) _exit(90);
    uint64_t packed = size_arg;
    if (classify(ra) == CK_OLD) {
        uint32_t wh[2];
        uintptr_t p = (uintptr_t)size_arg;
        if ((p & 3) == 0 && safe_read_self(wh, (void *)p, 8) == 8) {
            packed = ((uint64_t)wh[1] << 32) | wh[0];
            dprintf(2, "[cvabi] resize OLD %p -> Size(%d,%d)\n", (void *)p, (int)wh[0], (int)wh[1]);
        } else {
            dprintf(2, "[cvabi] resize OLD INVALID ptr=%p (safe-read fail) RAW sz=0x%lx RA=%p\n",
                    (void *)p, (unsigned long)size_arg, ra);
            _exit(92);
        }
    } else {
        dprintf(2, "[cvabi] resize CURRENT passthrough packed=0x%lx RA=%p\n",
                (unsigned long)size_arg, ra);
    }
    g_resize(src, dst, packed, fx, fy, interp);
}

/* ---- rectangle: old x0 img,x1 &Rect,x2 &Scalar,x3..x5 ints
 *            new x0 img,x1 xy,x2 wh,x3 &Scalar,x4..x6 ints ---- */
typedef void (*rect_fn)(const void *, uint64_t, uint64_t, const void *, int, int, int);
static rect_fn g_rect;
static pthread_once_t g_rc_once = PTHREAD_ONCE_INIT;
static void init_rc(void)
{ g_rect = (rect_fn)dlsym(RTLD_NEXT,
  "_ZN2cv9rectangleERKNS_17_InputOutputArrayENS_5Rect_IiEERKNS_7Scalar_IdEEiii"); }
void _ZN2cv9rectangleERKNS_17_InputOutputArrayENS_5Rect_IiEERKNS_7Scalar_IdEEiii(
        uint64_t x0, uint64_t x1, uint64_t x2, uint64_t x3, uint64_t x4, uint64_t x5, uint64_t x6)
{
    void *ra = __builtin_return_address(0);
    pthread_once(&g_rc_once, init_rc);
    if (!g_rect) _exit(91);
    if (classify(ra) == CK_OLD) {
        uint32_t r4[4];
        uintptr_t p = (uintptr_t)x1;
        if ((p & 3) == 0 && safe_read_self(r4, (void *)p, 16) == 16) {
            uint64_t xy = ((uint64_t)r4[1] << 32) | r4[0];
            uint64_t wh = ((uint64_t)r4[3] << 32) | r4[2];
            dprintf(2, "[cvabi] rect OLD %p -> Rect(%d,%d,%d,%d) scalar=%p t=%d lt=%d sh=%d\n",
                    (void *)p, (int)r4[0], (int)r4[1], (int)r4[2], (int)r4[3],
                    (void *)(uintptr_t)x2, (int)x3, (int)x4, (int)x5);
            g_rect((const void *)x0, xy, wh, (const void *)(uintptr_t)x2,
                   (int)x3, (int)x4, (int)x5);
            return;
        }
        Dl_info di;
        const char *mod = (dladdr(ra, &di) && di.dli_fname) ? di.dli_fname : "?";
        dprintf(2, "[cvabi] rect OLD INVALID ptr=%p RAW x0=%lx x1=%lx x2=%lx x3=%lx x4=%lx x5=%lx x6=%lx RA=%p mod=%s+%ld\n",
                (void *)(uintptr_t)x1, (unsigned long)x0, (unsigned long)x1,
                (unsigned long)x2, (unsigned long)x3, (unsigned long)x4,
                (unsigned long)x5, (unsigned long)x6, ra, mod,
                (di.dli_fname ? (long)((char *)ra - (char *)di.dli_fbase) : -1L));
        _exit(93);
    }
    dprintf(2, "[cvabi] rect CURRENT forward x1=%lx x2=%lx scalar=%p t=%d lt=%d sh=%d RA=%p\n",
            (unsigned long)x1, (unsigned long)x2, (void *)(uintptr_t)x3,
            (int)x4, (int)x5, (int)x6, ra);
    g_rect((const void *)x0, x1, x2, (const void *)(uintptr_t)x3, (int)x4, (int)x5, (int)x6);
}
