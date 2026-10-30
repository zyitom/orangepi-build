#include <cstddef>
#include <rga/im2d.h>
#include <linux/dma-heap.h>
#include <linux/dma-buf.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <unistd.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include <fstream>
#include <sstream>
#include <string>
#include <stdexcept>

static void require(bool ok, const char *message) {
    if (!ok) throw std::runtime_error(message);
}
struct Buffer {
    int fd = -1;
    unsigned char *data = nullptr;
    size_t length = 65536;
    rga_buffer_handle_t handle = 0;
    Buffer() {
        int heap = open("/dev/dma_heap/system", O_RDWR | O_CLOEXEC);
        require(heap >= 0, "open DMA heap");
        dma_heap_allocation_data request{};
        request.len = length;
        request.fd_flags = O_RDWR | O_CLOEXEC;
        int ret = ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &request);
        close(heap);
        require(ret == 0, "allocate DMA buffer");
        fd = request.fd;
        data = static_cast<unsigned char *>(mmap(nullptr, length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0));
        require(data != MAP_FAILED, "map DMA buffer");
        handle = importbuffer_fd(fd, static_cast<int>(length));
        require(handle != 0, "RGA importbuffer_fd");
    }
    void sync(unsigned long flags) {
        dma_buf_sync request{flags};
        require(ioctl(fd, DMA_BUF_IOCTL_SYNC, &request) == 0, "DMA buffer CPU sync");
    }
    ~Buffer() {
        if (handle) releasebuffer_handle(handle);
        if (data && data != MAP_FAILED) munmap(data, length);
        if (fd >= 0) close(fd);
    }
};
static unsigned long long irq_count() {
    std::ifstream file("/proc/interrupts");
    require(file.good(), "read IRQ counters");
    std::string line;
    unsigned long long result = 0;
    int found = 0;
    while (std::getline(file, line)) {
        if (line.find("rga3") == std::string::npos) continue;
        std::istringstream input(line);
        std::string number;
        input >> number;
        for (int i = 0; i < 8; ++i) {
            unsigned long long count;
            require(static_cast<bool>(input >> count), "parse eight CPU IRQ counters");
            result += count;
        }
        ++found;
    }
    require(found == 1, "exactly one RGA3 IRQ line required");
    return result;
}
static void verify(Buffer &buffer, const std::vector<unsigned char> &reference) {
    buffer.sync(DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ);
    bool exact = memcmp(buffer.data, reference.data(), reference.size()) == 0;
    bool guard = true;
    for (size_t i = reference.size(); i < buffer.length; ++i)
        guard = guard && buffer.data[i] == 0xa5;
    buffer.sync(DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ);
    require(exact, "hardware output differs from CPU reference");
    require(guard, "write outside declared image region");
}
int main(int argc, char **argv) {
    try {
        require(argc == 2, "physical core0 or1 argument required");
        int core = atoi(argv[1]);
        require(core == 0 || core == 1, "invalid physical core");
        auto config = imconfig(IM_CONFIG_SCHEDULER_CORE,
                               core ? IM_SCHEDULER_RGA3_CORE1 : IM_SCHEDULER_RGA3_CORE0);
        require(config >= 0, "configure physical RGA3 scheduler");
        const int width = 128, height = 96;
        std::vector<unsigned char> source(width * height * 4), rotated(source.size());
        for (int y = 0; y < height; ++y)
            for (int x = 0; x < width; ++x) {
                unsigned char pixel[4] = {static_cast<unsigned char>(x * 3 + y),
                    static_cast<unsigned char>(y * 5 + x),
                    static_cast<unsigned char>((x ^ y) * 3), 255};
                memcpy(&source[(y * width + x) * 4], pixel, 4);
                // Android/RGA rotation flag90: clockwise, destination96x128.
                memcpy(&rotated[(x * height + height - 1 - y) * 4], pixel, 4);
            }
        Buffer input, copy, rotation;
        input.sync(DMA_BUF_SYNC_START | DMA_BUF_SYNC_WRITE);
        memcpy(input.data, source.data(), source.size());
        input.sync(DMA_BUF_SYNC_END | DMA_BUF_SYNC_WRITE);
        for (auto buffer : {&copy, &rotation}) {
            buffer->sync(DMA_BUF_SYNC_START | DMA_BUF_SYNC_WRITE);
            memset(buffer->data, 0xa5, buffer->length);
            buffer->sync(DMA_BUF_SYNC_END | DMA_BUF_SYNC_WRITE);
        }
        auto src = wrapbuffer_handle(input.handle, width, height, RK_FORMAT_RGBA_8888);
        auto dst = wrapbuffer_handle(copy.handle, width, height, RK_FORMAT_RGBA_8888);
        auto rot = wrapbuffer_handle(rotation.handle, height, width, RK_FORMAT_RGBA_8888);
        auto before = irq_count();
        auto status = imcopy(src, dst, 1);
        if (status != IM_STATUS_SUCCESS) fprintf(stderr, "imcopy: %s\n", imStrError(status));
        require(status == IM_STATUS_SUCCESS, "hardware imcopy failed");
        auto after_copy = irq_count();
        require(after_copy > before, "no real IRQ for hardware copy");
        verify(copy, source);
        status = imrotate(src, rot, IM_HAL_TRANSFORM_ROT_90, 1);
        if (status != IM_STATUS_SUCCESS) fprintf(stderr, "imrotate: %s\n", imStrError(status));
        require(status == IM_STATUS_SUCCESS, "hardware imrotate failed");
        auto after_rotate = irq_count();
        require(after_rotate > after_copy, "no real IRQ for hardware rotate");
        verify(rotation, rotated);
        printf("{\"result\":\"PASS\",\"physical_core\":%d,\"format\":\"RGBA8888\",\"copy_bytes\":%zu,\"rotate90_bytes\":%zu,\"comparison\":\"byte-exact CPU references; padding untouched\",\"copy_irq_delta\":%llu,\"rotate_irq_delta\":%llu,\"memory\":\"DMA_HEAP file descriptors, explicit CPU cache sync\"}\n",
               core, source.size(), rotated.size(), after_copy-before, after_rotate-after_copy);
    } catch (const std::exception &error) {
        fprintf(stderr, "FAIL: %s\n", error.what());
        return 1;
    }
    return 0;
}
