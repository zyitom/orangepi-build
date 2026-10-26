// SPDX-License-Identifier: GPL-2.0
/*
 * arisc_smc - probe BL31's (sun60iw2 monitor.fex) SIP SMC interface for the
 * E902 RISC-V SCP core.
 *
 * mode=0 (default, read-only): dump E902_CFG (0x07032000..0x0703221f),
 *   R-CCU RISCV clock/bus-gate-reset regs and the RTC para-handover register.
 *   No SMC is issued.
 * mode=1 (needs confirm=1): issue SMC 0x8000ff42, the least destructive SIP
 *   call found by static analysis: BL31 only reads the thermal-sensor reg
 *   0x07052008 and returns ((val & 0xf) == 8). No writes, no SCP involvement.
 * mode=2 (needs confirm=1): issue SMC 0x8000ff10 (ARM_SVC_ARISC_STARTUP) with
 *   arg1 = physical address of a marker buffer. BL31 stores arg1 (32-bit) into
 *   RTC_RECORD (0x0709010c), copies 0x28000 bytes from the fixed DRAM address
 *   0x48100000 into SCP SRAM, pokes the release regs and then WAITS FOREVER
 *   for the SCP's AR100_STARTUP_NOTIFY (type 0x90) msgbox message.
 *   While the vendor SCP is already running this is expected to corrupt SCP
 *   state and hang the calling CPU in EL3 -> power cycle to recover.
 *
 * See scratchpad glm/smc-report.md (BL31 disassembly) and README.md here.
 */

#include <linux/module.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/printk.h>
#include <linux/err.h>
#include <linux/dma-mapping.h>
#include <linux/arm-smccc.h>
#include <linux/types.h>

#define E902_CFG_BASE		0x07032000UL
#define E902_CFG_DUMP_SIZE	0x220		/* 0x07032000..0x0703221f */
#define E902_RST_START_ADDR	(E902_CFG_BASE + 0x204)	/* reset PC */

#define RCCU_RISCV_REG_BASE	0x07010200UL	/* map 0x210 (clk) + 0x21c (BGR) */
#define RCCU_RISCV_CLK_OFF	0x10
#define RCCU_RISCV_BGR_OFF	0x1c		/* RISCV bus gate/reset */

#define RTC_RECORD_BASE		0x07090100UL	/* map 0x0709010c (dts_cfg handover) */
#define RTC_RECORD_OFF		0x0c

#define SIP_ARISC_STARTUP	0x8000ff10U	/* handler 0x4800ae88 */
#define SIP_THS_READY		0x8000ff42U	/* reads 0x07052008 only */

static int mode;
static int confirm;
module_param(mode, int, 0444);
MODULE_PARM_DESC(mode, "0=read-only dump (default), 1=SMC 0x8000ff42 probe, 2=SMC 0x8000ff10 (DANGEROUS)");
module_param(confirm, int, 0444);
MODULE_PARM_DESC(confirm, "must be 1 to allow modes 1 and 2");

static void __iomem *e902_cfg;
static void __iomem *rccu_riscv;
static void __iomem *rtc_record;

static void dump_regs(const char *tag)
{
	int i;

	pr_info("arisc_smc: %s E902_CFG 0x%08llx..0x%08llx:\n", tag,
		(u64)E902_CFG_BASE, (u64)(E902_CFG_BASE + E902_CFG_DUMP_SIZE - 1));
	for (i = 0; i < E902_CFG_DUMP_SIZE / 16; i++) {
		u32 __iomem *p = e902_cfg + i * 16;

		pr_info("  %08llx: %08x %08x %08x %08x\n",
			(u64)(E902_CFG_BASE + i * 16),
			readl_relaxed(p), readl_relaxed(p + 1),
			readl_relaxed(p + 2), readl_relaxed(p + 3));
	}
	pr_info("arisc_smc: %s R-CCU RISCV_CLK(0x07010210)=%08x RISCV_BGR(0x0701021c)=%08x\n",
		tag, readl_relaxed(rccu_riscv + RCCU_RISCV_CLK_OFF),
		readl_relaxed(rccu_riscv + RCCU_RISCV_BGR_OFF));
	pr_info("arisc_smc: %s RTC_RECORD(0x0709010c, dts_cfg ptr BL31 stored at boot)=%08x\n",
		tag, readl_relaxed(rtc_record + RTC_RECORD_OFF));
}

static void do_smccc(u32 fid, unsigned long arg1, const char *what)
{
	struct arm_smccc_res res;

	pr_info("arisc_smc: issuing SMC 0x%08x (%s) a1=0x%lx a2=0 a3=0\n",
		fid, what, arg1);
	arm_smccc_smc(fid, arg1, 0, 0, 0, 0, 0, 0, &res);
	/* May never be reached: BL31's ff10 handler waits (unbounded) for the
	 * SCP ready message. */
	pr_info("arisc_smc: SMC 0x%08x returned a0=0x%016llx a1=0x%016llx a2=0x%016llx a3=0x%016llx\n",
		fid, (unsigned long long)res.a0, (unsigned long long)res.a1,
		(unsigned long long)res.a2, (unsigned long long)res.a3);
}

static int __init arisc_smc_init(void)
{
	int ret = 0;

	pr_info("arisc_smc: loaded mode=%d confirm=%d\n", mode, confirm);

	if (mode < 0 || mode > 2)
		return -EINVAL;

	if (mode != 0 && confirm != 1) {
		pr_err("arisc_smc: mode %d refused: pass confirm=1 to acknowledge the risk\n",
		       mode);
		return -EPERM;
	}

	e902_cfg  = ioremap(E902_CFG_BASE, E902_CFG_DUMP_SIZE);
	rccu_riscv = ioremap(RCCU_RISCV_REG_BASE, 0x20);
	rtc_record = ioremap(RTC_RECORD_BASE, 0x10);
	if (!e902_cfg || !rccu_riscv || !rtc_record) {
		pr_err("arisc_smc: ioremap failed\n");
		ret = -ENOMEM;
		goto out;
	}

	dump_regs("before:");

	if (mode == 1) {
		/* Read-only probe: BL31 reads 0x07052008 (thermal sensor),
		 * returns ((val & 0xf) == 8). No MMIO writes, no SCP, no wait. */
		do_smccc(SIP_THS_READY, 0, "THS ready probe, read-only");
		dump_regs("after:");
	} else if (mode == 2) {
		/* arg1 is stored verbatim (32-bit) into RTC_RECORD 0x0709010c.
		 * The vendor SCP reads it only at its own boot; the copied image
		 * comes from the fixed DRAM address 0x48100000, not from arg1. */
		void *buf;
		dma_addr_t phys;

		buf = dma_alloc_coherent(NULL, PAGE_SIZE, &phys, GFP_KERNEL);
		if (!buf) {
			pr_err("arisc_smc: cannot allocate dts_cfg marker buffer\n");
			ret = -ENOMEM;
			goto out;
		}
		memset(buf, 0, PAGE_SIZE);
		((u32 *)buf)[0] = 0x43535241;	/* 'ARSC' marker */
		((u32 *)buf)[1] = 0x1;		/* format version */
		((u32 *)buf)[2] = lower_32_bits(phys);
		pr_info("arisc_smc: dts_cfg marker buffer phys=0x%llx (rest zero-filled)\n",
			(u64)phys);
		pr_warn("arisc_smc: MODE 2: expected outcome is SCP state corruption under the running core + this CPU hanging in EL3 waiting for the SCP ready message. Power cycle to recover. SD card is untouched.\n");

		do_smccc(SIP_ARISC_STARTUP, phys, "ARISC STARTUP 0x8000ff10");

		dump_regs("after:");	/* only reached if the SMC returned */
		dma_free_coherent(NULL, PAGE_SIZE, buf, phys);
	} else {
		pr_info("arisc_smc: read-only mode, no SMC issued\n");
	}

out:
	if (ret != 0) {
		iounmap(e902_cfg);
		iounmap(rccu_riscv);
		iounmap(rtc_record);
	}
	return ret;
}

static void __exit arisc_smc_exit(void)
{
	iounmap(e902_cfg);
	iounmap(rccu_riscv);
	iounmap(rtc_record);
	pr_info("arisc_smc: unloaded\n");
}

module_init(arisc_smc_init);
module_exit(arisc_smc_exit);

MODULE_DESCRIPTION("Probe BL31 SIP SMC interface for the sun60iw2 E902 SCP core");
MODULE_AUTHOR("zyi <zyi024424@gmail.com>");
MODULE_LICENSE("GPL");
