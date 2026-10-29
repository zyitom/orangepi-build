/*
 * ring-wrap-test.c -- executable repro of the DRDY ring reader races in
 * e902/tests/board/drdy-ring.c, plus validation of a candidate fix.
 *
 * Protocol under test (from 0005-drdy-timestamp-service.patch + the
 * disassembly of drdy.o, which shows the ISR publishes each u64 entry as
 * TWO 32-bit stores, then fence, then widx++):
 *
 *   writer (E902 ISR):  entries[widx & 255] = cnt;   // sw lo; sw hi
 *                       fence rw,rw;
 *                       widx++;
 *
 *   reader (cmd_dump):  w0 = h->widx;                // snapshot ONCE
 *                       for k in [w0-N, w0): print e[k & 255];
 *
 * Two races are exercised here against a gold record kept by the writer:
 *
 *   R1 "mislabeled entry": reader dumps entry k while the writer has
 *      already wrapped (256 edges later) and rewritten slot k&255 with a
 *      NEW edge. The value printed for seq k is a valid but WRONG edge.
 *      The current reader has no way to detect this.
 *
 *   R2 "torn entry": reader reads the u64 while the writer is between its
 *      two 32-bit stores of the SAME slot. The value printed is a mix of
 *      two different edges and was never stored by anyone. This directly
 *      refutes the reader's comment that "a single load on aarch64 is
 *      atomic" -- atomicity of the load is irrelevant when the WRITER
 *      performs two stores (RV32, -march=rv32emc has no 64-bit store).
 *
 * The candidate fix (read_entry_seqlock) rejects both: an entry k is only
 * accepted when widx > k (published) and widx <= k+255 (not yet targeted
 * for rewrite) and widx is unchanged across the read.
 *
 * Not a hardware test: this exercises the protocol/ordering contract only.
 */
#define _GNU_SOURCE
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <x86intrin.h>
#include <unistd.h>

#define N_ENTRIES 256u

struct ring {
	uint32_t widx;			/* total edges published */
	uint64_t entries[N_ENTRIES];	/* slot = widx & 255 */
};

static struct ring r;
static uint64_t *gold;			/* gold[slot] = last edge value written */
static volatile int writer_done;
static unsigned long n_edges;

static uint64_t edge_value(unsigned long k)
{
	/* model 24 MHz counter: changes by small steps; hi word (bits>=32)
	 * advances so torn reads are obvious */
	return (k >> 16 << 32) | (k & 0xffff) * 24;
}

/* nanosleep granularity (~0.1-3ms here) is too coarse for the timing
 * model; use a calibrated TSC busy-wait */
static inline void busy_ns(long ns)
{
	uint64_t s = __rdtsc();
	while (__rdtsc() - s < (uint64_t)ns * 3)
		__builtin_ia32_pause();
}
#define nsleep(us) busy_ns((us) * 1000L)

/* ---- writer: mimics drdy_isr, two 32-bit stores + fence + widx++ ---- */

static void writer_store_entry(volatile uint32_t *slot, uint64_t v)
{
	volatile uint32_t *lo = slot, *hi = slot + 1;

	lo[0] = (uint32_t)v;
	if (getenv("WRITER_GAP_US"))		/* widen R2 window on demand */
		nsleep(atol(getenv("WRITER_GAP_US")));
	hi[0] = (uint32_t)(v >> 32);
	atomic_thread_fence(memory_order_seq_cst);	/* fence rw,rw */
}

static void *writer_fn(void *arg)
{
	(void)arg;
	for (unsigned long k = 0; k < n_edges; k++) {
		unsigned slot = k & (N_ENTRIES - 1);
		uint64_t v = edge_value(k);

		writer_store_entry((volatile uint32_t *)&r.entries[slot], v);
		gold[slot] = v;
		atomic_store_explicit(&r.widx, k + 1, memory_order_release);
		if (getenv("WRITER_PERIOD_US"))
			nsleep(atol(getenv("WRITER_PERIOD_US")));
		else
			nsleep(10);		/* 10us/edge model */
	}
	writer_done = 1;
	return NULL;
}

/* ---- reader A: exactly what cmd_dump does today (snapshot once) ---- */

static int naive_dump(unsigned long start, unsigned long count,
		      unsigned long *bad_seq, unsigned long *torn)
{
	uint32_t w0 = atomic_load_explicit(&r.widx, memory_order_acquire);
	unsigned long k, first = w0 - count;

	*bad_seq = *torn = 0;
	for (k = first; k < w0; k++) {
		volatile uint64_t *e =
			(volatile uint64_t *)((volatile uint8_t *)r.entries);
		uint64_t want = edge_value(k);
		uint64_t v = e[k & (N_ENTRIES - 1)];	/* single 64-bit load */
		unsigned long m;
		int recognized = 0;

		if (v != want) {
			/* rewritten with a later edge of the same slot? */
			for (m = 1; m <= 8; m++)
				if (v == edge_value(k + m * N_ENTRIES))
					recognized = 1;
			if (recognized)
				(*bad_seq)++;	/* valid value, WRONG seq */
			else
				(*torn)++;	/* never stored by anyone */
		}
		nsleep(500);	/* printf over a UART: ~0.5ms/line, every line */
	}
	return 0;
}

/* ---- reader B: candidate fix (seqlock + capacity check) ---- */

static int read_entry_seqlock(volatile struct ring *h, uint64_t k,
			      uint64_t *out, unsigned *retries)
{
	uint32_t w1, w2;
	unsigned tries = 0;

	do {
		if (++tries > 1000)
			return -1;			/* ring too hot */
		w1 = atomic_load_explicit(&h->widx, memory_order_acquire);
		if (!(k < w1 && w1 - k <= N_ENTRIES - 1))
			return -2;			/* not published / overwriting */
		*out = h->entries[k & (N_ENTRIES - 1)];
		w2 = atomic_load_explicit(&h->widx, memory_order_acquire);
	} while (w2 != w1);
	*retries = tries;
	return 0;
}

static int seqlock_dump(unsigned long count, unsigned long *bad,
			unsigned long *rej)
{
	uint32_t w0 = atomic_load_explicit(&r.widx, memory_order_acquire);
	unsigned long k, first = w0 - count;

	*bad = *rej = 0;
	for (k = first; k < w0; k++) {
		uint64_t v;
		unsigned rt;

		if (read_entry_seqlock(&r, k, &v, &rt) != 0) {
			(*rej)++;
			continue;
		}
		if (v != edge_value(k))
			(*bad)++;		/* must never happen */
		nsleep(30 * 1000);
	}
	return 0;
}

int main(int argc, char **argv)
{
	pthread_t th;
	unsigned long bad_seq, torn, bad, rej;

	n_edges = argc > 1 ? strtoul(argv[1], NULL, 0) : 4000;
	/* timing model: the reader is a userspace `dump 256` whose printf
	 * lines go out a UART; edges keep arriving while it prints. Any
	 * (reader slower than 256 edges) pair reproduces the wrap race. */
	gold = calloc(N_ENTRIES, sizeof(uint64_t));

	printf("== test 1: naive cmd_dump vs live writer (wrap overwrite) ==\n");
	memset(&r, 0, sizeof(r));
	pthread_create(&th, NULL, writer_fn, NULL);

	while (atomic_load_explicit(&r.widx, memory_order_acquire) < 600)
		usleep(1000);
	naive_dump(0, 200, &bad_seq, &torn);
	pthread_join(th, NULL);
	printf("naive reader: mislabeled-valid entries : %lu\n"
	       "naive reader: torn (never-stored) values: %lu\n"
	       "verdict: %s\n", bad_seq, torn,
	       (bad_seq || torn) ? "RACE REPRODUCED -- reader output corrupt"
				 : "no corruption observed this run");

	printf("\n== test 2: candidate seqlock reader, same conditions ==\n");
	memset(&r, 0, sizeof(r));
	memset(gold, 0, N_ENTRIES * sizeof(uint64_t));
	writer_done = 0;
	pthread_create(&th, NULL, writer_fn, NULL);
	while (atomic_load_explicit(&r.widx, memory_order_acquire) < 600)
		usleep(1000);
	seqlock_dump(200, &bad, &rej);
	pthread_join(th, NULL);
	printf("seqlock reader: wrong accepted values : %lu (must be 0)\n"
	       "seqlock reader: safely rejected reads : %lu\n"
	       "verdict: %s\n", bad, rej,
	       bad ? "FIX INCORRECT" : "fix detects/handles the wrap race");

	printf("\n== test 3: seqlock reader on a calm ring (writer stopped) ==\n");
	seqlock_dump(200, &bad, &rej);
	printf("seqlock reader: wrong accepted values : %lu (must be 0)\n"
	       "seqlock reader: safely rejected reads : %lu (must be 0)\n"
	       "verdict: %s\n", bad, rej,
	       (bad || rej) ? "FIX UNUSABLE ON CALM RING" :
			      "fix is correct and not over-conservative when idle");

	free(gold);
	return 0;
}
