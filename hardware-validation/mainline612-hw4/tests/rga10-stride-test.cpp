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
#include <functional>
#include <poll.h>
#include <algorithm>
#include <cmath>

static void require(bool ok, const char *message) {
    if (!ok) throw std::runtime_error(message);
}
struct Buffer {
    int fd = -1;
    unsigned char *data = nullptr;
    size_t length = 1048576;
    rga_buffer_handle_t handle = 0;
    Buffer(bool virtual_memory = false) {
        if (virtual_memory) {
            data = static_cast<unsigned char *>(mmap(nullptr, length, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0));
            require(data != MAP_FAILED, "map virtual buffer");
            handle = importbuffer_virtualaddr(data, static_cast<int>(length));
            require(static_cast<int32_t>(handle) > 0, "RGA import virtual GUP memory");
            return;
        }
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
        require(static_cast<int32_t>(handle) > 0, "RGA importbuffer_fd");
    }
    void sync(unsigned long flags) {
        if (fd < 0) return;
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
static void put(Buffer &b, const std::vector<unsigned char> &v) {
 b.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE);
 memset(b.data,0xa5,b.length);memcpy(b.data,v.data(),v.size());
 b.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE);
}
static int verify_case(const std::string &name,Buffer &b,const std::vector<unsigned char> &ref,int tolerance) {
 b.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);int worst=0;size_t mismatches=0;bool guard=true;
 for(size_t i=0;i<ref.size();++i){int d=abs(int(b.data[i])-int(ref[i]));worst=std::max(worst,d);mismatches+=d!=0;}
 for(size_t i=ref.size();i<b.length;++i)guard &= b.data[i]==0xa5;
 if(worst>tolerance || !guard) {
  FILE *f=fopen((name+"-actual.bin").c_str(),"wb");if(f){fwrite(b.data,1,ref.size(),f);fclose(f);}
  f=fopen((name+"-reference.bin").c_str(),"wb");if(f){fwrite(ref.data(),1,ref.size(),f);fclose(f);}
 }
 b.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
 printf("\"max_abs_difference\":%d,\"different_bytes\":%zu,\"declared_tolerance\":%d,\"guard_untouched\":%s,",worst,mismatches,tolerance,guard?"true":"false");
 return worst<=tolerance && guard;
}
int main(){try{
 require(imconfig(IM_CONFIG_SCHEDULER_CORE,IM_SCHEDULER_RGA3_CORE0)>=0,"select physical core0");
 int failed=0,jobs=0;const int W=128,H=96,ROW_BYTES=W*10/8;
 for(auto f:{std::make_pair("NV12_10B",RK_FORMAT_YCbCr_420_SP_10B),std::make_pair("NV21_10B",RK_FORMAT_YCrCb_420_SP_10B),std::make_pair("NV16_10B",RK_FORMAT_YCbCr_422_SP_10B),std::make_pair("NV61_10B",RK_FORMAT_YCrCb_422_SP_10B)}){
  bool yuv420=f.second==RK_FORMAT_YCbCr_420_SP_10B||f.second==RK_FORMAT_YCrCb_420_SP_10B;int rows=H+(yuv420?H/2:H);
  for(int is:{192,256})for(int os:{192,256})for(int pat=0;pat<5;pat++){
   Buffer input,output;std::vector<unsigned char> pixels(is*rows,0xa5),ref(os*rows,0xa5),initial(os*rows,0xa5);
   for(int y=0;y<rows;y++)for(int x=0;x<ROW_BYTES;x++)pixels[y*is+x]=ref[y*os+x]=(x*73+y*31+pat*47+(x>>4)*13)&255;
   put(input,pixels);put(output,initial);auto a=wrapbuffer_handle(input.handle,W,H,f.second,is,H);auto b=wrapbuffer_handle(output.handle,W,H,f.second,os,H);
   auto before=irq_count();auto status=imcopy(a,b,1);auto delta=irq_count()-before;
   printf("{\"format\":\"%s\",\"src_byte_stride\":%d,\"dst_byte_stride\":%d,\"active_row_bytes\":%d,\"pattern\":%d,\"status\":%d,\"irq\":%llu,",f.first,is,os,ROW_BYTES,pat,int(status),delta);
   bool good=status==IM_STATUS_SUCCESS && delta==1;
   if(good)good=verify_case(std::string(f.first)+"-stride"+std::to_string(is)+"-"+std::to_string(os)+"-"+std::to_string(pat),output,ref,0);
   printf("\"result\":\"%s\"}\n",good?"PASS":"FAIL");fflush(stdout);jobs++;if(!good)failed++;
  }
 }
 printf("{\"result\":\"%s\",\"jobs\":%d,\"failed\":%d,\"scope\":\"compact four-samples/five-byte10bit; explicit padded byte strides; active samples and untouched padding+tail exact\"}\n",failed?"FAIL":"PASS",jobs,failed);return failed?1:0;
 }catch(const std::exception&e){fprintf(stderr,"FAIL: %s\n",e.what());return 2;}}
