#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <stdint.h>
#include "rga-uapi-test.h"
static void dump(const struct rga_req*q,FILE*f){fprintf(f,"{\"src_format\":%u,\"dst_format\":%u,\"src_w\":%u,\"src_h\":%u,\"src_stride\":%u,\"dst_w\":%u,\"dst_h\":%u,\"dst_stride\":%u,\"src_compact\":%u,\"dst_compact\":%u,\"src_endian\":%u,\"dst_endian\":%u}\n",q->src.format,q->dst.format,q->src.act_w,q->src.act_h,q->src.vir_w,q->dst.act_w,q->dst.act_h,q->dst.vir_w,q->src.compact_mode,q->dst.compact_mode,q->src.is_10b_endian,q->dst.is_10b_endian);}
int ioctl(int fd,unsigned long req,...){va_list ap;va_start(ap,req);void*arg=va_arg(ap,void*);va_end(ap);int(*real)(int,unsigned long,...)=dlsym(RTLD_NEXT,"ioctl");const char*path=getenv("RGA_IOCTL_TRACE");if(path && arg){FILE*f=NULL;if(req==RGA_BLIT_SYNC||req==RGA_BLIT_ASYNC){f=fopen(path,"a");if(f)dump(arg,f);}else if(req==RGA_IOC_REQUEST_SUBMIT||req==RGA_IOC_REQUEST_CONFIG){const struct rga_user_request*u=arg;if(u->task_num>0&&u->task_num<=256&&u->task_ptr){f=fopen(path,"a");if(f)for(unsigned i=0;i<u->task_num;i++)dump(&((const struct rga_req*)(uintptr_t)u->task_ptr)[i],f);}}if(f)fclose(f);}return real(fd,req,arg);}
