# SPDX-License-Identifier: GPL-2.0
# RKNPU 0.9.8 mainline 6.12 port (external module build)
obj-$(CONFIG_ROCKCHIP_RKNPU) += rknpu.o

# Optional feature macros are NOT in the mainline Kconfig; they must be
# defined here (Kbuild ccflags) so the #ifdef CONFIG_ROCKCHIP_RKNPU_* guards
# in the sources actually take effect. Selection: DRM_GEM memory manager,
# fence (sync_file), debugfs - see PORT-REVIEW.md.
ccflags-$(CONFIG_ROCKCHIP_RKNPU_DRM_GEM) += -DCONFIG_ROCKCHIP_RKNPU_DRM_GEM
ccflags-$(CONFIG_ROCKCHIP_RKNPU_FENCE) += -DCONFIG_ROCKCHIP_RKNPU_FENCE
ccflags-$(CONFIG_ROCKCHIP_RKNPU_DEBUG_FS) += -DCONFIG_ROCKCHIP_RKNPU_DEBUG_FS
ccflags-$(CONFIG_ROCKCHIP_RKNPU_DMA_HEAP) += -DCONFIG_ROCKCHIP_RKNPU_DMA_HEAP
ccflags-$(CONFIG_ROCKCHIP_RKNPU_SRAM) += -DCONFIG_ROCKCHIP_RKNPU_SRAM

ccflags-y += -I$(srctree)/$(src)/include
ccflags-y += -I$(src)/include
ccflags-y += -Werror

rknpu-y += rknpu_drv.o
rknpu-y += rknpu_reset.o
rknpu-y += rknpu_job.o
rknpu-y += rknpu_debugger.o
rknpu-y += rknpu_iommu.o
rknpu-$(CONFIG_PM_DEVFREQ) += rknpu_devfreq.o
rknpu-$(CONFIG_ROCKCHIP_RKNPU_SRAM) += rknpu_mm.o
rknpu-$(CONFIG_ROCKCHIP_RKNPU_FENCE) += rknpu_fence.o
rknpu-$(CONFIG_ROCKCHIP_RKNPU_DRM_GEM) += rknpu_gem.o
rknpu-$(CONFIG_ROCKCHIP_RKNPU_DMA_HEAP) += rknpu_mem.o
