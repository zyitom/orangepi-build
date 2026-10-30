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
        int heap = open(getenv("RGA_HEAP") ? getenv("RGA_HEAP") : "/dev/dma_heap/system", O_RDWR | O_CLOEXEC);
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
 if(getenv("RGA_REIMPORT_AFTER_WRITE") && b.fd>=0){releasebuffer_handle(b.handle);b.handle=importbuffer_fd(b.fd,static_cast<int>(b.length));require(static_cast<int32_t>(b.handle)>0,"reimport after CPU write");}
}
[[maybe_unused]] static int verify_case(const std::string &name,Buffer &b,const std::vector<unsigned char> &ref,int tolerance) {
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
[[maybe_unused]] static void observe_input(Buffer &buffer,const std::vector<unsigned char> &ref,const char *name) {
 if(!getenv("RGA_OBSERVE_INPUT"))return;
 buffer.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);
 bool good=memcmp(buffer.data,ref.data(),ref.size())==0;
 if(!good){FILE *f=fopen(name,"wb");if(f){fwrite(buffer.data,1,ref.size(),f);fclose(f);}}
 buffer.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
 require(good,name);
}

static void dump(const std::string &path,const unsigned char *p,size_t n) {
 std::ofstream f(path,std::ios::binary); require(f.good(),"open dump");f.write(reinterpret_cast<const char*>(p),n);require(f.good(),"write dump");
}
int main(int argc,char **argv) {
 try {
  require(argc==2,"output prefix required");std::string prefix=argv[1];
  require(imconfig(IM_CONFIG_SCHEDULER_CORE,IM_SCHEDULER_RGA3_CORE0)>=0,"select sole core0");
  const int W=128,H=128;
  int failed=0,total=0;
  for(std::string pattern:{"constant","x-ramp","y-ramp","impulse","step","checker","random"}) {
   std::vector<unsigned char> input(W*H*4);unsigned int seed=0x79a31b57;
   for(int y=0;y<H;y++)for(int x=0;x<W;x++) {
    size_t i=(y*W+x)*4;unsigned char q=0;
    if(pattern=="constant")q=113;
    if(pattern=="x-ramp")q=64+x;
    if(pattern=="y-ramp")q=64+y;
    if(pattern=="impulse")q=(x==64&&y==64)?255:0;
    if(pattern=="step")q=(x>=64)?224:32;
    if(pattern=="checker")q=(((x/8)^(y/8))&1)?224:32;
    if(pattern=="random"){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;q=seed&255;}
    input[i]=input[i+1]=input[i+2]=q;input[i+3]=255;
   }
   Buffer srcb;put(srcb,input);auto src=wrapbuffer_handle(srcb.handle,W,H,RK_FORMAT_RGBA_8888);
   dump(prefix+"-"+pattern+"-input.bin",input.data(),input.size());
   for(auto size:{std::make_pair(256,128),std::make_pair(128,256),std::make_pair(256,256),std::make_pair(192,192),std::make_pair(384,384)})for(auto interpolation:{std::make_pair("linear",INTER_LINEAR),std::make_pair("cubic",INTER_CUBIC)}) {
    int w=size.first,h=size.second;std::vector<unsigned char> first;
    for(int repeat=0;repeat<3;repeat++) {
     Buffer dstb;put(dstb,{});auto dst=wrapbuffer_handle(dstb.handle,w,h,RK_FORMAT_RGBA_8888);
     auto before=irq_count();auto status=imresize(src,dst,0,0,interpolation.second,1);auto delta=irq_count()-before;
     dstb.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);std::vector<unsigned char> actual(dstb.data,dstb.data+w*h*4);
     bool guard=true;for(size_t i=actual.size();i<dstb.length;i++)guard &= dstb.data[i]==0xa5;dstb.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
     srcb.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);bool source=memcmp(srcb.data,input.data(),input.size())==0;for(size_t i=input.size();i<srcb.length;i++)source &= srcb.data[i]==0xa5;srcb.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
     bool alpha=true,constant=true;for(size_t i=0;i<actual.size();i+=4){alpha &= actual[i+3]==255;if(pattern=="constant")constant &= actual[i]==113&&actual[i+1]==113&&actual[i+2]==113;}
     if(repeat==0){first=actual;dump(prefix+"-"+pattern+"-"+std::to_string(w)+"x"+std::to_string(h)+"-"+interpolation.first+".bin",actual.data(),actual.size());}
     bool deterministic=first==actual;
     bool ok=status==IM_STATUS_SUCCESS&&delta==1&&guard&&source&&alpha&&constant&&deterministic;
     printf("{\"pattern\":\"%s\",\"width\":%d,\"height\":%d,\"requested_interpolation\":\"%s\",\"repeat\":%d,\"api_status\":%d,\"irq_delta\":%llu,\"guard\":%s,\"source\":%s,\"alpha\":%s,\"constant\":%s,\"deterministic\":%s,\"integrity_result\":\"%s\",\"geometry_qualified\":false}\n",pattern.c_str(),w,h,interpolation.first,repeat,int(status),delta,guard?"true":"false",source?"true":"false",alpha?"true":"false",constant?"true":"false",deterministic?"true":"false",ok?"PASS":"FAIL");fflush(stdout);failed+=!ok;total++;
     if(status!=IM_STATUS_SUCCESS)fprintf(stderr,"imresize: %s\n",imStrError(status));
    }
   }
  }
  printf("BICUBIC_INTEGRITY_TOTAL=%d FAILED=%d GEOMETRY_UNQUALIFIED=1\n",total,failed);return failed?1:0;
 } catch(const std::exception &e){fprintf(stderr,"ERROR: %s\n",e.what());return 2;}
}
