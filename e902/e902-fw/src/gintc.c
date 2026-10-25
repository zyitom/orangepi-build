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
 *     in the suspend path, but boot0, bl31 and u-boot contain *zero*
 *     references to 0x02055000 (CPUS_INTERRUPT_CTRL) or 0x02056000
 *     (RV_INTERRUPT_CTRL): the vendor never routes GIC interrupts to the
 *     E902, there is no enable sequence to copy.
 * => The manual register geometry below is the only documented basis:
 *    INTC_CONFIG_REG0..7  @ +0x10..0x2C, one bit per GIC id, 1 = forward
 *    SYS_INT_STATE0..6    @ +0x100.., live state of the forwarded inputs
 * and the forwarded IRQs arrive on the E902 CLIC inputs 54..77 (manual
 * Table 12-2 "GINTC 转发的 GIC 中断"), NOT on CLIC input == GIC id.
 *
 * Two register blocks are touched and both are fully restored:
 *   1. GINTC config regs (0x02056010..0x0205602C): single-bit RMW, saved
 *      value restored when the window ends ('g', or the sweep epilogue).
 *   2. The E902 CLIC lines 54..77 themselves (INTIE/INTATTR/INTCTL/INTIP,
 *      the E902 wakeup-mask bit in WAKEUP_MASK1, and the vector table
 *      entry): snapshot before arm, restore on disarm. Lines that are
 *      already enabled when an experiment starts are left completely
 *      alone.
 *
 * Forwarded sources are armed LEVEL-triggered and the GINTC cannot be
 * assumed to deassert them, so the ISR masks its own line before
 * returning (a plain counter ISR would re-enter forever and starve the
 * mailbox -- see default_isr in clic.c); the listen window re-arms
 * masked lines at most once per timer tick (10 Hz), bounding the worst
 * case to 24 short ISRs per 100 ms while keeping the mailbox polled.
 *
 * Experiment keys (need the board; this file only builds, never flashes):
 *   'M'  read-only SYS_INT_STATE monitor -- no GINTC writes at all
 *   'G'  forward GIC id 70 (GPADC; host: modprobe sunxi_gpadc = ~4 kHz
 *        storm), count arrivals on every CLIC input 54..77
 *   'H'  same for GIC id 121 (timer@3009000, ~70/s, always on)
 *   'L'  same for GIC id 69 (LRADC)
 *   'C'  arm CLIC 54..77 only (no GINTC writes): does anything arrive
 *        with the shipped all-zero config?
 *   'I'  per-input counters; 'g' disarm everything and restore both blocks.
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
#define GINTC_CLIC_N		(GINTC_CLIC_LAST - GINTC_CLIC_FIRST + 1u)

/* Bookkeeping is indexed by (line - GINTC_CLIC_FIRST), 0..23: shifting a
 * 1u by a raw CLIC line number (54..77) would be undefined behaviour. */
#define GINTC_LINE_BIT(line)	(1u << ((line) - GINTC_CLIC_FIRST))

/* Everything an experiment changes about one CLIC line, so disarm can put
 * it back byte for byte (INTIE is snapshotted too even though we only arm
 * lines that were disabled; wakeup-mask bits live in WAKEUP_MASK1 for
 * lines 48..79 and are restored with a single-bit RMW). */
struct gintc_line_saved {
	u8	ie;
	u8	attr;
	u8	ctl;
	u8	ip;
	u8	wake_bit;	/* WAKEUP_MASK1 bit, 0..29 */
	void	(*vec)(void);
};

static volatile unsigned int gintc_hits[80];
static unsigned int gintc_armed_mask;	/* GINTC_LINE_BIT(line) per line */
static struct gintc_line_saved gintc_saved[GINTC_CLIC_N];
static u32 gintc_cfg_saved[8];
static unsigned int gintc_cfg_touched;	/* bitmask of config regs we RMW'd */

/* Host build (tests/host/gintc_test.c): the ISR body is exercised by
 * driving gintc_test_mcause; on real hardware it reads mcause via csrr. */
#ifdef GINTC_HOST_TEST
u32 gintc_test_mcause;
#define GINTC_ISR_ATTR
#define read_cause()		(gintc_test_mcause)
#else
#define GINTC_ISR_ATTR		__attribute__((interrupt("machine")))
#define read_cause()		({ u32 v_; __asm__ __volatile__("csrr %0, mcause" : "=r"(v_)); v_; })
#endif

static void GINTC_ISR_ATTR gintc_isr(void)
{
	unsigned int irq = read_cause() & 0xFFFu;

	if (irq >= GINTC_CLIC_FIRST && irq <= GINTC_CLIC_LAST) {
		writeb(0, CLIC_INTIE(irq));	/* level source: mask before returning */
		gintc_hits[irq]++;
	}
}

static u32 gintc_wake1_get(unsigned int line)
{
	return readl(E902_WAKEUP_MASK1_REG) & (1u << (line - 48u));
}

static void gintc_wake1_set(unsigned int line, int on)
{
	u32 r = readl(E902_WAKEUP_MASK1_REG);
	u32 bit = 1u << (line - 48u);

	writel(on ? (r | bit) : (r & ~bit), E902_WAKEUP_MASK1_REG);
}

/* Arm every experiment line that is currently disabled. Already-enabled
 * lines are skipped untouched (we must not fight whoever owns them). */
static unsigned int gintc_arm_lines(void)
{
	unsigned int line, skipped = 0;

	for (line = GINTC_CLIC_FIRST; line <= GINTC_CLIC_LAST; line++) {
		unsigned int n = line - GINTC_CLIC_FIRST;

		if (gintc_armed_mask & GINTC_LINE_BIT(line))
			continue;
		if (readb(CLIC_INTIE(line))) {
			skipped++;
			continue;
		}
		gintc_saved[n].ie = readb(CLIC_INTIE(line));
		gintc_saved[n].attr = readb(CLIC_INTATTR(line));
		gintc_saved[n].ctl = readb(CLIC_INTCTL(line));
		gintc_saved[n].ip = readb(CLIC_INTIP(line));
		/* store 0/1, not the mask word: a u8 field would truncate
		 * bits >= 8 (lines 57+) and silently drop their wakeup */
		gintc_saved[n].wake_bit = gintc_wake1_get(line) != 0;
		gintc_saved[n].vec = clic_get_handler(line);
		gintc_hits[line] = 0;
		clic_set_handler(line, gintc_isr);
		clic_enable(line, 0);		/* level, like the GINTC source */
		gintc_armed_mask |= GINTC_LINE_BIT(line);
	}
	return skipped;
}

/* Bounded re-arm: the ISR masks a line on delivery, the window loop calls
 * this at most once per timer tick so a stuck level source can cost at
 * most GINTC_CLIC_N short ISRs per tick while the mailbox keeps flowing. */
static void gintc_rearm_masked(void)
{
	unsigned int line;

	for (line = GINTC_CLIC_FIRST; line <= GINTC_CLIC_LAST; line++)
		if ((gintc_armed_mask & GINTC_LINE_BIT(line)) &&
		    !readb(CLIC_INTIE(line)))
			clic_enable(line, 0);
}

static void gintc_disarm_lines(void)
{
	unsigned int line;

	for (line = GINTC_CLIC_FIRST; line <= GINTC_CLIC_LAST; line++) {
		unsigned int n = line - GINTC_CLIC_FIRST;

		if (!(gintc_armed_mask & GINTC_LINE_BIT(line)))
			continue;
		writeb(0, CLIC_INTIE(line));
		writeb(gintc_saved[n].attr, CLIC_INTATTR(line));
		writeb(gintc_saved[n].ctl, CLIC_INTCTL(line));
		writeb(gintc_saved[n].ip, CLIC_INTIP(line));
		gintc_wake1_set(line, gintc_saved[n].wake_bit != 0);
		clic_set_handler(line, gintc_saved[n].vec);
		writeb(gintc_saved[n].ie, CLIC_INTIE(line));
		gintc_armed_mask &= ~GINTC_LINE_BIT(line);
	}
}

/* Listen for `tenth_s` tenths of a second, keeping the mailbox and timer
 * serviced (bl31 has no RPC timeout) and re-arming masked lines per tick. */
static void gintc_listen_window(unsigned int tenth_s)
{
	u32 t0 = timer_ticks();
	u32 last_tick = t0;

	for (;;) {
		u32 now = timer_ticks();

		if (now - t0 >= tenth_s)
			break;
		if (now != last_tick) {
			last_tick = now;
			gintc_rearm_masked();
		}
		msgbox_poll_rx();
		timer_poll();
	}
}

static void gintc_report_lines(void)
{
	unsigned int line, any = 0;

	uart_puts("[gintc] CLIC54-77 hits:");
	for (line = GINTC_CLIC_FIRST; line <= GINTC_CLIC_LAST; line++)
		if (gintc_hits[line]) {
			uart_puts(" in");
			uart_put_dec(line);
			uart_putc('=');
			uart_put_dec(gintc_hits[line]);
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

	if (gintc_arm_lines())
		uart_puts("[gintc] note: some lines pre-enabled, left alone\n");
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
	if (gintc_arm_lines())
		uart_puts("[gintc] note: some lines pre-enabled, left alone\n");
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
