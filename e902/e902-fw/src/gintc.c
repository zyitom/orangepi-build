/*
 * GINTC: the GIC -> E902 interrupt router.
 *
 * Base 0x02056000 = RV_INTERRUPT_CTRL, manual V1.00 ch.12.1.4 (ledger T39).
 * History: T38 used 0x07090000, which is the RTC (Linux owns it since kernel
 * patch 0029) -- every "hit" experiment before 2026-09-29 read and wrote RTC
 * registers and proved nothing.
 *
 * 2026-10-25 (this revision), offline reverse engineering of the shipped
 * bootloader chain settled the "vendor enable sequence" question:
 *   - bl31 (monitor.fex, sun60iw2p1 plat_pm.c) configures a *neighbouring*
 *     interrupt controller at 0x02054000 on every platform setup and again
 *     in the suspend path: 0xFFFFFFFF to 0x02054004 + 0x10*n (n = 0..12),
 *     0xFFFFFFFF to 0x02054104 + 0x10*n (n = 0..7), 0xFFFFFBFF to
 *     0x020540E0, plus CPUS-side 0x07002004/0x07002014/0x07002024 acks.
 *   - boot0, bl31 and u-boot contain *zero* references to 0x02055000
 *     (CPUS_INTERRUPT_CTRL) or 0x02056000 (RV_INTERRUPT_CTRL): no literal
 *     pool words, no movz/movk pairs, no lui. The vendor never routes GIC
 *     interrupts to the E902; there is no enable sequence to copy.
 * => The manual register geometry below is the only documented basis:
 *    INTC_CONFIG_REG0..7  @ +0x10..0x2C, one bit per GIC id, 1 = forward
 *    SYS_INT_STATE0..6    @ +0x100.., live state of the forwarded inputs
 * and the forwarded IRQs arrive on the E902 CLIC inputs 54..77 (manual
 * Table 12-2 "GINTC 转发的 GIC 中断"), NOT on CLIC input == GIC id.
 *
 * Experiment design (needs the board; this file only builds, never flashes):
 *   'M'  read-only SYS_INT_STATE monitor -- no GINTC writes at all
 *   'G'  forward GIC id 70 (GPADC; host: modprobe sunxi_gpadc = ~4 kHz
 *        storm), count arrivals on every CLIC input 54..77
 *   'H'  same for GIC id 121 (timer@3009000, ~70/s, always on)
 *   'L'  same for GIC id 69 (LRADC)
 *   'C'  arm CLIC 54..77 only (no GINTC writes): does anything arrive
 *        with the shipped all-zero config?
 *   'I'  per-input counters; 'g' disarm everything and restore regs.
 * Every write is a single-bit read-modify-write whose original value is
 * saved and restored; nothing outside 0x02056000..0x020561FF is touched.
 */
#include "fw.h"

#define GINTC_BASE		0x02056000u	/* RV_INTERRUPT_CTRL, man. 12.1.4 */
/* Guard against the RTC-mistake class: refuse to build against any base
 * that is not the manual's RV_INTERRUPT_CTRL. */
#define GINTC_BASE_SANITY	(GINTC_BASE == 0x02056000u ? 1 : -1)
typedef char gintc_base_sanity[(GINTC_BASE_SANITY > 0) ? 1 : -1];

#define GINTC_CFG(n)		(GINTC_BASE + 0x10u + 4u * (n))	/* n = 0..7 */
#define GINTC_STATE(n)		(GINTC_BASE + 0x100u + 4u * (n))	/* n = 0..6 */
#define GINTC_MAX_GIC_ID	255u	/* 8 config regs x 32 bits */

/* CLIC inputs that carry GINTC-forwarded GIC interrupts (manual 12-2). */
#define GINTC_CLIC_FIRST	54
#define GINTC_CLIC_LAST		77

static volatile unsigned int gintc_hits[80];
static unsigned int gintc_armed_mask;		/* CLIC inputs armed by us */
static u32 gintc_cfg_saved[8];
static unsigned int gintc_cfg_touched;		/* bitmask of regs we RMW'd */

static void __attribute__((interrupt("machine"))) gintc_isr(void)
{
	u32 mcause;
	unsigned int irq;

	__asm__ __volatile__("csrr %0, mcause" : "=r"(mcause));
	irq = mcause & 0xFFFu;
	if (irq < 80)
		gintc_hits[irq]++;
}

/* Listen on every GINTC group line for `tenth_s` tenths of a second,
 * keeping the mailbox and timer serviced (bl31 has no RPC timeout). */
static void gintc_listen_window(unsigned int tenth_s)
{
	u32 t0 = timer_ticks();

	while (timer_ticks() - t0 < tenth_s) {
		msgbox_poll_rx();
		timer_poll();
	}
}

static void gintc_arm_lines(void)
{
	unsigned int i;

	for (i = GINTC_CLIC_FIRST; i <= GINTC_CLIC_LAST; i++) {
		gintc_hits[i] = 0;
		clic_set_handler(i, gintc_isr);
		clic_enable(i, 0);
		gintc_armed_mask |= 1u << i;
	}
}

static void gintc_disarm_lines(void)
{
	unsigned int i;

	for (i = GINTC_CLIC_FIRST; i <= GINTC_CLIC_LAST; i++)
		if (gintc_armed_mask & (1u << i)) {
			writeb(0, CLIC_INTIE(i));
			gintc_armed_mask &= ~(1u << i);
		}
}

static void gintc_report_lines(void)
{
	unsigned int i, any = 0;

	uart_puts("[gintc] CLIC54-77 hits:");
	for (i = GINTC_CLIC_FIRST; i <= GINTC_CLIC_LAST; i++)
		if (gintc_hits[i]) {
			uart_puts(" in");
			uart_put_dec(i);
			uart_putc('=');
			uart_put_dec(gintc_hits[i]);
			any = 1;
		}
	if (!any)
		uart_puts(" none");
	uart_puts("\n");
}

/* 'M': read-only. Sample SYS_INT_STATE0..6 for 3 s and report bits that
 * were seen set -- which GIC ids are live right now, no writes anywhere. */
void gintc_monitor(void)
{
	u32 seen[7];
	u32 t0;
	unsigned int n, b;

	for (n = 0; n < 7; n++)
		seen[n] = 0;
	uart_puts("[gintc] SYS_INT_STATE monitor 3 s (read-only)\n");
	t0 = timer_ticks();
	while (timer_ticks() - t0 < 30) {
		msgbox_poll_rx();
		timer_poll();
		for (n = 0; n < 7; n++)
			seen[n] |= readl(GINTC_STATE(n));
	}
	for (n = 0; n < 7; n++) {
		if (!seen[n])
			continue;
		for (b = 0; b < 32; b++)
			if (seen[n] & (1u << b)) {
				uart_puts("[gintc] state gic");
				uart_put_dec(32 * n + b);
				uart_puts(" active (REG");
				uart_put_dec(n);
				uart_puts(" bit");
				uart_put_dec(b);
				uart_puts(")\n");
			}
	}
	uart_puts("[gintc] monitor done\n");
}

/* Forward one GIC id for 3 s, count on all 24 group lines, restore. */
static void gintc_try_forward(unsigned int gic_id)
{
	unsigned int reg = gic_id / 32u;
	unsigned int bit = gic_id % 32u;
	u32 orig;

	if (gic_id > GINTC_MAX_GIC_ID || reg > 7) {
		uart_puts("[gintc] gic id out of range\n");
		return;
	}
	orig = readl(GINTC_CFG(reg));
	uart_puts("[gintc] forward gic");
	uart_put_dec(gic_id);
	uart_puts(": REG");
	uart_put_dec(reg);
	uart_puts(" bit");
	uart_put_dec(bit);
	uart_puts(" 0->1 for 3 s (was 0x");
	uart_put_hex(orig);
	uart_puts(")\n");

	gintc_cfg_saved[reg] = orig;
	gintc_cfg_touched |= 1u << reg;
	writel(orig | (1u << bit), GINTC_CFG(reg));

	gintc_arm_lines();
	gintc_listen_window(30);
	gintc_report_lines();
	gintc_disarm_lines();

	writel(orig, GINTC_CFG(reg));
	gintc_cfg_touched &= ~(1u << reg);
	uart_puts("[gintc] REG restored\n");
}

void gintc_sweep(void)		/* 'G': GPADC 70 */
{
	gintc_try_forward(70);
}

void gintc_sweep_timer(void)	/* 'H': timer@3009000 GIC 121 */
{
	gintc_try_forward(121);
}

void gintc_sweep_lradc(void)	/* 'L': LRADC 69 */
{
	gintc_try_forward(69);
}

/* 'C': pure listen -- are any group lines live with the shipped config? */
void gintc_listen_only(void)
{
	uart_puts("[gintc] listening 3 s on CLIC54-77, no GINTC writes\n");
	gintc_arm_lines();
	gintc_listen_window(30);
	gintc_report_lines();
	gintc_disarm_lines();
}

void gintc_off(void)
{
	unsigned int n;

	gintc_disarm_lines();
	for (n = 0; n < 8; n++)
		if (gintc_cfg_touched & (1u << n)) {
			writel(gintc_cfg_saved[n], GINTC_CFG(n));
			gintc_cfg_touched &= ~(1u << n);
		}
	uart_puts("[gintc] disarmed, config regs restored\n");
}

/* 'I': counters for lines that fired since last report. */
void gintc_report(void)
{
	gintc_report_lines();
}
