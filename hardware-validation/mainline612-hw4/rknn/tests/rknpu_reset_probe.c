#include <sys/ioctl.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdio.h>
#include "rknpu_ioctl.h"
int main(int argc,char **argv){if(argc!=2)return 64;int fd=open(argv[1],O_RDWR|O_CLOEXEC);if(fd<0)return 1;struct rknpu_action a={.flags=RKNPU_ACT_RESET};int r=ioctl(fd,DRM_IOCTL_RKNPU_ACTION,&a);if(r)perror("NPU quiesced reset");close(fd);printf("QUIESCED_NPU_RESET_%s\n",r?"FAIL":"PASS");return r?1:0;}
