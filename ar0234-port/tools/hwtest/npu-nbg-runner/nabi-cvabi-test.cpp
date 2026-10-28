/* nabi-cvabi-test.cpp — native CURRENT-ABI OpenCV reference client for the
 * cvabi-wrap.so shim (v4). Single-purpose: prove the shim is semantically
 * neutral for a real current-ABI caller. Oracle = BYTE-IDENTICAL stdout
 * between a plain run and a shim run (diff must be empty, rc0).
 *
 * Provenance of the default label (NOT invented; extracted from the pinned
 * vendor binary 5cdd2677…, see NPU-ABI-IMPLEMENTATION-REVIEW.md):
 *   draw_objects label = sprintf(buf, "%s %.1f%%", classname, prob*100)
 *   (format string at vendor .rodata 0xc340; sprintf callsite 0x40cc-0x40e0)
 *   -> observed run: class "dog", prob 0.87 -> "dog 87.0%".
 * argv[1] may override the text for additional cases (must be IDENTICAL for
 * both plain and shim runs of a comparison; it is not a vendor claim).
 *
 * Identity honesty (per CODEX-NATIVE-HARNESS-REVIEW 1/2): ALL identity records
 * (OpenCV version, loaded libopencv paths from /proc/self/maps, raw dump
 * status) go to STDERR — they contain ASLR addresses and (under the shim)
 * per-run [cvabi] logs, so raw stderr is per-run evidence and is NOT diffed.
 * STDOUT is deterministic semantic output: plain vs shim `diff` must be empty.
 * exec must, per run: sha256sum every libopencv path listed on stderr; keep
 * the full stderr; and cmp every raw dump of the fixed 14-case manifest below
 * (missing/empty dump or any dump IO error = nonzero rc, never a pass).
 * Only a run whose loaded core/imgproc SHA match the board pins (89641cd0/
 * 686a8558) may be cited as a vendor-geometry reference; a run against
 * distro libs proves current-ABI passthrough equivalence ONLY (state the
 * mode in the report; bind pinned libs via LD_LIBRARY_PATH on a staging
 * copy, never by replacing system libraries).
 *
 * Build (board or Orin arm64, libopencv-dev present):
 *   g++ -O2 -Wall -o nabi-cvabi-test nabi-cvabi-test.cpp \
 *       $(pkg-config --cflags --libs opencv4)
 * Run:
 *   ./nabi-cvabi-test                                > /tmp/nabi-plain.out 2> /tmp/nabi-plain.err
 *   LD_PRELOAD=... /opt/yolov5/cvabi_wrap.so path ./nabi-cvabi-test > /tmp/nabi-shim.out 2> /tmp/nabi-shim.err
 *   diff /tmp/nabi-plain.out /tmp/nabi-shim.out      # semantic stdout: MUST be empty (rc0)
 *   # stderr: do NOT diff raw (ASLR + [cvabi] per-run logs); instead verify the
 *   # shim .err shows the expected [cvabi] getTextSize/putText lines and run
 *   # sha256sum over the libopencv paths from each .err (record per run).
 * Optional raw-buffer comparison (primary byte oracle over the digests):
 *   NABI_DUMP_DIR=/tmp/nabi-plain  ./nabi-cvabi-test                2> /tmp/nabi-plain.err
 *   NABI_DUMP_DIR=/tmp/nabi-shim  LD_PRELOAD=… ./nabi-cvabi-test    2> /tmp/nabi-shim.err
 *   # the program prints its fixed 14-name dump manifest; cmp each exactly:
 *   for n in normal origin0 negative edge outside t2b_normal t2b_origin0 \
 *            t2b_negative t2b_edge t2b_outside t3_resize_fx t4_resize_size \
 *            t5_rect_outline t6_rect_filled; do
 *       cmp /tmp/nabi-plain/$n.bin /tmp/nabi-shim/$n.bin || exit 1; done
 * rc: 0 pass; 1 failed assertion; 2 dump IO failure; 3 dump manifest incomplete.
 */
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <sys/stat.h>
#include <opencv2/core.hpp>
#include <opencv2/imgproc.hpp>

/* FNV-1a 64 (standard offset basis 0xcbf29ce484222325 / prime
 * 0x00000100000001b3) over the full byte content. DIAGNOSTIC ONLY — the
 * primary oracles are the semantic stdout diff and the raw dump cmp. */
static uint64_t fnv1a(const cv::Mat &m)
{
    uint64_t h = 14695981039346656037ULL;
    for (int r = 0; r < m.rows; r++) {
        const uint8_t *p = m.ptr<uint8_t>(r);
        size_t n = (size_t)m.cols * m.elemSize();   /* bytes per row */
        for (size_t c = 0; c < n; c++) { h ^= p[c]; h *= 1099511628211ULL; }
    }
    return h;
}

/* raw dump: fail-hard. Path truncation, open error, short write, flush or
 * close error each print a FAIL assert on stdout and exit(2) — a broken dump
 * must never be reported as success. */
static void dump_if(const char *name, const cv::Mat &m)
{
    const char *dir = getenv("NABI_DUMP_DIR");
    if (!dir || !dir[0]) return;
    char path[512];
    int need = snprintf(path, sizeof path, "%s/%s.bin", dir, name);
    if (need < 0 || (size_t)need >= sizeof path) {
        fprintf(stderr, "[nabi] dump %s FAIL(path truncated)\n", name);
        printf("A dump %s FAIL(path truncated)\n", name);
        exit(2);
    }
    FILE *f = fopen(path, "wb");
    if (!f) {
        fprintf(stderr, "[nabi] dump %s FAIL(open %s)\n", name, path);
        printf("A dump %s FAIL(open)\n", name);
        exit(2);
    }
    size_t rowbytes = (size_t)m.cols * m.elemSize();
    for (int r = 0; r < m.rows; r++) {
        size_t w = fwrite(m.ptr<uint8_t>(r), 1, rowbytes, f);
        if (w != rowbytes) {
            fprintf(stderr, "[nabi] dump %s FAIL(short write row %d: %zu/%zu)\n",
                    name, r, w, rowbytes);
            printf("A dump %s FAIL(short write)\n", name);
            fclose(f);
            exit(2);
        }
    }
    if (fflush(f) != 0 || ferror(f) || fclose(f) != 0) {
        fprintf(stderr, "[nabi] dump %s FAIL(flush/close)\n", name);
        printf("A dump %s FAIL(flush/close)\n", name);
        exit(2);
    }
    fprintf(stderr, "[nabi] dump %s OK -> %s\n", name, path);
}

/* bounding box of pixels differing from reference (for geometry checks) */
static bool diff_bbox(const cv::Mat &a, const cv::Mat &b, int *x0, int *y0, int *x1, int *y1)
{
    bool any = false;
    for (int r = 0; r < a.rows; r++) {
        const uint8_t *pa = a.ptr<uint8_t>(r), *pb = b.ptr<uint8_t>(r);
        for (int c = 0; c < a.cols * a.channels(); c++)
            if (pa[c] != pb[c]) {
                int px = c / a.channels(), py = r;
                if (!any) { *x0 = *x1 = px; *y0 = *y1 = py; any = true; }
                else {
                    if (px < *x0) *x0 = px;
                    if (px > *x1) *x1 = px;
                    if (py < *y0) *y0 = py;
                    if (py > *y1) *y1 = py;
                }
            }
    }
    return any;
}

#define A_CHECK(cond) do { printf("A %s:%d %s %s\n", __FILE__, __LINE__, \
        #cond, (cond) ? "OK" : "FAIL"); if (!(cond)) return 1; } while (0)

static void print_identity(void)
{
    /* stderr: identity contains ASLR addresses — per-run evidence only */
    fprintf(stderr, "[nabi] opencv=%s\n", CV_VERSION);
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) {
        fprintf(stderr, "[nabi] maps unavailable\n");
        return;
    }
    char line[1024];
    while (fgets(line, sizeof line, f))
        if (strstr(line, "libopencv")) fprintf(stderr, "[nabi] maps %s", line);
    fclose(f);
}

/* count of bytes differing from the flat background value 32 */
static int nonzero_vs_bg(const cv::Mat &m)
{
    int n = 0;
    for (int r = 0; r < m.rows; r++) {
        const uint8_t *p = m.ptr<uint8_t>(r);
        for (int c = 0; c < m.cols * m.channels(); c++) n += (p[c] != 32);
    }
    return n;
}

int main(int argc, char **argv)
{
    print_identity();

    /* exact vendor draw label: "%s %.1f%%" (vendor .rodata 0xc340),
     * observed repeat-run values: classname "dog", prob 0.87. */
    char label[128];
    if (argc > 1) snprintf(label, sizeof label, "%s", argv[1]);
    else          snprintf(label, sizeof label, "%s %.1f%%", "dog", 87.0);
    printf("I label=[%s]\n", label);

    /* T1: getTextSize with the exact vendor draw parameters
     * (fontFace=0, fontScale=0.5, thickness=1). */
    int baseLine = -12345;
    cv::Size ts = cv::getTextSize(label, 0, 0.5, 1, &baseLine);
    printf("T1 getTextSize -> %dx%d baseline=%d\n", ts.width, ts.height, baseLine);
    A_CHECK(ts.width > 0 && ts.height > 0 && baseLine >= 0);

    /* T2: putText rendering. putText org = bottom-left of text; for the
     * in-bounds normal case the changed-pixel bbox must sit inside the
     * extent derived from T1 (catches silent translation/mis-shaping):
     *   x in [org.x, org.x + ts.width] (2px tol)
     *   y in [org.y - ts.height - baseLine - 2, org.y + baseLine + 2] */
    cv::Mat img(576, 768, CV_8UC3, cv::Scalar(32, 32, 32));
    const cv::Point pts[] = { cv::Point(133, 215), cv::Point(0, 0),
                              cv::Point(-40, -10), cv::Point(767, 575),
                              cv::Point(800, 600) };
    const char *names[] = { "normal", "origin0", "negative", "edge", "outside" };
    for (int i = 0; i < 5; i++) {
        cv::Mat one = img.clone();
        cv::putText(one, label, pts[i], 0, 0.5, cv::Scalar(0, 0, 0), 1, 8, false);
        printf("T2 putText %s pt=(%d,%d) fnv=%016llx nz=%d\n", names[i],
               pts[i].x, pts[i].y, (unsigned long long)fnv1a(one), nonzero_vs_bg(one));
        dump_if(names[i], one);
        if (i == 0) {   /* normal case: geometry must match T1 extent */
            int x0, y0, x1, y1;
            bool drew = diff_bbox(img, one, &x0, &y0, &x1, &y1);
            printf("T2g bbox normal x=[%d,%d] y=[%d,%d] drew=%d\n",
                   x0, x1, y0, y1, (int)drew);
            A_CHECK(drew);
            A_CHECK(x0 >= pts[0].x && x1 <= pts[0].x + ts.width + 2);
            A_CHECK(y0 >= pts[0].y - ts.height - baseLine - 2 &&
                    y1 <= pts[0].y + baseLine + 2);
        }
        cv::Mat two = img.clone();
        cv::putText(two, "blo", pts[i], 0, 0.5, cv::Scalar(255, 255, 255), 1, 8, true);
        printf("T2b putText-blo %s pt=(%d,%d) fnv=%016llx nz=%d\n", names[i],
               pts[i].x, pts[i].y, (unsigned long long)fnv1a(two), nonzero_vs_bg(two));
        char nm[64]; snprintf(nm, sizeof nm, "t2b_%s", names[i]);
        dump_if(nm, two);
    }

    /* T3: resize current-ABI — Size(0,0)+fx/fy (packed zero is legal and
     * must NOT be treated as an old-ABI pointer). */
    cv::Mat src(240, 320, CV_8UC3, cv::Scalar(10, 20, 30));
    cv::Mat dst;
    cv::resize(src, dst, cv::Size(0, 0), 0.5, 0.5, 1);
    printf("T3 resize fx/fy -> %dx%d fnv=%016llx\n", dst.cols, dst.rows,
           (unsigned long long)fnv1a(dst));
    A_CHECK(dst.cols == 160 && dst.rows == 120);
    dump_if("t3_resize_fx", dst);

    /* T4: resize current-ABI — explicit Size. */
    cv::Mat dst2;
    cv::resize(src, dst2, cv::Size(64, 48), 0, 0, 1);
    printf("T4 resize Size -> %dx%d fnv=%016llx\n", dst2.cols, dst2.rows,
           (unsigned long long)fnv1a(dst2));
    A_CHECK(dst2.cols == 64 && dst2.rows == 48);
    dump_if("t4_resize_size", dst2);

    /* T5/T6: rectangle current-ABI — outline and filled (non-NULL Scalar). */
    cv::Mat ra_ = img.clone();
    cv::rectangle(ra_, cv::Rect(134, 216, 174, 337), cv::Scalar(255, 0, 0), 1, 8, 0);
    printf("T5 rect outline fnv=%016llx\n", (unsigned long long)fnv1a(ra_));
    dump_if("t5_rect_outline", ra_);
    cv::Mat rb = img.clone();
    cv::rectangle(rb, cv::Rect(133, 83, 236, 17), cv::Scalar(255, 255, 255), -1, 8, 0);
    printf("T6 rect filled fnv=%016llx\n", (unsigned long long)fnv1a(rb));
    dump_if("t6_rect_filled", rb);

    /* fixed raw-dump manifest (CODEX-HARNESS-REVIEW-2 #1/#2): the expected
     * set is complete and known here — any missing/empty file is a hard
     * failure; cmp of every name is mandatory in the run recipe. */
    static const char *expected[] = {
        "normal", "origin0", "negative", "edge", "outside",
        "t2b_normal", "t2b_origin0", "t2b_negative", "t2b_edge", "t2b_outside",
        "t3_resize_fx", "t4_resize_size", "t5_rect_outline", "t6_rect_filled"
    };
    const char *dir = getenv("NABI_DUMP_DIR");
    if (dir && dir[0]) {
        int missing = 0;
        for (size_t i = 0; i < sizeof expected / sizeof expected[0]; i++) {
            char path[512];
            int need = snprintf(path, sizeof path, "%s/%s.bin", dir, expected[i]);
            struct stat st;
            if (need < 0 || (size_t)need >= sizeof path ||
                stat(path, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size == 0) {
                fprintf(stderr, "[nabi] manifest %s MISSING/EMPTY\n", expected[i]);
                printf("A dump-manifest %s FAIL(missing/empty)\n", expected[i]);
                missing++;
            }
        }
        if (missing) return 3;
        printf("A dump-manifest %zu/%zu files present OK\n",
               sizeof expected / sizeof expected[0], sizeof expected / sizeof expected[0]);
    }

    printf("DONE rc=0\n");
    return 0;
}
