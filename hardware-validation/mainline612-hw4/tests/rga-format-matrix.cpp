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
int main(){
 try {
  require(imconfig(IM_CONFIG_SCHEDULER_CORE,IM_SCHEDULER_RGA3_CORE0)>=0,"core0 select");
  struct F {const char* name;int format;int mul;int div;int xbyte;};
  std::vector<F> formats={
   {"RGBA8888",RK_FORMAT_RGBA_8888,4,1,-1},{"BGRA8888",RK_FORMAT_BGRA_8888,4,1,-1},
   {"ARGB8888",RK_FORMAT_ARGB_8888,4,1,-1},{"ABGR8888",RK_FORMAT_ABGR_8888,4,1,-1},
   {"RGBX8888",RK_FORMAT_RGBX_8888,4,1,3},{"BGRX8888",RK_FORMAT_BGRX_8888,4,1,3},
   {"XRGB8888",RK_FORMAT_XRGB_8888,4,1,0},{"XBGR8888",RK_FORMAT_XBGR_8888,4,1,0},
   {"RGB888",RK_FORMAT_RGB_888,3,1,-1},{"BGR888",RK_FORMAT_BGR_888,3,1,-1},
   {"RGB565",RK_FORMAT_RGB_565,2,1,-1},{"BGR565",RK_FORMAT_BGR_565,2,1,-1},
   {"NV12",RK_FORMAT_YCbCr_420_SP,3,2,-1},{"NV21",RK_FORMAT_YCrCb_420_SP,3,2,-1},
   {"NV16",RK_FORMAT_YCbCr_422_SP,2,1,-1},{"NV61",RK_FORMAT_YCrCb_422_SP,2,1,-1},
   {"YUYV422",RK_FORMAT_YUYV_422,2,1,-1},{"YVYU422",RK_FORMAT_YVYU_422,2,1,-1},
   {"UYVY422",RK_FORMAT_UYVY_422,2,1,-1},{"VYUY422",RK_FORMAT_VYUY_422,2,1,-1},
   {"NV12_10B",RK_FORMAT_YCbCr_420_SP_10B,15,8,-1},{"NV21_10B",RK_FORMAT_YCrCb_420_SP_10B,15,8,-1},
   {"NV16_10B",RK_FORMAT_YCbCr_422_SP_10B,5,2,-1},{"NV61_10B",RK_FORMAT_YCrCb_422_SP_10B,5,2,-1}
  };
  int failed=0,rejected=0,jobs=0;
  for(auto f:formats){
   const char *filter=getenv("RGA_FORMAT_FILTER");if(filter && strcmp(filter,f.name))continue;
   const int W=128,H=96;size_t bytes=W*H*f.mul/f.div;
   Buffer input,output;auto src=wrapbuffer_handle(input.handle,W,H,f.format);auto dst=wrapbuffer_handle(output.handle,W,H,f.format);
   im_rect r{};auto before=irq_count();auto check=imcheck(src,dst,r,r);auto delta=irq_count()-before;
   if(check!=IM_STATUS_NOERROR && check!=IM_STATUS_SUCCESS){
    require(delta==0,"rejected check IRQ");printf("{\"format\":\"%s\",\"result\":\"REJECTED\",\"stage\":\"imcheck\",\"status\":%d,\"irq\":%llu}\n",f.name,int(check),delta);rejected++;continue;
   }
   for(int pattern=0;pattern<5;pattern++){
    std::vector<unsigned char> pixels(bytes),initial(bytes,0xa5);
    for(size_t i=0;i<bytes;i++)pixels[i]=(i*73+(i/128)*31+pattern*47+(i>>8)*13)&255;
    if(f.xbyte>=0)for(size_t i=f.xbyte;i<bytes;i+=4)pixels[i]=255;
    put(input,pixels);put(output,initial);before=irq_count();auto status=imcopy(src,dst,1);delta=irq_count()-before;
    printf("{\"format\":\"%s\",\"pattern\":%d,\"status\":%d,\"bytes\":%zu,\"irq\":%llu,",f.name,pattern,int(status),bytes,delta);
    bool bad_output=f.format==RK_FORMAT_ARGB_8888||f.format==RK_FORMAT_ABGR_8888||f.format==RK_FORMAT_XRGB_8888||f.format==RK_FORMAT_XBGR_8888;
    bool bad_stride=f.mul==15||f.mul==5;
    if(bad_output||bad_stride){std::vector<unsigned char> untouched(bytes,0xa5);bool rejected_ok=status!=IM_STATUS_SUCCESS&&delta==0&&verify_case(std::string(f.name)+"-rejection",output,untouched,0);printf("\"result\":\"%s\"}\n",rejected_ok?(bad_output?"UNSUPPORTED_OUTPUT_REJECTED":"INVALID_BYTE_STRIDE_REJECTED"):"FAIL");fflush(stdout);if(!rejected_ok)failed++;else rejected++;break;}
    bool pass=status==IM_STATUS_SUCCESS && delta==1;
    if(pass)pass=verify_case(std::string(f.name)+"-"+std::to_string(pattern),output,pixels,0);
    printf("\"result\":\"%s\"}\n",pass?"PASS":"FAIL");fflush(stdout);jobs++;if(!pass){failed++;break;}
   }
  }
  printf("{\"result\":\"%s\",\"jobs\":%d,\"failed_formats\":%d,\"rejected_formats\":%d,\"scope\":\"same-format copy only, five byte patterns; no CSC or enlargement; guards checked\"}\n",failed?"FAIL":rejected?"PASS_WITH_REJECTIONS":"PASS",jobs,failed,rejected);
  return failed?1:0;
 }catch(const std::exception&e){fprintf(stderr,"FAIL: %s\n",e.what());return 2;}
}
