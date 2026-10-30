#include <linux/videodev2.h>
#include <sys/ioctl.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#ifndef V4L2_PIX_FMT_NV15
#define V4L2_PIX_FMT_NV15 v4l2_fourcc('N','V','1','5')
#endif
#ifndef V4L2_PIX_FMT_HEVC_SLICE
#define V4L2_PIX_FMT_HEVC_SLICE v4l2_fourcc('S','2','6','5')
#endif
static void need(int v,const char *s){if(!v){perror(s);exit(1);}}
static struct v4l2_format get(int fd,enum v4l2_buf_type type){struct v4l2_format f={.type=type};need(ioctl(fd,VIDIOC_G_FMT,&f)==0,"G_FMT");return f;}
static int same(const struct v4l2_format *a,const struct v4l2_format *b){
 return a->fmt.pix_mp.width==b->fmt.pix_mp.width&&a->fmt.pix_mp.height==b->fmt.pix_mp.height&&a->fmt.pix_mp.pixelformat==b->fmt.pix_mp.pixelformat&&a->fmt.pix_mp.plane_fmt[0].sizeimage==b->fmt.pix_mp.plane_fmt[0].sizeimage&&a->fmt.pix_mp.plane_fmt[0].bytesperline==b->fmt.pix_mp.plane_fmt[0].bytesperline;
}
int main(int argc,char **argv){
 need(argc==2,"video device argument");int fd=open(argv[1],O_RDWR|O_CLOEXEC);need(fd>=0,"open decoder");
 struct v4l2_format out={.type=V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE};out.fmt.pix_mp.pixelformat=V4L2_PIX_FMT_HEVC_SLICE;out.fmt.pix_mp.width=640;out.fmt.pix_mp.height=360;out.fmt.pix_mp.plane_fmt[0].sizeimage=1048576;need(ioctl(fd,VIDIOC_S_FMT,&out)==0,"set HEVC");
 struct v4l2_format before=get(fd,V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE),candidate=before;
 candidate.fmt.pix_mp.width=1280;candidate.fmt.pix_mp.height=720;candidate.fmt.pix_mp.pixelformat=V4L2_PIX_FMT_NV15;
 need(ioctl(fd,VIDIOC_TRY_FMT,&candidate)==0,"try normal Main10 layout");
 struct v4l2_format after=get(fd,V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE);need(same(&before,&after),"TRY_FMT changed active format");
 puts("{\"case\":\"try-format-does-not-commit\",\"result\":\"PASS\"}");
 uint32_t sizes[][2]={{65472,65472},{47936,47936}};
 for(unsigned i=0;i<2;i++){
  struct v4l2_format f=before;f.fmt.pix_mp.pixelformat=V4L2_PIX_FMT_NV15;f.fmt.pix_mp.width=sizes[i][0];f.fmt.pix_mp.height=sizes[i][1];errno=0;
  need(ioctl(fd,VIDIOC_TRY_FMT,&f)==-1&&errno==EINVAL,"oversized TRY_FMT accepted/wrapped");after=get(fd,V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE);need(same(&before,&after),"failed TRY_FMT changed active capture");
  printf("{\"case\":\"reject-size-overflow-%ux%u\",\"errno\":%d,\"result\":\"PASS\"}\n",sizes[i][0],sizes[i][1],EINVAL);
 }
 need(ioctl(fd,VIDIOC_S_FMT,&candidate)==0,"commit valid Main10 capture");before=get(fd,V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE);need(same(&candidate,&before),"capture commit differs");
 uint64_t width=before.fmt.pix_mp.width,height=before.fmt.pix_mp.height,stride=((width+3)&~3ULL)*5/4;
 uint64_t data=stride*(height+(height+1)/2),mv=128*((width+15)/16)*((height+15)/16);
 need(before.fmt.pix_mp.pixelformat==V4L2_PIX_FMT_NV15&&before.fmt.pix_mp.plane_fmt[0].bytesperline==stride&&before.fmt.pix_mp.plane_fmt[0].sizeimage==data+mv,"NV15 layout/colmv size");
 puts("{\"case\":\"valid-NV15-layout-and-colmv\",\"result\":\"PASS\"}");
 struct v4l2_format coded_before=get(fd,V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE),huge=coded_before;huge.fmt.pix_mp.width=65472;huge.fmt.pix_mp.height=65472;errno=0;
 need(ioctl(fd,VIDIOC_S_FMT,&huge)==-1&&errno==EINVAL,"oversized coded format accepted");
 struct v4l2_format coded_after=get(fd,V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE);after=get(fd,V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE);need(same(&before,&after)&&same(&coded_before,&coded_after),"failed S_FMT partially committed state");
 puts("{\"case\":\"failed-output-format-is-atomic\",\"result\":\"PASS\"}");
 close(fd);return 0;
}
