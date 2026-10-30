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
static void observe_input(Buffer &buffer,const std::vector<unsigned char> &ref,const char *name) {
 if(!getenv("RGA_OBSERVE_INPUT"))return;
 buffer.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);
 bool good=memcmp(buffer.data,ref.data(),ref.size())==0;
 if(!good){FILE *f=fopen(name,"wb");if(f){fwrite(buffer.data,1,ref.size(),f);fclose(f);}}
 buffer.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
 require(good,name);
}
int main(int argc,char **argv) {
 try {
  require(argc==2||argc==3,"physical core argument");bool concurrent=argc==3 && std::string(argv[2])=="concurrent";bool positive=argc==3 && std::string(argv[2])=="positive";int core=atoi(argv[1]);require(core==0||core==1,"core must be0/1");
  require(imconfig(IM_CONFIG_SCHEDULER_CORE,core?IM_SCHEDULER_RGA3_CORE1:IM_SCHEDULER_RGA3_CORE0)>=0,"select physical core");
  const int W=128,H=96;std::vector<unsigned char> pixels(W*H*4);
  for(int y=0;y<H;++y)for(int x=0;x<W;++x){auto i=(y*W+x)*4;pixels[i]=(x*3+y)&255;pixels[i+1]=(x+y*5)&255;pixels[i+2]=((x^y)*3)&255;pixels[i+3]=255;}
  Buffer input;put(input,pixels);auto src=wrapbuffer_handle(input.handle,W,H,RK_FORMAT_RGBA_8888);
  int failed=0,total=0;
  auto run=[&](const std::string &name,int w,int h,int format,const std::vector<unsigned char> &ref,const std::function<IM_STATUS(rga_buffer_t)> &fn,int tolerance=0,bool virt=false,const std::vector<unsigned char> &initial=std::vector<unsigned char>()) {
   if(getenv("RGA_CASE") && name!=getenv("RGA_CASE"))return;
   if(positive && (name=="partial-fill" || name=="linear-scale-256x192" || name=="gradient-linear-scale-256x192" || name=="unpadded-process-upscale" || name=="padded-roi-upscale" || name=="padded-nv12-roi-upscale"))return;
   Buffer output(virt);put(output,getenv("RGA_PREFILL_REFERENCE") ? ref : initial);auto dst=wrapbuffer_handle(output.handle,w,h,format);auto before=irq_count();auto status=fn(dst);auto delta=irq_count()-before;if(getenv("RGA_DELAY_US"))usleep(atoi(getenv("RGA_DELAY_US")));
   printf("{\"case\":\"%s\",\"physical_core\":%d,\"irq_delta\":%llu,\"api_status\":%d,",name.c_str(),core,delta,int(status));
   bool unsupported=name=="partial-fill" && status==IM_STATUS_NOT_SUPPORTED && (concurrent || delta==0);
   bool border_rejected=(name=="linear-scale-256x192"||name=="gradient-linear-scale-256x192"||name=="unpadded-process-upscale"||name=="padded-roi-upscale"||name=="padded-nv12-roi-upscale") && status!=IM_STATUS_SUCCESS && (concurrent||delta==0);
   bool ok;
   if(unsupported||border_rejected){std::vector<unsigned char> untouched(ref.size(),0xa5);ok=verify_case(name,output,untouched,0);}
   else ok=verify_case(name,output,ref,tolerance)&&status==IM_STATUS_SUCCESS&&(concurrent?delta>=1:delta==1);
   printf("\"result\":\"%s\"}\n",ok?(border_rejected?"REJECTED_UNQUALIFIED_UPSCALE":unsupported?"UNSUPPORTED_CONFIRMED":"PASS"):"FAIL");fflush(stdout);
   if(status!=IM_STATUS_SUCCESS)fprintf(stderr,"%s: %s\n",name.c_str(),imStrError(status));
   failed+=!ok;++total;
  };
  for(auto pair: {std::make_pair("flip-h",IM_HAL_TRANSFORM_FLIP_H),std::make_pair("flip-v",IM_HAL_TRANSFORM_FLIP_V),std::make_pair("rotate180",IM_HAL_TRANSFORM_ROT_180),std::make_pair("rotate270",IM_HAL_TRANSFORM_ROT_270)}) {
   bool turn=pair.second==IM_HAL_TRANSFORM_ROT_270;int dw=turn?H:W,dh=turn?W:H;std::vector<unsigned char> ref(pixels.size());
   for(int y=0;y<H;++y)for(int x=0;x<W;++x){int xx=x,yy=y;
    if(pair.second==IM_HAL_TRANSFORM_FLIP_H)xx=W-1-x;
    if(pair.second==IM_HAL_TRANSFORM_FLIP_V)yy=H-1-y;
    if(pair.second==IM_HAL_TRANSFORM_ROT_180){xx=W-1-x;yy=H-1-y;}
    if(turn){xx=y;yy=W-1-x;}
    memcpy(&ref[(yy*dw+xx)*4],&pixels[(y*W+x)*4],4);
   }
   run(pair.first,dw,dh,RK_FORMAT_RGBA_8888,ref,[&](rga_buffer_t dst){return pair.second==IM_HAL_TRANSFORM_FLIP_H||pair.second==IM_HAL_TRANSFORM_FLIP_V?imflip(src,dst,pair.second,1):imrotate(src,dst,pair.second,1);});
  }
  auto bgra=pixels;for(size_t i=0;i<bgra.size();i+=4)std::swap(bgra[i],bgra[i+2]);
  run("rgba-to-bgra",W,H,RK_FORMAT_BGRA_8888,bgra,[&](rga_buffer_t d){return imcvtcolor(src,d,RK_FORMAT_RGBA_8888,RK_FORMAT_BGRA_8888);});
  run("virtual-gup-output",W,H,RK_FORMAT_RGBA_8888,pixels,[&](rga_buffer_t d){return imcopy(src,d,1);},0,true);
  Buffer virtual_input(true);put(virtual_input,pixels);auto vs=wrapbuffer_handle(virtual_input.handle,W,H,RK_FORMAT_RGBA_8888);
  run("virtual-gup-input",W,H,RK_FORMAT_RGBA_8888,pixels,[&](rga_buffer_t d){return imcopy(vs,d,1);});
  run("async-fence",W,H,RK_FORMAT_RGBA_8888,pixels,[&](rga_buffer_t d){int fd=-1;auto s=imcopy(src,d,0,&fd);if(s!=IM_STATUS_SUCCESS)return s;require(fd>=0,"async release fence");pollfd f{fd,POLLIN,0};int r=poll(&f,1,5000);close(fd);require(r==1&&(f.revents&POLLIN),"release fence signaled");return s;});
  // INTER_LINEAR is the legacy API request; RGA3 hardware uses bicubic
  // enlargement and average reduction (Rockchip RGA guide Design Index).
  // A constant input has an exact analytical
  // reference for both enlargement and reduction, independent of phase.
  std::vector<unsigned char> constant(W*H*4);for(size_t i=0;i<constant.size();i+=4){constant[i]=37;constant[i+1]=113;constant[i+2]=211;constant[i+3]=255;}
  Buffer ci;put(ci,constant);auto cs=wrapbuffer_handle(ci.handle,W,H,RK_FORMAT_RGBA_8888);
  for(auto wh:{std::make_pair(256,192),std::make_pair(96,80)}){
   std::vector<unsigned char> ref(wh.first*wh.second*4);for(size_t i=0;i<ref.size();i+=4)memcpy(&ref[i],constant.data(),4);
   run("linear-scale-"+std::to_string(wh.first)+"x"+std::to_string(wh.second),wh.first,wh.second,RK_FORMAT_RGBA_8888,ref,[&](rga_buffer_t d){
    ci.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);bool before=memcmp(ci.data,constant.data(),constant.size())==0;ci.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);require(before,"constant input was changed before scaling");
    auto status=imresize(cs,d,0,0,INTER_LINEAR,1);
    ci.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);bool after=memcmp(ci.data,constant.data(),constant.size())==0;
    if(!after){FILE *f=fopen("constant-input-changed.bin","wb");if(f){fwrite(ci.data,1,constant.size(),f);fclose(f);}}
    ci.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);require(after,"constant input was changed by scaling");return status;
   });
  }

  // Legacy half-pixel bilinear comparison below is observational for upscale,
  // not an oracle for RGA3 bicubic. Production rejects all upscale here;
  // use rga-bicubic-characterize.cpp for filter/coordinate research.
  std::vector<unsigned char> gradient(W*H*4);
  for(int y=0;y<H;++y)for(int x=0;x<W;++x){auto i=(y*W+x)*4;gradient[i]=std::min(254,x*2+2);gradient[i+1]=y*2+20;gradient[i+2]=x+y+8;gradient[i+3]=255;}
  Buffer gi;put(gi,gradient);auto gs=wrapbuffer_handle(gi.handle,W,H,RK_FORMAT_RGBA_8888);
  for(auto wh:{std::make_pair(256,192),std::make_pair(96,80)}){
   std::vector<unsigned char> ref(wh.first*wh.second*4);
   for(int y=0;y<wh.second;y++)for(int x=0;x<wh.first;x++){
    double sx=std::max(0.0,std::min(double(W-1),(x+.5)*W/wh.first-.5));
    double sy=std::max(0.0,std::min(double(H-1),(y+.5)*H/wh.second-.5));
    int x0=int(sx),x1=std::min(W-1,x0+1),y0=int(sy),y1=std::min(H-1,y0+1);double fx=sx-x0,fy=sy-y0;
    for(int c=0;c<4;c++)ref[(y*wh.first+x)*4+c]=std::lround((1-fy)*((1-fx)*gradient[(y0*W+x0)*4+c]+fx*gradient[(y0*W+x1)*4+c])+fy*((1-fx)*gradient[(y1*W+x0)*4+c]+fx*gradient[(y1*W+x1)*4+c]));
   }
   run("gradient-linear-scale-"+std::to_string(wh.first)+"x"+std::to_string(wh.second),wh.first,wh.second,RK_FORMAT_RGBA_8888,ref,[&](rga_buffer_t d){return imresize(gs,d,0,0,INTER_LINEAR,1);},1);
  }

  // Isolate border-prefetch behavior without bypassing DMA/IOMMU checks:
  // 16 replicated pixels/rows surround the active source ROI.
  std::vector<unsigned char> padded(160*128*4);for(size_t i=0;i<padded.size();i+=4)memcpy(&padded[i],constant.data(),4);
  Buffer pi;put(pi,padded);auto ps=wrapbuffer_handle(pi.handle,160,128,RK_FORMAT_RGBA_8888);
  const int DDW=getenv("RGA_Y_ONLY")?128:256,DDH=getenv("RGA_X_ONLY")?96:192;
  std::vector<unsigned char> padded_ref(DDW*DDH*4);for(size_t i=0;i<padded_ref.size();i+=4)memcpy(&padded_ref[i],constant.data(),4);
  run("unpadded-process-upscale",256,192,RK_FORMAT_RGBA_8888,padded_ref,[&](rga_buffer_t d){rga_buffer_t empty{};im_rect sr{0,0,128,96},dr{0,0,256,192},er{};return improcess(cs,d,empty,sr,dr,er,-1,nullptr,nullptr,IM_SYNC);});
  run("padded-roi-upscale",DDW,DDH,RK_FORMAT_RGBA_8888,padded_ref,[&](rga_buffer_t d){rga_buffer_t empty{};im_rect sr{16,16,128,96},dr{0,0,DDW,DDH},er{};observe_input(pi,padded,"padded-input-before.bin");auto status=improcess(ps,d,empty,sr,dr,er,-1,nullptr,nullptr,IM_SYNC);observe_input(pi,padded,"padded-input-after.bin");return status;});

  std::vector<unsigned char> padded_nv(160*128*3/2,0),scaled_nv(DDW*DDH*3/2,0);
  std::fill(padded_nv.begin(),padded_nv.begin()+160*128,37);for(size_t i=160*128;i<padded_nv.size();i+=2){padded_nv[i]=91;padded_nv[i+1]=183;}
  std::fill(scaled_nv.begin(),scaled_nv.begin()+DDW*DDH,37);for(size_t i=DDW*DDH;i<scaled_nv.size();i+=2){scaled_nv[i]=91;scaled_nv[i+1]=183;}
  Buffer pn;put(pn,padded_nv);auto pns=wrapbuffer_handle(pn.handle,160,128,RK_FORMAT_YCbCr_420_SP);
  run("padded-nv12-roi-upscale",DDW,DDH,RK_FORMAT_YCbCr_420_SP,scaled_nv,[&](rga_buffer_t d){rga_buffer_t empty{};im_rect sr{16,16,128,96},dr{0,0,DDW,DDH},er{};observe_input(pn,padded_nv,"nv12-input-before.bin");auto status=improcess(pns,d,empty,sr,dr,er,-1,nullptr,nullptr,IM_SYNC);observe_input(pn,padded_nv,"nv12-input-after.bin");return status;});
  auto filled=std::vector<unsigned char>(pixels.size(),0xa5);for(int y=8;y<88;++y)for(int x=16;x<112;++x)for(int c=0;c<4;++c)filled[(y*W+x)*4+c]=255;
  run("partial-fill",W,H,RK_FORMAT_RGBA_8888,filled,[&](rga_buffer_t d){return imfill(d,im_rect{16,8,96,80},-1,1);});
  std::vector<unsigned char> nv(W*H*3/2);for(int y=0;y<H;++y)for(int x=0;x<W;++x)nv[y*W+x]=16+(x*3+y*5)%220;
  for(int y=0;y<H/2;++y)for(int x=0;x<W;x+=2){nv[W*H+y*W+x]=32+(x+y)%190;nv[W*H+y*W+x+1]=224-(x+y)%190;}
  Buffer ni;put(ni,nv);auto ns=wrapbuffer_handle(ni.handle,W,H,RK_FORMAT_YCbCr_420_SP);
  run("nv12-copy",W,H,RK_FORMAT_YCbCr_420_SP,nv,[&](rga_buffer_t d){return imcopy(ns,d,1);});
  // Premultiplied SRC_OVER: Csrc + Cdst*(1-Asrc). The declared one-unit
  // tolerance accounts for 8-bit blend rounding, not geometric errors.
  std::vector<unsigned char> fg(W*H*4),bg(fg.size()),blend(fg.size());
  for(size_t i=0;i<fg.size();i+=4){unsigned char a[4]={10,20,30,128},b[4]={100,80,60,255},r[4]={60,60,60,255};memcpy(&fg[i],a,4);memcpy(&bg[i],b,4);memcpy(&blend[i],r,4);}
  Buffer fi;put(fi,fg);auto fs=wrapbuffer_handle(fi.handle,W,H,RK_FORMAT_RGBA_8888);
  run("premultiplied-src-over",W,H,RK_FORMAT_RGBA_8888,blend,[&](rga_buffer_t d){return imblend(fs,d,IM_ALPHA_BLEND_SRC_OVER,1);},1,false,bg);
  printf("RGA3_EXTENDED_TOTAL=%d FAILED=%d\n",total,failed);return failed?1:0;
 }catch(const std::exception &e){fprintf(stderr,"FAIL: %s\n",e.what());return 2;}
}
