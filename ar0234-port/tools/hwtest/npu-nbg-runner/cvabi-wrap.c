#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static int __attribute__((noinline)) caller_old_from(void *ra)
{
    Dl_info info;
    if (dladdr(ra, &info) == 0)
        return 1; /* no info: static/main-exe frame, treat as old (vendor launcher) */
    if (info.dli_fname == NULL || info.dli_fname[0] == '\0')
        return 1;
    const char *base = strrchr(info.dli_fname, '/');
    base = base ? base + 1 : info.dli_fname;
    /* Old-ABI callers live in the vendor main executable (get_input_data /
     * draw_objects, gdb-verified). Anything from a shared library (e.g. the
     * libopencv-internal recursive current-ABI calls seen in LD_DEBUG) is new. */
    return (strcmp(base, "yolov5") == 0);
}
static int sane_dim(int32_t v) { return v > -65536 && v < 65536; }

/* ---- cv::resize(InputArray, OutputArray, Size<int>, fx, fy, interp) ---- */
typedef void (*resize_fn)(const void*, const void*, uint64_t, double, double, int);
static resize_fn g_resize;
static pthread_once_t g_resize_once = PTHREAD_ONCE_INIT;
static void init_resize(void)
{
    g_resize = (resize_fn)dlsym(RTLD_NEXT,
        "_ZN2cv6resizeERKNS_11_InputArrayERKNS_12_OutputArrayENS_5Size_IiEEddi");
}
void _ZN2cv6resizeERKNS_11_InputArrayERKNS_12_OutputArrayENS_5Size_IiEEddi(
        const void* src, const void* dst, uint64_t size_arg, double fx, double fy, int interp)
{
    void *ra_ = __builtin_return_address(0); /* capture x30 BEFORE any call clobbers it */
    pthread_once(&g_resize_once, init_resize);
    if (!g_resize) _exit(90);
    uint64_t packed = size_arg;
    if (caller_old_from(ra_)) {
        uintptr_t p = (uintptr_t)size_arg;
        if (p != 0 && (p & 3) == 0) {
            int32_t w = *(volatile int32_t*)p;
            int32_t h = *(volatile int32_t*)(p + 4);
            if (sane_dim(w) && sane_dim(h) && (w != 0 || h != 0 || p > 0x10000)) {
                if (w != 0 || h != 0) { /* non-zero Size: repack */
                    packed = ((uint64_t)(uint32_t)h << 32) | (uint32_t)(uint32_t)w;
                    dprintf(2, "[cvabi] resize old-ABI %p -> Size(%d,%d)\n", (void*)p, w, h);
                } else if (p > 0x10000) { /* Size(0,0) by-ref is legal: forward packed 0 */
                    packed = 0;
                    dprintf(2, "[cvabi] resize old-ABI %p -> Size(0,0) fx/fy path\n", (void*)p);
                }
            } else {
                dprintf(2, "[cvabi] resize old-ABI %p dims insane; forwarding raw\n", (void*)p);
            }
        } else {
            dprintf(2, "[cvabi] resize old-ABI arg not aligned ptr; forwarding raw\n");
        }
    } else {
        dprintf(2, "[cvabi] resize new-ABI passthrough (packed=0x%lx)\n", (unsigned long)size_arg);
    }
    g_resize(src, dst, packed, fx, fy, interp);
}

/* ---- cv::rectangle(InputOutputArray, Rect<int>, const Scalar<double>&, t, lt, sh) ----
 * new-ABI registers: x0 img, x1,x2 Rect-byval(xy,wh), x3 &Scalar, x4 t, x5 lt, x6 sh
 * old-ABI registers: x0 img, x1 &Rect,       x2 &Scalar,  x3 t,   x4 lt,  x5 sh
 * wrapper captures x0..x6 raw; branch by caller and emit new-ABI layout. */
typedef void (*rect_fn)(const void*, uint64_t, uint64_t, const void*, int, int, int);
static rect_fn g_rect;
static pthread_once_t g_rect_once = PTHREAD_ONCE_INIT;
static void init_rect(void)
{
    g_rect = (rect_fn)dlsym(RTLD_NEXT,
        "_ZN2cv9rectangleERKNS_17_InputOutputArrayENS_5Rect_IiEERKNS_7Scalar_IdEEiii");
}
void _ZN2cv9rectangleERKNS_17_InputOutputArrayENS_5Rect_IiEERKNS_7Scalar_IdEEiii(
        uint64_t x0, uint64_t x1, uint64_t x2, uint64_t x3, uint64_t x4, uint64_t x5, uint64_t x6)
{
    void *ra_ = __builtin_return_address(0);
    pthread_once(&g_rect_once, init_rect);
    if (!g_rect) _exit(91);
    if (caller_old_from(ra_)) {
        uintptr_t p = (uintptr_t)x1;
        if (p != 0 && (p & 3) == 0) {
            int32_t x = *(volatile int32_t*)p;
            int32_t y = *(volatile int32_t*)(p + 4);
            int32_t w = *(volatile int32_t*)(p + 8);
            int32_t h = *(volatile int32_t*)(p + 12);
            if (sane_dim(x) && sane_dim(y) && sane_dim(w) && sane_dim(h)) {
                uint64_t xy = ((uint64_t)(uint32_t)y << 32) | (uint32_t)x;
                uint64_t wh = ((uint64_t)(uint32_t)h << 32) | (uint32_t)w;
                dprintf(2, "[cvabi] rect old-ABI %p -> Rect(%d,%d,%d,%d) color=%p t=%d lt=%d sh=%d\n",
                        (void*)p, x, y, w, h, (void*)(uintptr_t)x2, (int)x3, (int)x4, (int)x5);
                g_rect((const void*)x0, xy, wh, (const void*)(uintptr_t)x2,
                       (int)x3, (int)x4, (int)x5);
                return;
            }
        }
        dprintf(2, "[cvabi] rect old-ABI ptr invalid p=%p al=%d vals=%d,%d,%d,%d -> SKIPPED (garbage Rect, no NULL-color call)\n",
                (void*)x1, (int)((uintptr_t)x1 & 3),
                (p?(int)*(volatile int32_t*)p:-1), (p?(int)*(volatile int32_t*)(p+4):-1),
                (p?(int)*(volatile int32_t*)(p+8):-1), (p?(int)*(volatile int32_t*)(p+12):-1));
        return; /* skip: calling with garbage Rect/NULL color is UB; v1 showed lib no-ops these */
    }
    dprintf(2, "[cvabi] rect new-ABI passthrough (color=%p t=%d lt=%d sh=%d)\n",
            (void*)(uintptr_t)x3, (int)x4, (int)x5, (int)x6);
    g_rect((const void*)x0, x1, x2, (const void*)(uintptr_t)x3, (int)x4, (int)x5, (int)x6);
}
