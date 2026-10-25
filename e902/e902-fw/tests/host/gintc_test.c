/*
 * Host-side controller test for src/gintc.c (Codex review C1-C3).
 *
 * Builds the REAL src/gintc.c against a mock of the two register blocks it
 * touches, modelling clic.c byte-for-byte:
 *
 *   - the CLIC per-line registers INTIP/INTIE/INTATTR/INTCTL for every
 *     line 0..255 (byte-wide, 4*i stride),
 *   - E902_WAKEUP_MASK0/1_REG (wakeup bits, RMW'd one bit at a time),
 *   - the GINTC CONFIG (0x02056010..2C) and SYS_INT_STATE (0x100+) words,
 *   - the vector table via mock clic_set_handler/clic_get_handler.
 *
 * The mock delivery model plays "hardware": a level-asserted source calls
 * the vector handler whenever the line's INTIE reads 1 -- exactly how the
 * CLIC gates delivery. With a permanently asserted source the ISR must
 * mask its own line so the control loop keeps making progress.
 *
 * Covers:
 *   C1  every line 54..77 armed and restored (both ends + all between) --
 *       under -fsanitize=undefined, so a 1u<<54-class shift aborts
 *   C2  full controller restore (IE/ATTR/CTL/IP, wakeup bit, vector),
 *       unrelated MASK1 bits and pre-enabled lines untouched, repeated
 *       arm/off cycles, GINTC config regs restored after a sweep
 *   C3   permanently asserted source: bounded hit count, line masked by
 *       the ISR before returning, window completes (mailbox polled every
 *       iteration)
 *
 *   make gtest   (also run by make hosttest)
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fw.h"	/* build/gtest/a733.h (mock shim) is force-included first */

/* ------------------------------------------------------------------ */
/* mock controller state                                               */
/* ------------------------------------------------------------------ */

#define GINTC_BASE_M		0x02056000u
#define GINTC_CFG_M(n)		(GINTC_BASE_M + 0x10u + 4u * (n))
#define GINTC_STATE_M(n)	(GINTC_BASE_M + 0x100u + 4u * (n))
#define MASK0_ADDR		(0x07032000u + 0x64)
#define MASK1_ADDR		(0x07032000u + 0x68)
#define CLIC_BYTES		(0x1000u + 4u * 256u)	/* lines 0..255 */

static u8 fake_clic[CLIC_BYTES];	/* INTIP/IE/ATTR/CTL per line */
static u32 fake_mask0, fake_mask1;
static u32 fake_gintc_cfg[8], fake_gintc_state[7];
static void (*fake_vector[256])(void);
static int asserted_line[256];		/* persistently level-asserted */
static int one_shot[256];		/* single pulse, then deasserted */
extern u32 gintc_test_mcause;

/* write observation (for read-only checks) */
static unsigned int gintc_cfg_writes, gintc_state_writes, clic_writes;
static unsigned int cfg2_bit6_ever_set;
static unsigned int mailbox_polls, timer_poll_count;
static int isr_masked_before_return;

u8 mock_readb(unsigned long a)
{
	if (a >= 0xE0800000ul + 0x1000 && a < 0xE0800000ul + CLIC_BYTES)
		return fake_clic[a - 0xE0800000ul];
	return 0;
}

void mock_writeb(u8 v, unsigned long a)
{
	if (a >= 0xE0800000ul + 0x1000 && a < 0xE0800000ul + CLIC_BYTES) {
		clic_writes++;
		fake_clic[a - 0xE0800000ul] = v;
	}
}

u32 mock_readl(unsigned long a)
{
	if (a >= GINTC_CFG_M(0) && a <= GINTC_CFG_M(7))
		return fake_gintc_cfg[(a - GINTC_CFG_M(0)) / 4];
	if (a >= GINTC_STATE_M(0) && a <= GINTC_STATE_M(6))
		return fake_gintc_state[(a - GINTC_STATE_M(0)) / 4];
	if (a == MASK0_ADDR) return fake_mask0;
	if (a == MASK1_ADDR) return fake_mask1;
	return 0;
}

void mock_writel(u32 v, unsigned long a)
{
	if (a >= GINTC_CFG_M(0) && a <= GINTC_CFG_M(7)) {
		gintc_cfg_writes++;
		if ((a - GINTC_CFG_M(0)) / 4 == 2 && (v & (1u << 6)))
			cfg2_bit6_ever_set = 1;
		fake_gintc_cfg[(a - GINTC_CFG_M(0)) / 4] = v;
	} else if (a >= GINTC_STATE_M(0) && a <= GINTC_STATE_M(6)) {
		gintc_state_writes++;
	} else if (a == MASK0_ADDR) {
		fake_mask0 = v;
	} else if (a == MASK1_ADDR) {
		fake_mask1 = v;
	}
}

/* clic.c semantics, byte for byte (see src/clic.c) */
static void wakeup_mask_mock(unsigned int irq, int on)
{
	if (irq >= 16 && irq <= 47) {
		u32 bit = 1u << (irq - 16);
		fake_mask0 = on ? (fake_mask0 | bit) : (fake_mask0 & ~bit);
	} else if (irq >= 48 && irq <= 79) {
		u32 bit = 1u << (irq - 48);
		fake_mask1 = on ? (fake_mask1 | bit) : (fake_mask1 & ~bit);
	}
}

void clic_set_handler(unsigned int irq, void (*fn)(void))
{
	fake_vector[irq] = fn;
}

void (*clic_get_handler(unsigned int irq))(void)
{
	return fake_vector[irq];
}

void clic_enable(unsigned int irq, int edge_triggered)
{
	u8 attr = CLIC_INTATTR_VECTORED;

	if (edge_triggered)
		attr |= CLIC_INTATTR_TRIG_EDGE;
	mock_writeb(attr, CLIC_INTATTR(irq));
	mock_writeb(0x80, CLIC_INTCTL(irq));
	mock_writeb(0, CLIC_INTIP(irq));
	wakeup_mask_mock(irq, 1);
	mock_writeb(1, CLIC_INTIE(irq));
}

void clic_disable(unsigned int irq)
{
	mock_writeb(0, CLIC_INTIE(irq));
	wakeup_mask_mock(irq, 0);
}

/* hardware delivery: a level source re-fires while its line is enabled
 * (the CLIC gates delivery on INTIE); a one-shot fires exactly once */
static void deliver_asserted(void)
{
	unsigned int line;

	for (line = 0; line < 256; line++) {
		if ((!asserted_line[line] && !one_shot[line]) || !fake_vector[line])
			continue;
		if (!mock_readb(CLIC_INTIE(line)))
			continue;
		gintc_test_mcause = line;
		fake_vector[line]();
		if (one_shot[line])
			one_shot[line] = 0;
		/* C3: the ISR must have masked its own line before returning */
		if (!isr_masked_before_return && mock_readb(CLIC_INTIE(line)) == 0)
			isr_masked_before_return = 1;
	}
}

/* ------------------------------------------------------------------ */
/* stubs for what gintc.c links against                                */
/* ------------------------------------------------------------------ */

static char cap[8192];
static unsigned int cap_n;

static void cap_str(const char *s) { while (*s && cap_n < sizeof(cap) - 1) cap[cap_n++] = *s++; }
static void cap_dec(unsigned int v)
{
	char b[12]; unsigned int i = 0;
	do { b[i++] = '0' + v % 10; v /= 10; } while (v);
	while (i) cap[cap_n++] = b[--i];
}
void uart_puts(const char *s) { cap_str(s); }
void uart_putc(char c) { if (cap_n < sizeof(cap) - 1) cap[cap_n++] = c; }
void uart_put_hex(u32 v)
{
	char b[9]; unsigned int i;
	for (i = 0; i < 8; i++) { u32 d = v & 0xF; b[i] = d < 10 ? '0' + d : 'a' + d - 10; v >>= 4; }
	while (i) cap[cap_n++] = b[--i];
}
void uart_put_dec(unsigned int v) { cap_dec(v); }

static unsigned int fake_ticks;
unsigned int timer_ticks(void) { return fake_ticks; }
void timer_poll(void) { fake_ticks++; timer_poll_count++; }
unsigned int msgbox_poll_rx(void) { mailbox_polls++; deliver_asserted(); return 0; }

/* ------------------------------------------------------------------ */
/* helpers                                                             */
/* ------------------------------------------------------------------ */

static int failures;

#define CHECK(cond, ...) do { \
	if (!(cond)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); \
		printf(__VA_ARGS__); printf("\n"); } } while (0)

#define PREG(line)	{ mock_readb(CLIC_INTIP(line)), mock_readb(CLIC_INTIE(line)), \
			  mock_readb(CLIC_INTATTR(line)), mock_readb(CLIC_INTCTL(line)), \
			  fake_vector[line], \
			  ((line) >= 48 && (line) <= 79) ? ((fake_mask1 >> ((line) - 48)) & 1u) : 0u }

struct snap { u8 ip, ie, attr, ctl; void *vec; unsigned int wake; };

/* full picture of every line 0..255 plus both mask registers */
struct full {
	struct snap l[256];
	u32 m0, m1;
	u32 cfg[8];
};

static void take_full(struct full *f)
{
	unsigned int line;

	for (line = 0; line < 256; line++)
		f->l[line] = (struct snap)PREG(line);
	f->m0 = fake_mask0;
	f->m1 = fake_mask1;
	memcpy(f->cfg, fake_gintc_cfg, sizeof(f->cfg));
}

static void check_full(const struct full *before, const char *what)
{
	unsigned int line;

	for (line = 0; line < 256; line++) {
		struct snap a = before->l[line], b = (struct snap)PREG(line);
		CHECK(a.ie == b.ie && a.attr == b.attr && a.ctl == b.ctl &&
		      a.ip == b.ip && a.vec == b.vec && a.wake == b.wake,
		      "%s: line %u changed (ie %u->%u attr %u->%u ctl %u->%u "
		      "ip %u->%u wake %u->%u vec %p->%p)",
		      what, line, a.ie, b.ie, a.attr, b.attr, a.ctl, b.ctl,
		      a.ip, b.ip, a.wake, b.wake, a.vec, b.vec);
	}
	CHECK(before->m0 == fake_mask0, "%s: MASK0 %#x->%#x", what, before->m0, fake_mask0);
	CHECK(before->m1 == fake_mask1, "%s: MASK1 %#x->%#x (RMW leaked?)", what, before->m1, fake_mask1);
	for (line = 0; line < 8; line++)
		CHECK(before->cfg[line] == fake_gintc_cfg[line], "%s: GINTC REG%u %#x->%#x",
		      what, line, before->cfg[line], fake_gintc_cfg[line]);
}

static void reset_controller(void)
{
	unsigned int line;

	memset(fake_clic, 0, sizeof(fake_clic));
	memset(fake_vector, 0, sizeof(fake_vector));
	memset(asserted_line, 0, sizeof(asserted_line));
	memset(one_shot, 0, sizeof(one_shot));
	memset(fake_gintc_cfg, 0, sizeof(fake_gintc_cfg));
	memset(fake_gintc_state, 0, sizeof(fake_gintc_state));
	/* unrelated bits set in both mask registers: a sloppy RMW of our
	 * wakeup bits must not disturb them */
	fake_mask0 = 0xA5A50000u;
	fake_mask1 = 0x5A5A0000u;
	for (line = 0; line < 256; line++)
		fake_vector[line] = (void *)(unsigned long)(0x1000 + line); /* distinct defaults */
	fake_ticks = 0;
	cap_n = 0; cap[0] = 0;
	gintc_cfg_writes = gintc_state_writes = clic_writes = 0;
	cfg2_bit6_ever_set = mailbox_polls = timer_poll_count = 0;
	isr_masked_before_return = 0;
}

/* paint distinctive pre-existing state over the experiment range so a
 * restore bug cannot hide behind all-zero initial values */
static void paint_lines(void)
{
	unsigned int line;

	for (line = 54; line <= 77; line++) {
		mock_writeb(0, CLIC_INTIE(line));			/* disabled... */
		mock_writeb((u8)(0x40 + line), CLIC_INTATTR(line));
		mock_writeb((u8)(0x80 + line), CLIC_INTCTL(line));
		mock_writeb(line == 55 || line == 76, CLIC_INTIP(line));
		wakeup_mask_mock(line, line & 1);			/* odd lines wake */
	}
	/* ...except line 60, which someone else already owns */
	mock_writeb(1, CLIC_INTIE(60));
	mock_writeb(0x7A, CLIC_INTATTR(60));
	mock_writeb(0x7B, CLIC_INTCTL(60));
	clic_set_handler(60, (void *)(unsigned long)0xDEAD0000u);
	wakeup_mask_mock(60, 1);
}

/* ------------------------------------------------------------------ */
/* tests                                                               */
/* ------------------------------------------------------------------ */

/* C1+C2: all 24 lines (both ends included) armed and byte-identically
 * restored afterwards; pre-enabled line 60 untouched; run 3x to catch
 * state that leaks between cycles. */
static void test_arm_restore_all_lines(void)
{
	struct full before;
	unsigned int round;

	for (round = 0; round < 3; round++) {
		reset_controller();
		paint_lines();
		one_shot[54] = 1;			/* one pulse per end line */
		one_shot[77] = 1;
		take_full(&before);
		memset(cap, 0, sizeof(cap)); cap_n = 0;
		gintc_listen_only();		/* 'C' */
		cap[cap_n] = 0;
		CHECK(strstr(cap, "in54=") != NULL, "round %u: line 54 (first) not counted", round);
		CHECK(strstr(cap, "in77=") != NULL, "round %u: line 77 (last) not counted", round);
		check_full(&before, "listen round");
	}
}

/* C2: the pre-enabled line really keeps its own handler and state all
 * through the experiment, and the code says so out loud. */
static void test_preenabled_untouched(void)
{
	struct full before;

	reset_controller();
	paint_lines();
	take_full(&before);
	memset(cap, 0, sizeof(cap)); cap_n = 0;
	gintc_listen_only();
	cap[cap_n] = 0;
	CHECK(strstr(cap, "pre-enabled") != NULL, "no note about skipped lines");
	check_full(&before, "pre-enabled");
	CHECK(fake_vector[60] == (void *)(unsigned long)0xDEAD0000u, "line 60 handler replaced");
}

/* C3: source on line 54 permanently asserted.
 *  - ISR must mask its line before returning (observed at delivery time)
 *  - the window still completes, the mailbox is polled every iteration
 *  - hits stay bounded (<= one per re-arm tick, not per spin) */
static void test_storm_bounded(void)
{
	struct full before;
	unsigned int hits;

	reset_controller();
	paint_lines();
	asserted_line[54] = 1;
	asserted_line[77] = 1;			/* both ends storming at once */
	take_full(&before);
	memset(cap, 0, sizeof(cap)); cap_n = 0;
	gintc_listen_only();			/* returns == control loop survived */
	cap[cap_n] = 0;
	CHECK(isr_masked_before_return, "ISR returned without masking its line");
	CHECK(mailbox_polls >= 25, "mailbox starved: %u polls in 30 ticks", mailbox_polls);
	hits = 0;
	{
		const char *p = strstr(cap, "in54=");

		if (p)
			hits = (unsigned int)strtoul(p + 5, NULL, 10);
	}
	CHECK(hits >= 25 && hits <= 31, "line 54 hits %u not tick-bounded (25..31)", hits);
	CHECK(timer_poll_count >= 25, "timer starved: %u polls", timer_poll_count);
	check_full(&before, "storm");
}

/* C2: a 'G' sweep RMWs exactly one GINTC config bit and puts it back;
 * nothing ever writes SYS_INT_STATE. */
static void test_sweep_config_restore(void)
{
	struct full before;
	unsigned int n;

	reset_controller();
	paint_lines();
	for (n = 0; n < 8; n++)
		fake_gintc_cfg[n] = 0x12340000u + n;	/* non-zero originals */
	asserted_line[61] = 1;			/* something arrives once routed */
	take_full(&before);
	memset(cap, 0, sizeof(cap)); cap_n = 0;
	gintc_sweep();				/* 'G': GIC 70 = REG2 bit6 */
	cap[cap_n] = 0;
	CHECK(cfg2_bit6_ever_set, "REG2 bit6 never forwarded during sweep");
	CHECK(gintc_state_writes == 0, "%u writes into SYS_INT_STATE", gintc_state_writes);
	CHECK(fake_gintc_cfg[2] == 0x12340002u, "REG2 not restored: %#x", fake_gintc_cfg[2]);
	check_full(&before, "sweep");
}

/* 'M' monitor: strictly read-only on both blocks. */
static void test_monitor_readonly(void)
{
	struct full before;

	reset_controller();
	fake_gintc_state[2] = 1u << 6;		/* gic 70 active */
	take_full(&before);
	memset(cap, 0, sizeof(cap)); cap_n = 0;
	gintc_monitor();
	cap[cap_n] = 0;
	CHECK(strstr(cap, "state gic70") != NULL, "monitor missed gic70");
	CHECK(gintc_cfg_writes == 0, "monitor wrote %u config words", gintc_cfg_writes);
	CHECK(gintc_state_writes == 0, "monitor wrote %u state words", gintc_state_writes);
	CHECK(clic_writes == 0, "monitor wrote %u CLIC bytes", clic_writes);
	check_full(&before, "monitor");
}

/* 'g' after a partial experiment must be a full restore too. */
static void test_off_restores(void)
{
	struct full before;

	reset_controller();
	paint_lines();
	fake_gintc_cfg[2] = 0x12340002u;
	asserted_line[63] = 1;
	take_full(&before);
	gintc_listen_only();
	gintc_off();
	check_full(&before, "off");
}

int main(void)
{
	test_arm_restore_all_lines();
	test_preenabled_untouched();
	test_storm_bounded();
	test_sweep_config_restore();
	test_monitor_readonly();
	test_off_restores();
	if (failures) {
		printf("gintc_test: %u FAILURES\n", failures);
		return 1;
	}
	printf("gintc_test: all controller checks passed\n");
	return 0;
}
