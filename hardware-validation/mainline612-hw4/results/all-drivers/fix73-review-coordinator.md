# Coordinator check of bounded ZCode review

Review was limited to embedded diff, no hardware. Original report retained unchanged.

1. Device argument: review premise incorrect. Existing official rockchip-iommu.c calls report_iommu_fault(domain, iommu->dev, ...); old and new both pass provider device. RGA callback does not use iommu_dev.
2. Raw status: inspected rga_iommu_intr_fault_handler: it expects RGA_IOMMU_IRQ_PAGE_FAULT(1)/BUS_ERROR(2), not access flags. Passing native raw bits is intentional; old callback conflated WRITE=2 with bus error.
3. Partial earlier schedulers: candidate explicitly rejects any scheduler count other than1 before bind; failed notifier registration adds no callback; subsequent platform unregister calls rga_iommu_remove and puts group. No preceding scheduler exists.
4. Improved: now attach any multi-domain DT by actual power-domain count, while retaining exact3 validation for combined NPU marker. Missing marker no longer prevents multi-domain attachment.
5. Four register banks and3IRQs already exist in the pre-trial DT, were not added by this patch. New DT only changes power-domains and power-domain-names, plus previously proved CPUcaps.
6. rkvenc_irq() lines1817+ reads status, clears int_clr_base before queueing completion; watchdog status also masked. mpp_dev_irq() converts wake-thread return to handled and queues work. No ONESHOT in selected JPEG/IEP files.

All remain UNTESTED on hardware. Source/compile evidence does not establish recovery from the original abort or shutdown hang.
