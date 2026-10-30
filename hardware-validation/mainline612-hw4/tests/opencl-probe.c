#define CL_TARGET_OPENCL_VERSION 120
#include <CL/cl.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#define CHECK(call) do { cl_int s=(call); if(s!=CL_SUCCESS){fprintf(stderr,"%s failed %d at line%d\n",#call,s,__LINE__);exit(2);} } while(0)
static const char *code=
"__kernel void integer_math(__global const uint*a,__global uint*b){uint i=get_global_id(0);b[i]=(a[i]*1664525u+1013904223u)^i;}\n"
"__kernel void saxpy(__global const float*a,__global const float*b,__global float*c){uint i=get_global_id(0);c[i]=2.0f*a[i]+b[i];}\n"
"__kernel void local_sum(__global const uint*a,__global uint*b,__local uint*t){uint i=get_global_id(0),j=get_local_id(0);t[j]=a[i];barrier(CLK_LOCAL_MEM_FENCE);for(uint d=get_local_size(0)/2;d;d/=2){if(j<d)t[j]+=t[j+d];barrier(CLK_LOCAL_MEM_FENCE);}if(j==0)b[get_group_id(0)]=t[0];}\n"
"__kernel void image_read(read_only image2d_t a,__global uint*b){uint x=get_global_id(0),y=get_global_id(1);const sampler_t s=CLK_NORMALIZED_COORDS_FALSE|CLK_ADDRESS_CLAMP_TO_EDGE|CLK_FILTER_NEAREST;float4 v=read_imagef(a,s,(int2)(x,y));uint4 q=convert_uint4_rte(v*255.0f);b[y*128+x]=q.x|(q.y<<8)|(q.z<<16)|(q.w<<24);}\n";
static int profiling_supported;
static cl_ulong elapsed(cl_event event){if(!profiling_supported){clReleaseEvent(event);return 0;}cl_ulong a,b;CHECK(clGetEventProfilingInfo(event,CL_PROFILING_COMMAND_START,sizeof(a),&a,NULL));CHECK(clGetEventProfilingInfo(event,CL_PROFILING_COMMAND_END,sizeof(b),&b,NULL));if(b<a)exit(3);clReleaseEvent(event);return b-a;}
int main(void){
 cl_platform_id platforms[16],platform=NULL;cl_device_id device=NULL;cl_uint n=0;CHECK(clGetPlatformIDs(16,platforms,&n));
 for(cl_uint i=0;i<n&&!device;i++){cl_device_id ds[16];cl_uint m=0;if(clGetDeviceIDs(platforms[i],CL_DEVICE_TYPE_GPU,16,ds,&m)==CL_SUCCESS)for(cl_uint j=0;j<m;j++){char name[256]={0};clGetDeviceInfo(ds[j],CL_DEVICE_NAME,sizeof(name),name,NULL);if(strstr(name,"Mali-G610")){platform=platforms[i];device=ds[j];break;}}}
 if(!device){fprintf(stderr,"No actual Mali-G610 GPU OpenCL device\n");return 4;}
 char name[256]={0},version[256]={0},driver[256]={0},pname[256]={0};cl_uint vendor=0;cl_device_type type=0;
 CHECK(clGetDeviceInfo(device,CL_DEVICE_NAME,sizeof(name),name,NULL));CHECK(clGetDeviceInfo(device,CL_DEVICE_VERSION,sizeof(version),version,NULL));CHECK(clGetDeviceInfo(device,CL_DRIVER_VERSION,sizeof(driver),driver,NULL));CHECK(clGetDeviceInfo(device,CL_DEVICE_VENDOR_ID,sizeof(vendor),&vendor,NULL));CHECK(clGetDeviceInfo(device,CL_DEVICE_TYPE,sizeof(type),&type,NULL));CHECK(clGetPlatformInfo(platform,CL_PLATFORM_NAME,sizeof(pname),pname,NULL));
 if(!(type&CL_DEVICE_TYPE_GPU)||vendor!=0x13b5){fprintf(stderr,"Wrong GPU identity\n");return 5;}
 cl_int err;cl_context ctx=clCreateContext(NULL,1,&device,NULL,NULL,&err);CHECK(err);cl_command_queue_properties supported_properties=0;CHECK(clGetDeviceInfo(device,CL_DEVICE_QUEUE_PROPERTIES,sizeof(supported_properties),&supported_properties,NULL));size_t timer_resolution=0;CHECK(clGetDeviceInfo(device,CL_DEVICE_PROFILING_TIMER_RESOLUTION,sizeof(timer_resolution),&timer_resolution,NULL));profiling_supported=!!(supported_properties&CL_QUEUE_PROFILING_ENABLE)&&timer_resolution>0;cl_command_queue q=clCreateCommandQueue(ctx,device,profiling_supported?CL_QUEUE_PROFILING_ENABLE:0,&err);CHECK(err);
 cl_program program=clCreateProgramWithSource(ctx,1,&code,NULL,&err);CHECK(err);err=clBuildProgram(program,1,&device,"-cl-std=CL1.2 -I/home/orangepi/rusticl26-iso/usr/lib/llvm-22/lib/clang/22/include",NULL,NULL);
 if(err!=CL_SUCCESS){size_t size=0;clGetProgramBuildInfo(program,device,CL_PROGRAM_BUILD_LOG,0,NULL,&size);char *s=calloc(size+1,1);clGetProgramBuildInfo(program,device,CL_PROGRAM_BUILD_LOG,size,s,NULL);fprintf(stderr,"Build log:\n%s\n",s);free(s);CHECK(err);}
 const size_t count=65536,local=64,bytes=count*4;uint32_t *a=malloc(bytes),*b=malloc(bytes);float *fa=malloc(bytes),*fb=malloc(bytes),*fc=malloc(bytes);
 for(size_t i=0;i<count;i++){a[i]=(uint32_t)(i*13+7)%251;fa[i]=(float)(i%1024);fb[i]=(float)(i%251);}
 cl_mem ma=clCreateBuffer(ctx,CL_MEM_READ_ONLY|CL_MEM_COPY_HOST_PTR,bytes,a,&err);CHECK(err);cl_mem mb=clCreateBuffer(ctx,CL_MEM_READ_WRITE,bytes,NULL,&err);CHECK(err);
 cl_kernel kernel=clCreateKernel(program,"integer_math",&err);CHECK(err);CHECK(clSetKernelArg(kernel,0,sizeof(ma),&ma));CHECK(clSetKernelArg(kernel,1,sizeof(mb),&mb));cl_event event;
 CHECK(clEnqueueNDRangeKernel(q,kernel,1,NULL,&count,&local,0,NULL,&event));CHECK(clEnqueueReadBuffer(q,mb,CL_TRUE,0,bytes,b,0,NULL,NULL));for(size_t i=0;i<count;i++)if(b[i]!=((a[i]*1664525u+1013904223u)^(uint32_t)i)){fprintf(stderr,"Integer mismatch %zu\n",i);return 6;}cl_ulong integer_ns=elapsed(event);clReleaseKernel(kernel);
 kernel=clCreateKernel(program,"local_sum",&err);CHECK(err);CHECK(clSetKernelArg(kernel,0,sizeof(ma),&ma));CHECK(clSetKernelArg(kernel,1,sizeof(mb),&mb));CHECK(clSetKernelArg(kernel,2,local*4,NULL));
 CHECK(clEnqueueNDRangeKernel(q,kernel,1,NULL,&count,&local,0,NULL,&event));CHECK(clEnqueueReadBuffer(q,mb,CL_TRUE,0,(count/local)*4,b,0,NULL,NULL));for(size_t i=0;i<count/local;i++){uint32_t sum=0;for(size_t j=0;j<local;j++)sum+=a[i*local+j];if(b[i]!=sum){fprintf(stderr,"Local barrier/reduction mismatch %zu\n",i);return 7;}}cl_ulong reduction_ns=elapsed(event);clReleaseKernel(kernel);
 cl_mem mfa=clCreateBuffer(ctx,CL_MEM_READ_ONLY|CL_MEM_COPY_HOST_PTR,bytes,fa,&err);CHECK(err);cl_mem mfb=clCreateBuffer(ctx,CL_MEM_READ_ONLY|CL_MEM_COPY_HOST_PTR,bytes,fb,&err);CHECK(err);
 kernel=clCreateKernel(program,"saxpy",&err);CHECK(err);CHECK(clSetKernelArg(kernel,0,sizeof(mfa),&mfa));CHECK(clSetKernelArg(kernel,1,sizeof(mfb),&mfb));CHECK(clSetKernelArg(kernel,2,sizeof(mb),&mb));
 CHECK(clEnqueueNDRangeKernel(q,kernel,1,NULL,&count,&local,0,NULL,&event));CHECK(clEnqueueReadBuffer(q,mb,CL_TRUE,0,bytes,fc,0,NULL,NULL));for(size_t i=0;i<count;i++)if(fc[i]!=2.0f*fa[i]+fb[i]){fprintf(stderr,"Float mismatch %zu\n",i);return 8;}cl_ulong saxpy_ns=elapsed(event);clReleaseKernel(kernel);
 cl_bool images=CL_FALSE;CHECK(clGetDeviceInfo(device,CL_DEVICE_IMAGE_SUPPORT,sizeof(images),&images,NULL));int image_pass=0;cl_ulong image_ns=0;
 if(images){for(size_t i=0;i<128*96;i++)a[i]=((uint32_t)i*2654435761u)|0xff000000u;cl_image_format fmt={CL_RGBA,CL_UNORM_INT8};cl_image_desc desc={0};desc.image_type=CL_MEM_OBJECT_IMAGE2D;desc.image_width=128;desc.image_height=96;cl_mem image=clCreateImage(ctx,CL_MEM_READ_ONLY|CL_MEM_COPY_HOST_PTR,&fmt,&desc,a,&err);CHECK(err);
  kernel=clCreateKernel(program,"image_read",&err);CHECK(err);CHECK(clSetKernelArg(kernel,0,sizeof(image),&image));CHECK(clSetKernelArg(kernel,1,sizeof(mb),&mb));size_t global[2]={128,96};CHECK(clEnqueueNDRangeKernel(q,kernel,2,NULL,global,NULL,0,NULL,&event));CHECK(clEnqueueReadBuffer(q,mb,CL_TRUE,0,128*96*4,b,0,NULL,NULL));if(memcmp(a,b,128*96*4)){fprintf(stderr,"Image sampler mismatch\n");return 9;}image_ns=elapsed(event);image_pass=1;clReleaseKernel(kernel);clReleaseMemObject(image);}
 CHECK(clFinish(q));
 fprintf(stderr,"OpenCL queue profiling supported: %s\n",profiling_supported?"yes":"no");
 printf("{\"result\":\"PASS\",\"api\":\"OpenCL\",\"platform\":\"%s\",\"device\":\"%s\",\"vendor\":%u,\"device_version\":\"%s\",\"driver\":\"%s\",\"uint32_exact_values\":%zu,\"float_exact_values\":%zu,\"local64_barrier_exact_groups\":%zu,\"rgba8_image_exact_pixels\":%d,\"kernel_profile_nanoseconds\":{\"integer\":%llu,\"reduction\":%llu,\"saxpy\":%llu,\"image\":%llu}}\n",pname,name,vendor,version,driver,count,count,count/local,image_pass?128*96:0,(unsigned long long)integer_ns,(unsigned long long)reduction_ns,(unsigned long long)saxpy_ns,(unsigned long long)image_ns);
 clReleaseMemObject(ma);clReleaseMemObject(mb);clReleaseMemObject(mfa);clReleaseMemObject(mfb);clReleaseProgram(program);clReleaseCommandQueue(q);clReleaseContext(ctx);free(a);free(b);free(fa);free(fb);free(fc);return 0;
}
