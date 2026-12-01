/*
 * drdy-ring.c -- Linux-side reader/selftest for the SCP DRDY timestamp ring.
 *
 * Build on the board:   gcc -O2 -Wall -o drdy-ring drdy-ring.c
 * Run as root (needs /dev/mem):
 *   ./drdy-ring find              locate the ring in SRAM A2, print header
 *   ./drdy-ring dump [N]          print the last N recorded timestamps
 *   ./drdy-ring selftest [count] [pin]   verify end-to-end latency
 *
 * Purpose: the E902 SCP firmware (patch
 * e902/vendor-scp/patches/0005-drdy-timestamp-service.patch) watches one
 * PL pin and, on every rising edge, stores the shared 24 MHz counter
 * (0x08010000, the same one the standby code reads) into a small ring in
 * its own .bss inside SRAM A2. This tool finds that ring through /dev/mem,
 * dumps it, and self-tests the whole path by toggling the pin's pull
 * register: pull-down, wait, pull-up = one clean rising edge with no
 * external wiring involved.
 *
 * Wiring: NONE needed for find/dump/selftest (the pin floats and the pull
 * resistor drives it). Real use: BMI088 INT1/DRDY output -> 40-pin header
 * pin 28 = PL4 (pin 27 = PL5 is the spare; the SCP side default is PL4).
 *
 * Risks: /dev/mem access only -- reads of SRAM A2 and the counter, plus
 * read-modify-write of ONLY this pin's 2 pull bits in R_PIO. It never
 * writes the ring or the SCP image and never stops or resets the SCP.
 *
 * Address notes:
 *   SRAM A2 as the ARM core sees it: phys 0x00040000..0x00073fff, and an
 *   E902 address X maps to ARM phys 0x00040000 + (X - 0x40000000).
 *   R_PIO (PL controller): 0x07025000.
 *   Counter: 0x08010000 low word, +4 high word, 24 MHz -> 1 us = 24 counts.
 *
 * Pull register: the vendor header (arisc
 * arch/riscv/plat-sun60iw2p1/inc/platform_regs.h:358) defines
 *   PIN_REG_PULL(n, i) = R_PIO + (n - 1) * 0x30 + ((i) >> 4) * 4 + 0x24
 * where n is the pin GROUP number, NOT a zero-based bank index: bank L is
 * PIN_GRP_PL = 1 (include/driver/pin.h:27), so banks are counted L=1, M=2
 * and bank L gets a group offset of (1-1)*0x30 = 0. The (i>>4) term only
 * picks a second word for pins >= 16 (the PM bank). Hence the pull word
 * for PL0..PL15 is R_PIO + 0x24 = 0x07025024, two bits per pin at
 * (pin % 16) * 2: 00 = float, 01 = pull-up, 10 = pull-down.
 */

#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/mman.h>

#define SRAM_A2_ARM_BASE	0x00040000u
#define SRAM_A2_SIZE		0x34000u	/* .. 0x00073fff */
#define E902_TO_ARM(x)		(SRAM_A2_ARM_BASE + ((uint32_t)(x) - 0x40000000u))

#define R_PIO_BASE		0x07025000u
#define R_PIO_MAP_SIZE		0x1000u
/* PIN_REG_PULL(1, i) for bank L, pins 0..15 (see comment above) */
#define PL_PULL_REG_OFF		0x24u
#define PL_EINT_CTL_OFF		0x210u	/* bank L eint enable (SCP: PIN_REG_INT_CTL) */
#define PL_PULL_UP		0x1u
#define PL_PULL_DOWN		0x2u

#define TS_STAT_BASE		0x08010000u	/* +0 lo, +4 hi, 24 MHz */
#define TS_COUNTS_PER_US	24u

/* ring layout -- must match ar100s/driver/drdy/drdy.c */
#define DRDY_RING_MAGIC		0x53595244u	/* 'DRYS' */
#define DRDY_RING_VERSION	1u
#define DRDY_RING_ENTRIES	256u
#define DRDY_HDR_WORDS		8u

#define DRDY_ST_INITED		(1u << 0)
#define DRDY_ST_CNT_RUN		(1u << 1)
#define DRDY_ST_SUSPENDED	(1u << 2)
#define DRDY_ST_ARMED		(1u << 3)	/* armed before the last standby */

struct drdy_header {
	uint32_t magic;
	uint32_t version;
	uint32_t self_addr;	/* E902 address of the header itself */
	uint32_t n_entries;
	uint32_t widx;		/* total edges recorded, unwrapped */
	uint32_t overflow;	/* always 0 on the writer side */
	uint32_t status;
	uint32_t resume_cnt;
};

static volatile uint32_t *reg_ts_lo;
static volatile uint32_t *reg_ts_hi;
static volatile uint32_t *reg_pl_pull;
static volatile uint32_t *reg_pl_eint_ctl;

static void die(const char *msg)
{
	perror(msg);
	exit(1);
}

static void *map_phys(uintptr_t base, size_t len, int prot)
{
	void *p;
	int fd;

	fd = open("/dev/mem", O_RDWR | O_SYNC);
	if (fd < 0)
		die("open /dev/mem");
	p = mmap(NULL, len, prot, MAP_SHARED, fd, (off_t)base);
	if (p == MAP_FAILED)
		die("mmap");
	close(fd);
	return p;
}

static uint32_t rd32(volatile uint32_t *r)
{
	return *r;
}

static void wr32(volatile uint32_t *r, uint32_t v)
{
	*r = v;
}

/* tear-free 64-bit read of the 24 MHz counter: lo, hi, re-read lo,
 * retry when lo wrapped between the reads */
static uint64_t read_counter(void)
{
	uint32_t lo, hi, lo2;
	int tries;

	lo = rd32(reg_ts_lo);
	for (tries = 0; tries < 4; tries++) {
		hi = rd32(reg_ts_hi);
		lo2 = rd32(reg_ts_lo);
		if (lo2 >= lo)
			break;
		lo = lo2;
	}
	return ((uint64_t)hi << 32) | lo;
}

/* ---- PL pull register: touch only the pin's 2 bits ---- */

static uint32_t pl_pull_get(int pin)
{
	return (rd32(reg_pl_pull) >> ((pin & 0xf) * 2)) & 0x3;
}

static void pl_pull_set(int pin, uint32_t val)
{
	uint32_t v = rd32(reg_pl_pull);

	v &= ~(0x3u << ((pin & 0xf) * 2));
	v |= (val & 0x3u) << ((pin & 0xf) * 2);
	wr32(reg_pl_pull, v);
}

/*
 * Arming: the SCP muxes the pin to eint and installs its ISR at boot but
 * leaves the pin's PL_EINT_CTL bit clear (it runs before Linux has enabled
 * the timestamp counter). Setting the bit here starts timestamping. The
 * word is shared with Linux's own PL eints (fusb302 PL9): touch our bit only.
 */
static int pl_eint_armed(int pin)
{
	return (rd32(reg_pl_eint_ctl) >> (pin & 0xf)) & 1;
}

static void pl_eint_arm(int pin, int on)
{
	uint32_t v = rd32(reg_pl_eint_ctl);

	if (on)
		v |= 1u << (pin & 0xf);
	else
		v &= ~(1u << (pin & 0xf));
	wr32(reg_pl_eint_ctl, v);
}

static int counter_running(void)
{
	uint64_t a = read_counter();

	usleep(1000);
	return read_counter() != a;
}

/* ---- ring ---- */

static void map_counter(void)
{
	volatile uint8_t *p = map_phys(TS_STAT_BASE, 0x1000, PROT_READ);

	reg_ts_lo = (volatile uint32_t *)(p + 0);
	reg_ts_hi = (volatile uint32_t *)(p + 4);
}

static void map_rpio(void)
{
	volatile uint8_t *p = map_phys(R_PIO_BASE, R_PIO_MAP_SIZE,
				       PROT_READ | PROT_WRITE);

	reg_pl_pull = (volatile uint32_t *)(p + PL_PULL_REG_OFF);
	reg_pl_eint_ctl = (volatile uint32_t *)(p + PL_EINT_CTL_OFF);
}

/* scan SRAM A2 at 64-byte steps for a plausible ring header; the ring is
 * a 64-byte-aligned .bss object whose self_addr must map back to the very
 * ARM address we found it at */
static volatile struct drdy_header *find_ring(void)
{
	volatile uint8_t *sram = map_phys(SRAM_A2_ARM_BASE, SRAM_A2_SIZE,
					  PROT_READ);
	uint32_t off;

	for (off = 0; off + sizeof(struct drdy_header) <= SRAM_A2_SIZE;
	     off += 64) {
		volatile struct drdy_header *h =
			(volatile struct drdy_header *)(sram + off);
		volatile uint32_t *w = (volatile uint32_t *)h;
		uint32_t magic, version, self_addr, n_entries;
		int i, plausible = 1;

		magic = w[0];
		version = w[1];
		self_addr = w[2];
		n_entries = w[3];
		if (magic != DRDY_RING_MAGIC || version != DRDY_RING_VERSION ||
		    n_entries != DRDY_RING_ENTRIES ||
		    E902_TO_ARM(self_addr) != SRAM_A2_ARM_BASE + off)
			continue;

		/* header words beyond magic/version must look sane too */
		for (i = 5; i < (int)DRDY_HDR_WORDS; i++) {
			if (w[i] > 0xfffffu) {
				plausible = 0;
				break;
			}
		}
		if (!plausible)
			continue;

		return h;
	}
	return NULL;
}

static const char *status_str(uint32_t st)
{
	static char buf[80];

	snprintf(buf, sizeof(buf), "%s%s%s%s%s", st & DRDY_ST_INITED ? "inited " : "",
		 st & DRDY_ST_CNT_RUN ? "cnt-running " : "",
		 st & DRDY_ST_SUSPENDED ? "SUSPENDED " : "",
		 st & DRDY_ST_ARMED ? "armed-before-standby " : "",
		 st == 0 ? "(none set)" : "");
	return buf;
}

static void print_header(volatile struct drdy_header *h, uint32_t arm_addr)
{
	printf("ring at ARM phys 0x%08x (E902 0x%08x)\n", arm_addr,
	       h->self_addr);
	printf("  magic 0x%08x version %u entries %u\n", h->magic, h->version,
	       h->n_entries);
	printf("  widx %u (%u in ring, lost %u) overflow %u resume_cnt %u\n",
	       h->widx, h->widx < h->n_entries ? h->widx : h->n_entries,
	       h->widx - (h->widx < h->n_entries ? h->widx : h->n_entries),
	       h->overflow, h->resume_cnt);
	printf("  status 0x%x: %s\n", h->status, status_str(h->status));
}

static int cmd_find(void)
{
	volatile struct drdy_header *h = find_ring();

	if (!h) {
		fprintf(stderr, "no ring found in SRAM A2 "
			"(is the drdy SCP running?)\n");
		return 1;
	}
	print_header(h, E902_TO_ARM(h->self_addr));
	return 0;
}

static int cmd_dump(int n)
{
	volatile struct drdy_header *h = find_ring();
	uint32_t widx, first, count, k;

	if (!h) {
		fprintf(stderr, "no ring found\n");
		return 1;
	}
	print_header(h, E902_TO_ARM(h->self_addr));

	widx = h->widx;
	count = widx < h->n_entries ? widx : h->n_entries;
	if (n < 0)
		n = 0;
	if ((uint32_t)n < count)
		count = (uint32_t)n;
	if (count == 0) {
		printf("no entries yet\n");
		return 0;
	}
	first = widx - count;

	printf("  seq            counter            us (counter/24)\n");
	for (k = first; k < widx; k++) {
		/* entries[] sits right after the 32-byte header; the object is
		 * 64-byte aligned so each u64 is 8-byte aligned and a single
		 * load on aarch64 is atomic -- and the SCP publishes widx only
		 * after the entry (fence), so a taken entry is complete */
		volatile uint64_t *e = (volatile uint64_t *)
			((volatile uint8_t *)h + sizeof(struct drdy_header));
		uint64_t c = e[k % h->n_entries];

		printf("  %-10u %18llu %18llu\n", k,
		       (unsigned long long)c,
		       (unsigned long long)(c / TS_COUNTS_PER_US));
	}
	return 0;
}

static void sleep_us(uint64_t us)
{
	struct timespec ts;

	ts.tv_sec = us / 1000000u;
	ts.tv_nsec = (long)(us % 1000000u) * 1000;
	nanosleep(&ts, NULL);
}

static int cmp_u64(const void *a, const void *b)
{
	uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;

	return x < y ? -1 : x > y ? 1 : 0;
}

static int cmd_selftest(int count, int pin)
{
	volatile struct drdy_header *h;
	uint64_t *delay_us;
	uint64_t t0, t1, t2, ts;
	uint32_t w0, widx, saved_pull;
	int i, ok = 0, missing = 0, out_win = 0, extra = 0, poll, was_armed;

	if (count <= 0) {
		fprintf(stderr, "count must be > 0\n");
		return 1;
	}
	delay_us = calloc((size_t)count, sizeof(uint64_t));
	if (!delay_us)
		die("calloc");

	h = find_ring();
	if (!h) {
		fprintf(stderr, "no ring found\n");
		return 1;
	}
	print_header(h, E902_TO_ARM(h->self_addr));
	if (!(h->status & DRDY_ST_INITED)) {
		fprintf(stderr, "ring not initialised by the SCP\n");
		return 1;
	}
	map_counter();
	map_rpio();
	if (!counter_running()) {
		fprintf(stderr, "24M counter at 0x08010000 is not running "
			"(amp_timestamp not probed?)\n");
		return 1;
	}
	was_armed = pl_eint_armed(pin);
	pl_eint_arm(pin, 1);

	saved_pull = pl_pull_get(pin);
	printf("selftest: %d iterations on PL%d (pull was %u), "
	       "expect one entry per pull-up\n\n", count, pin, saved_pull);

	for (i = 0; i < count; i++) {
		w0 = h->widx;
		t0 = read_counter();	/* sanity base before pull-down */
		pl_pull_set(pin, PL_PULL_DOWN);
		sleep_us(2000);
		t1 = read_counter();
		pl_pull_set(pin, PL_PULL_UP);

		for (poll = 0; poll < 250; poll++) {	/* 250 x 200us = 50ms */
			widx = h->widx;
			if (widx != w0)
				break;
			sleep_us(200);
		}
		t2 = read_counter();
		(void)t0;

		if (widx == w0) {
			missing++;
			printf("iter %3d: MISSING (no entry within 50 ms)\n", i);
			continue;
		}
		if (widx - w0 > 1)
			extra += (int)(widx - w0 - 1);

		{
			volatile uint64_t *e = (volatile uint64_t *)
				((volatile uint8_t *)h +
				 sizeof(struct drdy_header));

			ts = e[w0 % h->n_entries];
		}

		if (ts < t1 || ts > t2) {
			out_win++;
			printf("iter %3d: OUT OF WINDOW ts=%llu "
			       "(t1=%llu t2=%llu)\n", i,
			       (unsigned long long)ts,
			       (unsigned long long)t1,
			       (unsigned long long)t2);
			continue;
		}
		delay_us[ok++] = (ts - t1) / TS_COUNTS_PER_US;
		printf("iter %3d: delay %llu us (edge %llu counts after t1)\n",
		       i, (unsigned long long)delay_us[ok - 1],
		       (unsigned long long)(ts - t1));
	}

	pl_pull_set(pin, saved_pull);

	printf("\nsummary: %d ok, %d missing, %d out-of-window, %d extra\n",
	       ok, missing, out_win, extra);
	if (ok > 0) {
		qsort(delay_us, (size_t)ok, sizeof(uint64_t), cmp_u64);
		printf("delay us: min %llu median %llu max %llu\n",
		       (unsigned long long)delay_us[0],
		       (unsigned long long)delay_us[ok / 2],
		       (unsigned long long)delay_us[ok - 1]);
	}
	pl_eint_arm(pin, was_armed);
	free(delay_us);
	return (missing || out_win) ? 1 : 0;
}

static void usage(const char *p)
{
	fprintf(stderr,
		"usage: %s find\n"
		"       %s dump [N]            (default 16)\n"
		"       %s selftest [count] [pin]   (default 100 4)\n"
		"       %s arm|disarm [pin]    (default 4; start/stop timestamping)\n",
		p, p, p, p);
}

int main(int argc, char **argv)
{
	const char *cmd = argc > 1 ? argv[1] : "";

	if (!strcmp(cmd, "find"))
		return cmd_find();
	if (!strcmp(cmd, "dump"))
		return cmd_dump(argc > 2 ? atoi(argv[2]) : 16);
	if (!strcmp(cmd, "arm") || !strcmp(cmd, "disarm")) {
		int pin = argc > 2 ? atoi(argv[2]) : 4;

		map_counter();
		map_rpio();
		if (!strcmp(cmd, "arm") && !counter_running()) {
			fprintf(stderr, "24M counter not running, not arming\n");
			return 1;
		}
		pl_eint_arm(pin, !strcmp(cmd, "arm"));
		printf("PL%d eint %s (PL_EINT_CTL = 0x%08x)\n", pin,
		       pl_eint_armed(pin) ? "armed" : "disarmed",
		       rd32(reg_pl_eint_ctl));
		return 0;
	}
	if (!strcmp(cmd, "selftest"))
		return cmd_selftest(argc > 2 ? atoi(argv[2]) : 100,
				    argc > 3 ? atoi(argv[3]) : 4);
	usage(argv[0]);
	return 1;
}
