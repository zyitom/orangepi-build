#define _GNU_SOURCE
#include <linux/videodev2.h>
#include <dlfcn.h>
#include <sys/ioctl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <stdlib.h>

/* Only used with the fixed diagnostic/accepted decoder. The old driver
 * changes its active DMA offset on TRY_FMT: do not preload on old modules.
 */
typedef int (*ioctl_fn)(int,unsigned long,...);
static int same(const struct v4l2_format *a,const struct v4l2_format *b){
 return a->fmt.pix_mp.width==b->fmt.pix_mp.width&&a->fmt.pix_mp.height==b->fmt.pix_mp.height&&a->fmt.pix_mp.pixelformat==b->fmt.pix_mp.pixelformat&&a->fmt.pix_mp.plane_fmt[0].sizeimage==b->fmt.pix_mp.plane_fmt[0].sizeimage&&a->fmt.pix_mp.plane_fmt[0].bytesperline==b->fmt.pix_mp.plane_fmt[0].bytesperline;
}
int ioctl(int fd,unsigned long request,...){
 va_list ap;va_start(ap,request);void *arg=va_arg(ap,void*);va_end(ap);
 ioctl_fn real=(ioctl_fn)dlsym(RTLD_NEXT,"ioctl");if(!real)_exit(91);
 int ret=real(fd,request,arg);
 if(ret==0&&request==VIDIOC_STREAMON&&arg&&*(enum v4l2_buf_type*)arg==V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE){
  struct v4l2_capability cap={0};
  if(real(fd,VIDIOC_QUERYCAP,&cap)==0&&strstr((char*)cap.driver,"vdec")){
   struct v4l2_format before={.type=V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE},after,candidate;
   if(real(fd,VIDIOC_G_FMT,&before))_exit(92);
   candidate=before;candidate.fmt.pix_mp.width+=64;candidate.fmt.pix_mp.height+=64;
   if(real(fd,VIDIOC_TRY_FMT,&candidate))_exit(93);
   memset(&after,0,sizeof(after));after.type=V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
   if(real(fd,VIDIOC_G_FMT,&after)||!same(&before,&after))_exit(94);
   fprintf(stderr,"TRYCAP_PURE_DURING_STREAM fd=%d active=%ux%u candidate=%ux%u size=%u\n",fd,before.fmt.pix_mp.width,before.fmt.pix_mp.height,candidate.fmt.pix_mp.width,candidate.fmt.pix_mp.height,before.fmt.pix_mp.plane_fmt[0].sizeimage);
  }
 }
 return ret;
}
