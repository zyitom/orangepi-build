#include "rga-uapi-test.h"
#include <linux/dma-heap.h>
#include <linux/dma-buf.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <fstream>
#include <sstream>

static void check(bool v,const char *m){if(!v)throw std::runtime_error(m);}
static unsigned long long irq(){
 std::ifstream f("/proc/interrupts");std::string line;unsigned long long n=0;
 while(std::getline(f,line))if(line.find("rga3")!=std::string::npos){std::istringstream s(line);std::string label;s>>label;for(int i=0;i<8;i++){unsigned long long x;s>>x;n+=x;}}
 return n;
}
static int import(int rga,unsigned long long memory,int type,size_t size){
 struct rga_external_buffer b{};b.memory=memory;b.type=(enum rga_memory_type)type;b.memory_parm.size=size;
 struct rga_buffer_pool p{};p.buffers_ptr=(uintptr_t)&b;p.size=1;
 int ret=ioctl(rga,RGA_IOC_IMPORT_BUFFER,&p);return ret<0?ret:(int)b.handle;
}
static void release(int rga,int handle){
 struct rga_external_buffer b{};b.handle=handle;struct rga_buffer_pool p{};p.buffers_ptr=(uintptr_t)&b;p.size=1;
 check(ioctl(rga,RGA_IOC_RELEASE_BUFFER,&p)==0,"release raw handle");
}
struct Buf {
 int fd=-1,handle=-1;unsigned char *data=nullptr;size_t size=1048576;int rga;
 Buf(int r,bool do_import):rga(r){
  int heap=open("/dev/dma_heap/system",O_RDWR|O_CLOEXEC);check(heap>=0,"open heap");
  dma_heap_allocation_data a{};a.len=size;a.fd_flags=O_RDWR|O_CLOEXEC;check(ioctl(heap,DMA_HEAP_IOCTL_ALLOC,&a)==0,"allocate heap");close(heap);fd=a.fd;
  data=(unsigned char*)mmap(nullptr,size,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);check(data!=MAP_FAILED,"map heap");
  if(do_import){handle=import(rga,fd,RGA_DMA_BUFFER,size);check(handle>0,"raw import");}
 }
 void sync(unsigned long flags){dma_buf_sync s{flags};check(ioctl(fd,DMA_BUF_IOCTL_SYNC,&s)==0,"sync heap");}
 ~Buf(){if(handle>0)release(rga,handle);if(data&&data!=MAP_FAILED)munmap(data,size);if(fd>=0)close(fd);}
};
static void ratios(int rga){
 int core=getenv("RGA_RAW_CORE")?atoi(getenv("RGA_RAW_CORE")):0;check(core==0||core==1,"physical RGA core");
 Buf src(rga,true),dst(rga,true);src.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE);
 for(size_t i=0;i<src.size;i+=4){src.data[i]=37;src.data[i+1]=113;src.data[i+2]=211;src.data[i+3]=255;}
 src.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE);
 for(int width:{544,545,551,552}){
  dst.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE);memset(dst.data,0xa5,dst.size);dst.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE);
  struct rga_req req{};req.render_mode=BITBLT_MODE;req.src.yrgb_addr=src.handle;req.dst.yrgb_addr=dst.handle;
  req.src.format=req.dst.format=RGA_FORMAT_RGBA_8888;req.src.act_w=width;req.src.act_h=16;req.src.vir_w=(width+3)&~3;req.src.vir_h=16;
  req.dst.act_w=req.dst.vir_w=68;req.dst.act_h=req.dst.vir_h=16;req.src.rd_mode=req.dst.rd_mode=RGA_RASTER_MODE;
  req.cosa=65536;req.in_fence_fd=-1;req.core=1<<core;req.handle_flag=1;req.clip.xmax=67;req.clip.ymax=15;
  auto b=irq();errno=0;int ret=ioctl(rga,RGA_BLIT_SYNC,&req);int err=errno;auto delta=irq()-b;
  dst.sync(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);bool exact=true;
  for(size_t i=0;i<dst.size;i++){unsigned char expected=(width==544 && i<68*16*4)?src.data[i%4]:0xa5;exact&=dst.data[i]==expected;}
  dst.sync(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
  bool ok=exact && (width==544?(ret==0&&delta==1):(ret==-1&&err==EINVAL&&delta==0));
  printf("{\"case\":\"ratio-%d-to68\",\"returncode\":%d,\"errno\":%d,\"irq_delta\":%llu,\"data_or_untouched_exact\":%s,\"result\":\"%s\"}\n",width,ret,err,delta,exact?"true":"false",ok?"PASS":"FAIL");
  check(ok,"exact eight-times boundary regression");
 }
}
static bool exists(const std::string &p){struct stat s;return stat(p.c_str(),&s)==0;}
static void failed_fd_imports(int rga,int count){
 for(int i=0;i<count;i++){
  unsigned long long inode;std::string path;
  {
   Buf b(rga,false);struct stat s;check(fstat(b.fd,&s)==0,"fstat dma-buf");inode=s.st_ino;
   path="/sys/kernel/dmabuf/buffers/"+std::to_string(inode);
   check(exists(path),"live DMA-buf sysfs identity");
   errno=0;int handle=import(rga,b.fd,RGA_DMA_BUFFER,b.size);check(handle==-1&&errno==ENOMEM,"injected ID allocation failure");
  }
  for(int n=0;n<100&&exists(path);n++)usleep(1000);
  check(!exists(path),"failed import kept DMA-buf alive after last owner closed");
 }
 printf("{\"case\":\"failed-fd-import-unwind\",\"count\":%d,\"all_exporter_objects_destroyed_while_rga_fd_open\":true,\"result\":\"PASS\"}\n",count);
}
static void failed_gup_imports(int rga,int count){
 for(int i=0;i<count;i++){
  size_t size=65536;void *p=mmap(nullptr,size,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);check(p!=MAP_FAILED,"map GUP memory");memset(p,0x5a,size);
  errno=0;int handle=import(rga,(uintptr_t)p,RGA_VIRTUAL_ADDRESS,size);check(handle==-1&&errno==ENOMEM,"injected GUP ID allocation failure");check(munmap(p,size)==0,"unmap GUP memory");
 }
 printf("{\"case\":\"failed-gup-import-unwind\",\"count\":%d,\"expected_errno\":%d,\"result\":\"PASS\",\"scope\":\"Expected failure and reuse; memory trend is supplementary, no kmemleak claim\"}\n",count,ENOMEM);
}
int main(int argc,char **argv){try{
 check(argc>=2,"mode");int rga=open("/dev/rga",O_RDWR|O_CLOEXEC);check(rga>=0,"open RGA");
 std::string mode=argv[1];int n=argc>2?atoi(argv[2]):128;auto before=irq();
 if(mode=="ratio")ratios(rga);else if(mode=="fault-fd")failed_fd_imports(rga,n);else if(mode=="fault-gup")failed_gup_imports(rga,n);else check(false,"unknown mode");
 if(mode!="ratio")check(irq()==before,"import failure must not submit hardware");close(rga);return 0;
}catch(const std::exception &e){fprintf(stderr,"FAIL: %s (errno=%d %s)\n",e.what(),errno,strerror(errno));return 1;}}
