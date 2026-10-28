// nbg-run-file.cpp — self-contained NBG runner (multi-in/multi-out), file in/out.
// Vendor /opt/yolov5 demo aborts (resize inv_scale_x>0) on its 1-in/3-out model;
// this demo runs ANY NBG on the real NPU via VIPLite, feeds a raw input tensor
// file, dumps every output tensor verbatim. Real NPU execution only.
#include "vip_lite.h"
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <ctime>
#include <vector>
#include <string>

#define VIP_CHECK(call) do { vip_status_e s_=(call); if(s_!=VIP_SUCCESS){ \
  std::printf("NPU-FAIL %s status=%d line=%d\n", #call, (int)s_, __LINE__); return 3;} } while(0)

static std::size_t fmt_bytes(vip_uint32_t f){
  switch(f){ case VIP_BUFFER_FORMAT_UINT8: case VIP_BUFFER_FORMAT_INT8:
    case VIP_BUFFER_FORMAT_CHAR: case VIP_BUFFER_FORMAT_BOOL8: return 1;
    case VIP_BUFFER_FORMAT_UINT16: case VIP_BUFFER_FORMAT_INT16:
    case VIP_BUFFER_FORMAT_FP16: case VIP_BUFFER_FORMAT_BFP16: return 2;
    case VIP_BUFFER_FORMAT_FP32: case VIP_BUFFER_FORMAT_INT32:
    case VIP_BUFFER_FORMAT_UINT32: return 4;
    default: return 0; } }

struct T {
  vip_uint32_t nd=0, dims[8]={}, fmt=0, quant=0; float sc=0; vip_uint32_t zp=0; std::size_t bytes=0;
};

static vip_buffer mkbuf(const T& t){
  vip_buffer_create_params_t p{}; p.num_of_dims=t.nd;
  for(vip_uint32_t k=0;k<t.nd;k++) p.sizes[k]=t.dims[k];
  p.data_format=t.fmt; p.quant_format=t.quant;
  if(t.quant==VIP_BUFFER_QUANTIZE_TF_ASYMM){ p.quant_data.affine.scale=t.sc;
    p.quant_data.affine.zeroPoint=(vip_int32_t)t.zp; }
  vip_buffer b=nullptr;
  if(vip_create_buffer(&p,sizeof(p),&b)!=VIP_SUCCESS) return nullptr;
  return b; }

int main(int argc,char**argv){
  if(argc<3){ std::printf("usage: %s <model.nb> <input.raw> [dumpdir]\n", argv[0]); return 2; }
  const char* model=argv[1], *infile=argv[2]; const char* dd = argc>3?argv[3]:".";
  VIP_CHECK(vip_init());
  vip_network net=nullptr;
  VIP_CHECK(vip_create_network(model,0,VIP_CREATE_NETWORK_FROM_FILE,&net));
  vip_uint32_t nin=0,nout=0;
  VIP_CHECK(vip_query_network(net,VIP_NETWORK_PROP_INPUT_COUNT,&nin));
  VIP_CHECK(vip_query_network(net,VIP_NETWORK_PROP_OUTPUT_COUNT,&nout));
  std::printf("model %s: %u in / %u out\n",model,nin,nout);
  std::vector<T> ti(nin), to(nout);
  for(vip_uint32_t i=0;i<nin;i++){
    T&t=ti[i]; auto q=[&](vip_enum p,void*v){return vip_query_input(net,i,p,v);};
    VIP_CHECK(q(VIP_BUFFER_PROP_NUM_OF_DIMENSION,&t.nd));
    if(t.nd>8) return 4;
    VIP_CHECK(q(VIP_BUFFER_PROP_SIZES_OF_DIMENSION,t.dims));
    VIP_CHECK(q(VIP_BUFFER_PROP_DATA_FORMAT,&t.fmt));
    VIP_CHECK(q(VIP_BUFFER_PROP_QUANT_FORMAT,&t.quant));
    if(t.quant==VIP_BUFFER_QUANTIZE_TF_ASYMM){ VIP_CHECK(q(VIP_BUFFER_PROP_TF_SCALE,&t.sc));
      VIP_CHECK(q(VIP_BUFFER_PROP_TF_ZERO_POINT,&t.zp)); }
    std::size_t e=1; for(vip_uint32_t k=0;k<t.nd;k++) e*=t.dims[k];
    t.bytes=e*fmt_bytes(t.fmt); }
  for(vip_uint32_t i=0;i<nout;i++){
    T&t=to[i]; auto q=[&](vip_enum p,void*v){return vip_query_output(net,i,p,v);};
    VIP_CHECK(q(VIP_BUFFER_PROP_NUM_OF_DIMENSION,&t.nd));
    if(t.nd>8) return 4;
    VIP_CHECK(q(VIP_BUFFER_PROP_SIZES_OF_DIMENSION,t.dims));
    VIP_CHECK(q(VIP_BUFFER_PROP_DATA_FORMAT,&t.fmt));
    VIP_CHECK(q(VIP_BUFFER_PROP_QUANT_FORMAT,&t.quant));
    if(t.quant==VIP_BUFFER_QUANTIZE_TF_ASYMM){ VIP_CHECK(q(VIP_BUFFER_PROP_TF_SCALE,&t.sc));
      VIP_CHECK(q(VIP_BUFFER_PROP_TF_ZERO_POINT,&t.zp)); }
    std::size_t e=1; for(vip_uint32_t k=0;k<t.nd;k++) e*=t.dims[k];
    t.bytes=e*fmt_bytes(t.fmt); }
  auto pt=[](const char*w,const T&t,vip_uint32_t idx){
    std::printf("  %s[%u]: dims[",w,idx);
    for(vip_uint32_t k=0;k<t.nd;k++) std::printf("%s%u",k?", ":"",t.dims[k]);
    std::printf("] fmt=%u quant=%u sc=%.6g zp=%u = %zu B\n",t.fmt,t.quant,t.sc,t.zp,t.bytes); };
  for(vip_uint32_t i=0;i<nin;i++) pt("in",ti[i],i);
  for(vip_uint32_t i=0;i<nout;i++) pt("out",to[i],i);

  VIP_CHECK(vip_prepare_network(net));
  std::printf("vip_prepare_network OK\n");
  std::vector<vip_buffer> ib(nin,nullptr);
  for(vip_uint32_t i=0;i<nin;i++){
    ib[i]=mkbuf(ti[i]); if(!ib[i]){ std::printf("mkbuf-in fail\n"); return 3; }
    void* m=vip_map_buffer(ib[i]); if(!m) return 3;
    std::string fn = nin==1? infile : (std::string(infile)+".in"+std::to_string(i));
    FILE*f=fopen(fn.c_str(),"rb"); if(!f){ std::printf("open %s fail\n",fn.c_str()); return 3; }
    std::size_t got=fread(m,1,ti[i].bytes,f); fclose(f);
    if(got!=ti[i].bytes){ std::printf("input %s short: %zu/%zu\n",fn.c_str(),got,ti[i].bytes); return 3; }
    VIP_CHECK(vip_flush_buffer(ib[i],VIP_BUFFER_OPER_TYPE_FLUSH));
    VIP_CHECK(vip_set_input(net,i,ib[i])); }
  std::vector<vip_buffer> ob(nout,nullptr);
  for(vip_uint32_t i=0;i<nout;i++){ ob[i]=mkbuf(to[i]); if(!ob[i]) return 3;
    VIP_CHECK(vip_set_output(net,i,ob[i])); }

  struct timespec a,b; clock_gettime(CLOCK_MONOTONIC,&a);
  VIP_CHECK(vip_run_network(net));
  clock_gettime(CLOCK_MONOTONIC,&b);
  double ms=(b.tv_sec-a.tv_sec)*1e3+(b.tv_nsec-a.tv_nsec)/1e6;
  std::printf("vip_run_network OK in %.3f ms (first run)\n",ms);

  for(vip_uint32_t i=0;i<nout;i++){
    VIP_CHECK(vip_flush_buffer(ob[i],VIP_BUFFER_OPER_TYPE_INVALIDATE));
    void* m=vip_map_buffer(ob[i]); if(!m) return 3;
    unsigned char* p=(unsigned char*)m; unsigned long sum=0; unsigned mx=0,mn=255; std::size_t c64=0;
    for(std::size_t k=0;k<to[i].bytes;k++){ sum+=p[k]; if(p[k]>mx)mx=p[k]; if(p[k]<mn)mn=p[k]; }
    for(std::size_t k=0;k<to[i].bytes&&k<64;k++) if(p[k])c64++;
    std::printf("out[%u]: %zu B mean=%.1f min=%u max=%u nonzero-first64=%zu\n",
      i,to[i].bytes,(double)sum/to[i].bytes,mn,mx,c64);
    std::string fn=std::string(dd)+"/npu_out_"+std::to_string(i)+".bin";
    FILE*f=fopen(fn.c_str(),"wb"); if(f){ fwrite(m,1,to[i].bytes,f); fclose(f);
      std::printf("dumped %s\n",fn.c_str()); } else std::printf("dump %s FAILED\n",fn.c_str()); }

  for(auto&o:ob) vip_destroy_buffer(o);
  for(auto&x:ib) vip_destroy_buffer(x);
  vip_destroy_network(net); vip_destroy();
  std::printf("NBG-RUN-FILE-OK\n");
  return 0; }
