from pathlib import Path
import subprocess,hashlib,json
base=Path(__file__).resolve().parent
source=Path('/home/zyi/Desktop/orangepi5-build/hardware-validation/mainline612-hw4/boot/hw4-iep2-rga3-mpp.dts')
s=source.read_text()
def span(name):
 start=s.index('\n\t'+name+' {')
 brace=s.index('{',start);depth=1;i=brace+1
 while depth:
  depth+=(s[i]=='{')-(s[i]=='}');i+=1
 assert s[i]==';'
 return start,i+1
def replace(name,body):
 global s
 a,b=span(name);s=s[:a]+'\n\t'+name+' {\n'+body+'\n\t};'+s[b:]
for node in ['npu@fdac0000','npu@fdad0000','iommu@fdac9000','iommu@fdad9000']:
 a,b=span(node);seg=s[a:b].replace('status = "okay"','status = "disabled"');s=s[:a]+seg+s[b:]
s=s.replace('regulator-name = "vdd_npu_s0";','regulator-name = "vdd_npu_s0";\n\t\t\tphandle = <0x118>;',1)
replace('npu@fdab0000','''  compatible = "rockchip,rk3588-rknpu";
  reg = <0 0xfdab0000 0 0x10000>, <0 0xfdac0000 0 0x10000>, <0 0xfdad0000 0 0x10000>;
  interrupts = <0 110 4 0>, <0 111 4 0>, <0 112 4 0>;
  interrupt-names = "npu0_irq", "npu1_irq", "npu2_irq";
  clocks = <0x0a 6>, <0x1f 287>, <0x1f 276>, <0x1f 278>,
           <0x1f 288>, <0x1f 277>, <0x1f 279>, <0x1f 291>;
  clock-names = "clk_npu", "aclk0", "aclk1", "aclk2", "hclk0", "hclk1", "hclk2", "pclk";
  assigned-clocks = <0x0a 6>;
  assigned-clock-rates = <200000000>;
  resets = <0x1f 272>, <0x1f 250>, <0x1f 254>, <0x1f 274>, <0x1f 252>, <0x1f 256>;
  reset-names = "srst_a0", "srst_a1", "srst_a2", "srst_h0", "srst_h1", "srst_h2";
  power-domains = <0x20 9>, <0x20 10>, <0x20 11>;
  power-domain-names = "npu0", "npu1", "npu2";
  operating-points-v2 = <0x11a>;
  rknpu-supply = <0x118>;
  iommus = <0x105>;
  #cooling-cells = <2>;
  phandle = <0x119>;
  status = "okay";''')
replace('iommu@fdab9000','''  compatible = "rockchip,rk3588-iommu", "rockchip,rk3568-iommu";
  reg = <0 0xfdab9000 0 0x100>, <0 0xfdaba000 0 0x100>,
        <0 0xfdaca000 0 0x100>, <0 0xfdada000 0 0x100>;
  interrupts = <0 110 4 0>, <0 111 4 0>, <0 112 4 0>;
  interrupt-names = "npu0_mmu", "npu1_mmu", "npu2_mmu";
  clocks = <0x1f 287>, <0x1f 276>, <0x1f 278>, <0x1f 288>, <0x1f 277>, <0x1f 279>;
  clock-names = "aclk0", "aclk1", "aclk2", "iface0", "iface1", "iface2";
  rockchip,all-iommu-clocks;
  power-domains = <0x20 9>;
  #iommu-cells = <0>;
  phandle = <0x105>;
  status = "okay";''')
# Existing NPU critical trip remains exactly 115 C. Add state based passive cooling.
a=s.index('\n\t\tnpu-thermal {');b=s.index('\n\t\n',a)
node=s[a:b]
node=node.replace('polling-delay-passive = <0x00>','polling-delay-passive = <100>')
node=node.replace('polling-delay = <0x00>','polling-delay = <1000>')
node=node.replace('\n\t\t\ttrips {','\n\t\t\ttrips {\n npu-warm { temperature = <75000>; hysteresis = <5000>; type = "passive"; phandle = <0x11b>; };')
# Insert cooling map before final NPU zone close.
pos=node.rfind('\n\t\t};')
node=node[:pos]+'''\n   cooling-maps { map-npu { trip = <0x11b>; cooling-device = <0x119 0xffffffff 0xffffffff>; }; };'''+node[pos:]
s=s[:a]+node+s[b:]
pos=s.rfind('};')
s=s[:pos]+''' npu-api-opp-table {
 compatible = "operating-points-v2";
 phandle = <0x11a>;
 opp-100000000 { opp-hz = /bits/ 64 <100000000>; opp-microvolt = <750000>; };
 opp-200000000 { opp-hz = /bits/ 64 <200000000>; opp-microvolt = <750000>; };
 };
'''+s[pos:]
(base/'rk3588s-orangepi-5-rknpu.dts').write_text(s)
subprocess.run(['dtc','-I','dts','-O','dtb','-o',str(base/'rk3588s-orangepi-5.dtb'),str(base/'rk3588s-orangepi-5-rknpu.dts')],check=True,stderr=(base/'dtc.log').open('w'))
print(hashlib.sha256((base/'rk3588s-orangepi-5.dtb').read_bytes()).hexdigest())
