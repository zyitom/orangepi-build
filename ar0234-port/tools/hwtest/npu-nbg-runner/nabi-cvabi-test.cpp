/* nabi-cvabi-test.cpp — native CURRENT-ABI OpenCV reference client for the
 * cvabi-wrap.so shim (v4). Purpose: prove the shim is semantically neutral
 * for a real current-ABI caller (plain build vs LD_PRELOAD=shim run must
 * produce BYTE-IDENTICAL stdout). NOT a board-automated suite; executed
 * manually per README "ABI 回归" section (exec lane, board).
 *
 * Build (board, libopencv-dev present):
 *   g++ -O2 -Wall -o nabi-cvabi-test nabi-cvabi-test.cpp \
 *       $(pkg-config --cflags --libs opencv4)
 * Run (two processes, diff must be empty):
 *   ./nabi-cvabi-test                         > /tmp/nabi-plain.txt
 *   LD_PRELOAD=/opt/yolov5/cvabi_wrap.so ./nabi-cvabi-test > /tmp/nabi-shim.txt
 *   diff /tmp/nabi-plain.txt /tmp/nabi-shim.txt   # rc0, no output
 * Every T-line must be identical across runs; every A-line must be OK.
 */
#include <cstdio>
#include <cstdint>
#include <opencv2/core.hpp>
#include <opencv2/imgproc.hpp>

static uint64_t pixel_sum(const cv::Mat &m, int *nonzero)
{
    uint64_t s = 0; int n = 0;
    for (int r = 0; r < m.rows; r++) {
        const uint8_t *p = m.ptr<uint8_t>(r);
        for (int c = 0; c < m.cols * m.channels(); c++) {
            s += p[c];
            if (p[c]) n++;
        }
    }
    if (nonzero) *nonzero = n;
    return s;
}

#define A_CHECK(cond) do { printf("A %s:%d %s %s\n", __FILE__, __LINE__, \
        #cond, (cond) ? "OK" : "FAIL"); if (!(cond)) return 1; } while (0)

int main()
{
    /* T1: getTextSize — exact vendor call parameters (fontFace=0,
     * fontScale=0.5, thickness=1), vendor label string shape. */
    int baseLine = -12345;
    const char *label = "16:  87%, [  134,  216,  308,  552], dog";
    cv::Size ts = cv::getTextSize(label, 0, 0.5, 1, &baseLine);
    printf("T1 getTextSize -> %dx%d baseline=%d\n", ts.width, ts.height, baseLine);
    A_CHECK(ts.width > 0 && ts.height > 0 && baseLine >= 0);

    /* T2: putText rendering — normal, zero, negative, near-edge and
     * out-of-range origins; bottomLeftOrigin both values. Equality of the
     * printed pixel sums across plain/shim is the semantic gate. */
    cv::Mat img(576, 768, CV_8UC3, cv::Scalar(32, 32, 32));
    const cv::Point pts[] = { cv::Point(133, 215), cv::Point(0, 0),
                              cv::Point(-40, -10), cv::Point(767, 575),
                              cv::Point(800, 600) };
    for (int i = 0; i < 5; i++) {
        cv::Mat one = img.clone();
        cv::putText(one, label, pts[i], 0, 0.5, cv::Scalar(0, 0, 0), 1, 8, false);
        int nz = 0; uint64_t s = pixel_sum(one, &nz);
        printf("T2 putText pt=(%d,%d) sum=%llu nz=%d\n",
               pts[i].x, pts[i].y, (unsigned long long)s, nz);
        cv::Mat two = img.clone();
        cv::putText(two, "blo", pts[i], 0, 0.5, cv::Scalar(255, 255, 255), 1, 8, true);
        int nz2 = 0; uint64_t s2 = pixel_sum(two, &nz2);
        printf("T2b putText-blo pt=(%d,%d) sum=%llu nz=%d\n",
               pts[i].x, pts[i].y, (unsigned long long)s2, nz2);
    }

    /* T3: resize current-ABI — Size(0,0)+fx/fy must scale (v3 README: the
     * packed zero is legal and must NOT be treated as an old-ABI pointer). */
    cv::Mat src(240, 320, CV_8UC3, cv::Scalar(10, 20, 30));
    cv::Mat dst;
    cv::resize(src, dst, cv::Size(0, 0), 0.5, 0.5, 1);
    printf("T3 resize fx/fy -> %dx%d\n", dst.cols, dst.rows);
    A_CHECK(dst.cols == 160 && dst.rows == 120);

    /* T4: resize current-ABI — explicit Size. */
    cv::Mat dst2;
    cv::resize(src, dst2, cv::Size(64, 48), 0, 0, 1);
    printf("T4 resize Size -> %dx%d\n", dst2.cols, dst2.rows);
    A_CHECK(dst2.cols == 64 && dst2.rows == 48);

    /* T5/T6: rectangle current-ABI — outline and filled (non-NULL Scalar). */
    cv::Mat ra_ = img.clone();
    cv::rectangle(ra_, cv::Rect(134, 216, 174, 337), cv::Scalar(255, 0, 0), 1, 8, 0);
    int nz3 = 0; uint64_t s3 = pixel_sum(ra_, &nz3);
    printf("T5 rect outline sum=%llu nz=%d\n", (unsigned long long)s3, nz3);
    cv::Mat rb = img.clone();
    cv::rectangle(rb, cv::Rect(133, 83, 236, 17), cv::Scalar(255, 255, 255), -1, 8, 0);
    int nz4 = 0; uint64_t s4 = pixel_sum(rb, &nz4);
    printf("T6 rect filled sum=%llu nz=%d\n", (unsigned long long)s4, nz4);

    printf("DONE rc=0\n");
    return 0;
}
