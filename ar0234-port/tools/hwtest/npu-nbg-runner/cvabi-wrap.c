/* cvabi-wrap.c v4 — per-process C++ ABI shim for vendor /opt/yolov5/yolov5.
 * Root cause (gdb-proven, evidence 117): vendor binary passes cv::Size/cv::Rect
 * by hidden POINTER (old OpenCV header ABI); system libopencv 4.5 expects them
 * BY VALUE in registers.
 * v4 (per CODEX audit of NPU-ABI-AUDIT.md; disasm-proven against pin-identical
 * vendor 5cdd2677… / libimgproc 686a8558…): two more old↔new ABI breaks fixed.
 *  - getTextSize: vendor passes hidden sret in x8, IGNORES x0 and reads
 *    Size{w,h} back from *x8 after the call; libopencv 4.5 returns Size packed
 *    in x0 and never writes x8 -> vendor consumed uninitialized stack (the
 *    only source of the form-A/B garbage label rects and 3/10 PNG outliers).
 *    Fixed by an AArch64 asm entry trampoline (see contract below) + hidden
 *    helper: real Size is forwarded AND written (exactly 8 bytes, fault-
 *    tolerant) through the caller's x8 slot. Diagnostic exit(94), no fake.
 *  - putText: vendor passes &Point in x2; lib unpacks Point PACKED from x2
 *    (low32=x, high32=y) -> text origin was a truncated stack pointer, text
 *    was silently absent in EVERY run. Scalar stays by hidden ref in x4 on
 *    BOTH sides (scalarToRawData(x0=x4)) - no conversion. Diagnostic
 *    exit(95) on invalid Point pointer.
 * v4 entry contract (getTextSize only; the only symbol needing caller x8):
 *   a top-level asm symbol captures x8->x4 and x30->x5 BEFORE any C prologue
 *   (a `register ... asm("x8")` local variable is NOT a guaranteed parameter
 *   contract across compilers/optimizations), keeps x0..x3/d0 untouched, then
 *   tail-branches to the hidden noinline helper so the helper's packed-x0
 *   return goes straight back to the caller. `bti c` is a NOP on non-BTI
 *   mappings and satisfies indirect-call landing if the shim is built with
 *   branch protection. Current-ABI callers: x2/x8 passthrough, packed return.
 * v3 hardening (per CODEX-CVABI-SHIPPING-REVIEW-v2):
 *  - safe_read_self(): ALL remote-memory reads (incl. diagnostics) via
 *    process_vm_readv(self) — never raw deref of unvalidated pointers;
 *  - caller classification is a COARSE PATH GUARD only: ctor verifies
 *    /proc/self/exe == /opt/yolov5/yolov5 (realpath compare; NO build-id/
 *    size check here — the full vendor/OpenCV SHA-256 identity pin is
 *    enforced by yolo-launch.sh before exec); UNKNOWN -> pass-through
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
#include <stdlib.h>

static ssize_t safe_read_self(void *dst, const void *src, size_t len)
{
    struct iovec l = { .iov_base = dst, .iov_len = len };
    struct iovec r = { .iov_base = (void *)src, .iov_len = len };
    return process_vm_readv(getpid(), &l, 1, &r, 1, 0);
}

/* v4: fault-tolerant self write (same philosophy as safe_read_self):
 * EFAULT on a bad target instead of killing the process. */
static int safe_write_self(void *dst, const void *src, size_t len)
{
    struct iovec l = { .iov_base = (void *)src, .iov_len = len };
    struct iovec r = { .iov_base = dst, .iov_len = len };
    return process_vm_writev(getpid(), &l, 1, &r, 1, 0) == (ssize_t)len;
}

/* coarse path guard only (launcher yolo-launch.sh provides the real
 * SHA-256 identity pin of vendor exe + OpenCV libs before exec). */
static int g_exe_ok;
static void pin_ctor(void) __attribute__((constructor));
static void pin_ctor(void)
{
    char exe[PATH_MAX], real_t[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (n <= 0) return;
    exe[n] = 0;
    if (!realpath("/opt/yolov5/yolov5", real_t)) return;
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
    char real_f[PATH_MAX], real_t[PATH_MAX];
    if (!realpath(info.dli_fname, real_f)) return CK_CURRENT;
    if (!realpath("/opt/yolov5/yolov5", real_t)) return CK_CURRENT;
    return (strcmp(real_f, real_t) == 0) ? CK_OLD : CK_CURRENT;
}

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
        Dl_info di = {0};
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

/* ---- getTextSize(const string&, int, double, int, int*) -> Size  [v4]
 * vendor/old registers on entry: x0=&text w1=face d0=scale w2=thickness
 *   x3=&baseLine x8=sret(Size) x30=return address
 * lib/new: same named args; returns Size packed in x0 (disasm: bfxil/bfi
 * epilogue, baseLine written via *x3, x8 never touched).
 * The interposed symbol is a pure-asm trampoline: it captures the caller's
 * x8 and x30 into explicit helper arguments x4/x5 BEFORE any compiler
 * prologue can clobber them (no `register asm("x8")` reliance), then
 * tail-branches; helper returns packed Size in x0 straight to the caller.
 * Do NOT use a >16-byte struct return here: the compiler would copy the
 * whole object over *x8 and clobber the baseLine int that lives right
 * behind the 8-byte Size slot in the vendor frame. ---- */
typedef uint64_t (*gts_fn)(const void *, int, double, int, int *);
static gts_fn g_gts;
static pthread_once_t g_gts_once = PTHREAD_ONCE_INIT;
static void init_gts(void)
{ g_gts = (gts_fn)dlsym(RTLD_NEXT,
  "_ZN2cv11getTextSizeERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEidiPi"); }

/* static+local symbol (no PLT/LTO rewrite; `used` guards asm-only reference,
 * `noinline` keeps the entry contract observable). */
__attribute__((noinline, used)) static uint64_t
cvabi_gts_helper(const void *text, int fontFace, double fontScale,
                 int thickness, int *baseLine, void *sret, void *caller_ra)
{
    pthread_once(&g_gts_once, init_gts);
    if (!g_gts) _exit(97);
    uint64_t packed = g_gts(text, fontFace, fontScale, thickness, baseLine);
    if (classify(caller_ra) == CK_OLD) {
        if (!sret || ((uintptr_t)sret & 7)) {
            dprintf(2, "[cvabi] getTextSize OLD INVALID sret=%p RA=%p\n", sret, caller_ra);
            _exit(94);
        }
        uint32_t wh[2] = { (uint32_t)packed, (uint32_t)(packed >> 32) };
        if (!safe_write_self(sret, wh, 8)) {
            dprintf(2, "[cvabi] getTextSize OLD UNWRITABLE sret=%p RA=%p\n", sret, caller_ra);
            _exit(94);
        }
        dprintf(2, "[cvabi] getTextSize OLD sret=%p -> Size(%u,%u)\n",
                sret, (unsigned)wh[0], (unsigned)wh[1]);
    }
    return packed;
}

__asm__(
    ".text\n"
    ".balign 4\n"
    ".globl _ZN2cv11getTextSizeERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEidiPi\n"
    ".type  _ZN2cv11getTextSizeERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEidiPi, %function\n"
    "_ZN2cv11getTextSizeERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEidiPi:\n"
    "   bti c\n"            /* NOP on non-BTI mappings; BTI-safe if enabled */
    "   mov x4, x8\n"       /* caller's hidden sret slot -> helper arg 6 */
    "   mov x5, x30\n"      /* caller's original RA -> helper arg 7 */
    "   b   cvabi_gts_helper\n"
    ".size _ZN2cv11getTextSizeERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEidiPi, .-_ZN2cv11getTextSizeERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEidiPi\n"
);

/* ---- putText(IOArray, const string&, Point, int, double, const Scalar&,
 *               int, int, bool)  [v4]
 * vendor/old registers: x0=img x1=&text x2=&Point w3=face d0=scale
 *   x4=&Scalar w5=thickness w6=lineType w7=bottomLeftOrigin
 * lib/new: identical except x2 = Point PACKED (disasm: sbfiz/asr unpack;
 *   Scalar stays by hidden ref in x4 via scalarToRawData on both sides).
 * Single conversion: &Point -> packed. The C signature below maps to the
 * vendor register layout exactly; for CK_CURRENT callers x2 already holds
 * the packed Point and is forwarded untouched. No x8 involvement. ---- */
typedef void (*pt_fn)(const void *, const void *, uint64_t, int, double,
                      uint64_t, int, int, int);
static pt_fn g_pt;
static pthread_once_t g_pt_once = PTHREAD_ONCE_INIT;
static void init_pt(void)
{ g_pt = (pt_fn)dlsym(RTLD_NEXT,
  "_ZN2cv7putTextERKNS_17_InputOutputArrayERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEENS_6Point_IiEEidNS_7Scalar_IdEEiib"); }
void _ZN2cv7putTextERKNS_17_InputOutputArrayERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEENS_6Point_IiEEidNS_7Scalar_IdEEiib(
        const void *img, const void *text, uint64_t point_arg, int fontFace,
        double fontScale, uint64_t scalar_arg, int thickness, int lineType, int bottomLeftOrigin)
{
    void *ra = __builtin_return_address(0);
    pthread_once(&g_pt_once, init_pt);
    if (!g_pt) _exit(98);
    uint64_t packed = point_arg;
    if (classify(ra) == CK_OLD) {
        uint32_t xy[2];
        uintptr_t p = (uintptr_t)point_arg;
        if ((p & 3) == 0 && safe_read_self(xy, (void *)p, 8) == 8) {
            packed = ((uint64_t)xy[1] << 32) | xy[0];
            dprintf(2, "[cvabi] putText OLD %p -> Point(%d,%d) scalar=%p t=%d lt=%d blo=%d\n",
                    (void *)p, (int)xy[0], (int)xy[1],
                    (void *)(uintptr_t)scalar_arg, thickness, lineType, bottomLeftOrigin);
        } else {
            dprintf(2, "[cvabi] putText OLD INVALID ptr=%p RAW pt=0x%lx RA=%p\n",
                    (void *)p, (unsigned long)point_arg, ra);
            _exit(95);
        }
    }
    g_pt(img, text, packed, fontFace, fontScale, scalar_arg,
         thickness, lineType, bottomLeftOrigin);
}
