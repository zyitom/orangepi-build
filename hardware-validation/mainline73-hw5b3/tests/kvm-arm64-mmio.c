// SPDX-License-Identifier: MIT
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/kvm.h>
#include <sched.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "FAIL line=%d errno=%d (%s)\n", __LINE__, errno, strerror(errno)); exit(1); } } while (0)
#define CORE(name) (KVM_REG_ARM64 | KVM_REG_SIZE_U64 | KVM_REG_ARM_CORE | KVM_REG_ARM_CORE_REG(name))
static void timeout_handler(int sig) { (void)sig; }
static void regset(int fd, uint64_t id, uint64_t value)
{
 struct kvm_one_reg r = {.id = id, .addr = (uintptr_t)&value};
 CHECK(ioctl(fd, KVM_SET_ONE_REG, &r) == 0);
}

int main(void)
{
 struct sigaction sa = {.sa_handler = timeout_handler};
 CHECK(sigaction(SIGALRM, &sa, NULL) == 0);
 int kvm = open("/dev/kvm", O_RDWR | O_CLOEXEC);
 CHECK(kvm >= 0 && ioctl(kvm, KVM_GET_API_VERSION, 0) == 12);
 long page = sysconf(_SC_PAGESIZE);
 int run_size = ioctl(kvm, KVM_GET_VCPU_MMAP_SIZE, 0);
 CHECK(page >= 4096 && run_size >= (int)sizeof(struct kvm_run));
 for (int cpu = 0; cpu < 8; cpu++) {
  cpu_set_t affinity;
  CPU_ZERO(&affinity); CPU_SET(cpu, &affinity);
  CHECK(sched_setaffinity(0, sizeof(affinity), &affinity) == 0);
  CHECK(sched_getcpu() == cpu);
  int vm = ioctl(kvm, KVM_CREATE_VM, 0);
  CHECK(vm >= 0);
  uint32_t *code = mmap(NULL, page, PROT_READ | PROT_WRITE | PROT_EXEC,
                        MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  CHECK(code != MAP_FAILED);
  code[0] = 0xd2800540; /* mov x0, #42 */
  code[1] = 0xf9000020; /* str x0, [x1]: guest-only unmapped MMIO */
  code[2] = 0x14000000;
  __builtin___clear_cache((char *)code, (char *)(code + 3));
  struct kvm_userspace_memory_region region = {
   .slot = 0, .guest_phys_addr = 0x400000,
   .memory_size = page, .userspace_addr = (uintptr_t)code
  };
  CHECK(ioctl(vm, KVM_SET_USER_MEMORY_REGION, &region) == 0);
  int vcpu = ioctl(vm, KVM_CREATE_VCPU, 0);
  CHECK(vcpu >= 0);
  struct kvm_vcpu_init init = {0};
  CHECK(ioctl(vm, KVM_ARM_PREFERRED_TARGET, &init) == 0);
  CHECK(ioctl(vcpu, KVM_ARM_VCPU_INIT, &init) == 0);
  regset(vcpu, CORE(regs.pc), 0x400000);
  regset(vcpu, CORE(regs.pstate), 0x3c5); /* EL1h, DAIF masked */
  regset(vcpu, CORE(regs.regs[0]), 0);
  regset(vcpu, CORE(regs.regs[1]), 0x10000000);
  struct kvm_run *run = mmap(NULL, run_size, PROT_READ | PROT_WRITE,
                             MAP_SHARED, vcpu, 0);
  CHECK(run != MAP_FAILED);
  alarm(3);
  CHECK(ioctl(vcpu, KVM_RUN, 0) == 0);
  alarm(0);
  CHECK(run->exit_reason == KVM_EXIT_MMIO);
  CHECK(run->mmio.phys_addr == 0x10000000 && run->mmio.is_write && run->mmio.len == 8);
  uint64_t value;
  memcpy(&value, run->mmio.data, sizeof(value));
  CHECK(value == 42);
  /* Finish the emulation without executing further guest instructions. */
  run->immediate_exit = 1;
  errno = 0;
  CHECK(ioctl(vcpu, KVM_RUN, 0) == -1 && errno == EINTR);
  printf("{\"cpu\":%d,\"result\":\"PASS\",\"guest_mmio_value\":%llu}\n",
         cpu, (unsigned long long)value);
  munmap(run, run_size); close(vcpu); close(vm); munmap(code, page);
 }
 close(kvm);
 puts("KVM_ALL_8_PHYSICAL_CPUS_GUEST_INSTRUCTIONS_VERIFIED");
 return 0;
}
