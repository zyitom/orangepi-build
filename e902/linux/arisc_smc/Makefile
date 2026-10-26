# Makefile -- external kernel module arisc_smc (see README.md)
#   make KDIR=<prepared arm64 kernel build tree> CROSS_COMPILE=aarch64-none-linux-gnu-
obj-m += arisc_smc.o

KDIR ?= /lib/modules/$(shell uname -r)/build

all:
	$(MAKE) ARCH=arm64 -C $(KDIR) M=$(CURDIR) modules

clean:
	$(MAKE) ARCH=arm64 -C $(KDIR) M=$(CURDIR) clean
