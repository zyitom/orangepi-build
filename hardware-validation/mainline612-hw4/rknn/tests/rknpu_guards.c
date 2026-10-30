#include <sys/ioctl.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdio.h>
#include <stdint.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include "rknpu_ioctl.h"
static int count;
static void require(int ok,const char *name){if(!ok){fprintf(stderr,"FAIL %s errno=%d\n",name,errno);exit(1);}}
static void reject(int fd,unsigned long cmd,void *p,const char *name){errno=0;int r=ioctl(fd,cmd,p);require(r<0,name);count++;}
int main(int argc,char **argv){
 require(argc==2,"render node argument");
 int a=open(argv[1],O_RDWR|O_CLOEXEC),b=open(argv[1],O_RDWR|O_CLOEXEC);require(a>=0&&b>=0,"open twice");
 struct rknpu_mem_create c={.flags=RKNPU_MEM_NON_CONTIGUOUS|RKNPU_MEM_CACHEABLE|RKNPU_MEM_KERNEL_MAPPING|RKNPU_MEM_ZEROING,.size=4096,.core_mask=1};
 require(ioctl(a,DRM_IOCTL_RKNPU_MEM_CREATE,&c)==0,"create cacheable mapped task object");
 struct rknpu_mem_sync sync={.flags=RKNPU_MEM_SYNC_TO_DEVICE|RKNPU_MEM_SYNC_FROM_DEVICE,.obj_addr=c.obj_addr,.size=4096};
 require(ioctl(a,DRM_IOCTL_RKNPU_MEM_SYNC,&sync)==0,"valid cache sync");
 reject(b,DRM_IOCTL_RKNPU_MEM_SYNC,&sync,"cross-file cookie rejected");
 sync.obj_addr=1;reject(a,DRM_IOCTL_RKNPU_MEM_SYNC,&sync,"invalid sync cookie rejected");
 sync.obj_addr=c.obj_addr;sync.offset=4090;sync.size=16;reject(a,DRM_IOCTL_RKNPU_MEM_SYNC,&sync,"sync exceeds object rejected");
 sync.offset=UINT64_MAX;sync.size=8;reject(a,DRM_IOCTL_RKNPU_MEM_SYNC,&sync,"overflow sync rejected");
 sync.offset=0;sync.size=4096;sync.flags=0x80000000;reject(a,DRM_IOCTL_RKNPU_MEM_SYNC,&sync,"invalid flags rejected");
 struct rknpu_action action={.flags=RKNPU_SET_IOMMU_DOMAIN_ID,.value=1};
 reject(a,DRM_IOCTL_RKNPU_ACTION,&action,"extra domain rejected");
 struct rknpu_submit submit={.flags=RKNPU_JOB_PC,.timeout=50,.task_number=1,.task_obj_addr=1,.core_mask=1,.fence_fd=-1};
 submit.subcore_task[0].task_number=1;
 reject(a,DRM_IOCTL_RKNPU_SUBMIT,&submit,"invalid task cookie rejected");
 submit.task_obj_addr=c.obj_addr;submit.task_start=4096;reject(a,DRM_IOCTL_RKNPU_SUBMIT,&submit,"task bounds rejected");
 submit.task_start=0;submit.flags|=RKNPU_JOB_FENCE_IN;
 for(int i=0;i<16;i++)reject(a,DRM_IOCTL_RKNPU_SUBMIT,&submit,"invalid incoming fence rejected");
 struct rknpu_mem_destroy destroy={.handle=c.handle,.obj_addr=c.obj_addr};require(ioctl(a,DRM_IOCTL_RKNPU_MEM_DESTROY,&destroy)==0,"destroy after negative paths");
 close(a);close(b);printf("{\"result\":\"PASS\",\"negative_cases\":%d,\"positive_cache_sync\":true,\"destroy_after_errors\":true}\n",count);return 0;
}
