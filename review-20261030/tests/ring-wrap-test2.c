/*
 * ring-wrap-test2.c -- corrected protocol test for the DRDY ring reader.
 * Supersedes ring-wrap-test-v1-FLAWED.c (kept in logs/ for provenance).
 *
 * v1 flaws fixed here (review feedback 2026-10-30):
 *  1. v1's edge_value(k) put the sequence in bit 16+, so with n_edges=4000
 *     the high half NEVER changed: "torn" counts were untrustworthy, and
 *     the m=1..8 rewrite recognition misclassified fully-valid rewrites
 *     beyond 8 wraps as torn. v2 uses a bijective u64 mix (both halves
 *     change every edge) and a FULL-RANGE analytic oracle: every possible
 *     u64 decodes to exactly one sequence number, so old/new/rewrite/torn
 *     are classified without range limits.
 *  2. v1 relied on timing luck for two-half tearing. v2 adds a
 *     DETERMINISTIC forced interleave: the writer is stopped between its
 *     two half-stores and the reader reads exactly then. This proves the
 *     protocol PERMITS never-stored values; it does NOT measure any
 *     hardware probability.
 *
 * What this host (x86_64) can and cannot prove:
 *  - CAN: the publish/overwrite-window predicate logic, the oracle
 *    classification, and that the candidate reader accepts no wrong value.
 *  - CANNOT: ARM64 reader vs RV32 writer memory-model correctness (the
 *    real writer is `sw; sw; fence rw,rw; sw widx` on RV32; the real
 *    reader runs on aarch64 over /dev/mem). On-board validation remains
 *    mandatory. The harness mirrors the candidate's exact ordering
 *    (volatile loads + acquire fence) so logic, not the C11 atomics of
 *    v1, is what is tested.
 */
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <x86intrin.h>

#define N_ENTRIES 256u

struct ring {
	uint32_t widx;			/* total edges published */
	uint64_t entries[N_ENTRIES];	/* slot = widx & 255 */
};

static struct ring r;
static unsigned long n_edges;
static atomic_int half_written, ack, tear_val_ready;
static uint64_t tear_val;
static unsigned forced_seq = 1000;	/* edge stopped between halves */

/* ---- bijective sequence <-> value encoding (full-range oracle) ---- */

#define MIX_CONST 0x9E3779B97F4A7C15ull
#define MIX_INV   0xf1de83e19937733dull

static uint64_t mix(uint64_t s)   { return s * MIX_CONST; }
static uint64_t unmix(uint64_t v) { return v * MIX_INV; }

/* classify a value read from the slot of sequence k:
 *   0 = correct value for k
 *   1 = valid value, but for a DIFFERENT sequence of the same slot
 *       (rewritten by a later edge; full range, no window limit)
 *   2 = value that the writer never wrote to this slot ("torn":
 *       halves from two different sequences)
 *   (unmix is bijective, so d = unmix(v) identifies the would-be sequence;
 *    the chance a torn combo decodes into a valid same-slot sequence is
 *    ~n_edges/(2^64*256) -- negligible, and reported if ever hit) */
static int classify(uint64_t v, unsigned long k, unsigned long written)
{
	uint64_t d = unmix(v);

	if (d == k)
		return 0;
	if (d < written && d % N_ENTRIES == k % N_ENTRIES)
		return 1;
	return 2;
}

/* calibrated busy-wait (nanosleep granularity too coarse) */
static inline void busy_ns(long ns)
{
	uint64_t s = __rdtsc();

	while (__rdtsc() - s < (uint64_t)ns * 3)
		__builtin_ia32_pause();
}
#define nsleep(us) busy_ns((us) * 1000L)

/* ---- writer: mimics drdy_isr; two 32-bit stores, fence, publish ---- */

static void *writer_fn(void *arg)
{
	(void)arg;
	for (unsigned long k = 0; k < n_edges; k++) {
		volatile uint32_t *slot =
			(volatile uint32_t *)&r.entries[k & (N_ENTRIES - 1)];
		uint64_t v = mix(k);

		if ((unsigned long)atomic_load(&half_written) &&
		    k == forced_seq) {
			/* forced interleave: stop between the halves */
			slot[0] = (uint32_t)v;
			atomic_store(&half_written, 2);	/* lo half stored */
			while (!atomic_load(&ack))
				nsleep(10);
			slot[1] = (uint32_t)(v >> 32);
		} else {
			slot[0] = (uint32_t)v;
			slot[1] = (uint32_t)(v >> 32);
		}
		atomic_thread_fence(memory_order_seq_cst);	/* fence rw,rw */
		atomic_store_explicit(&r.widx, k + 1, memory_order_release);
		nsleep(10);		/* 10us/edge pacing model */
	}
	return NULL;
}

/* ---- reader for the forced-tear case: reads exactly between halves ---- */

static void *tear_reader_fn(void *arg)
{
	volatile uint64_t *e = (volatile uint64_t *)r.entries;

	(void)arg;
	while (atomic_load(&half_written) != 2)
		nsleep(10);
	tear_val = e[forced_seq & (N_ENTRIES - 1)];
	atomic_store(&tear_val_ready, 1);
	atomic_store(&ack, 1);
	return NULL;
}

/* ---- naive reader: exactly what cmd_dump does today ---- */

static void naive_dump(unsigned long count, unsigned long *correct,
		       unsigned long *mislabeled, unsigned long *torn,
		       unsigned long written)
{
	uint32_t w0 = atomic_load_explicit(&r.widx, memory_order_acquire);
	unsigned long k, first = w0 - count;

	*correct = *mislabeled = *torn = 0;
	for (k = first; k < w0; k++) {
		volatile uint64_t *e = (volatile uint64_t *)r.entries;
		uint64_t v = e[k & (N_ENTRIES - 1)];	/* single 64-bit load */

		switch (classify(v, k, written)) {
		case 0: (*correct)++; break;
		case 1: (*mislabeled)++; break;
		case 2: (*torn)++; break;
		}
		nsleep(500);	/* printf over a UART: ~0.5ms/line */
	}
}

/* ---- candidate reader: MIRRORS drdy_read_entry in the candidate patch
 * exactly (volatile loads + acquire fence, NOT v1's C11 atomics) ---- */

/* statement-for-statement mirror of drdy_read_entry in the candidate
 * patch (the candidate's aarch64 branch uses "dmb sy"; on this host the
 * candidate's #else branch -- an explicit seq_cst fence -- is compiled
 * and mirrored here). Logic-level validation ONLY. */
static int cand_read_entry(volatile struct ring *h, uint32_t k, uint64_t *out)
{
	volatile uint64_t *e = h->entries;
	volatile uint32_t *wp = &h->widx;
	uint32_t w1, w2;
	int tries;

	for (tries = 0; tries < 100; tries++) {
		w1 = *wp;
		atomic_thread_fence(memory_order_seq_cst);	/* drdy_rmb #1 */
		if (!(k < w1) || w1 - k >= N_ENTRIES)
			return -1;
		*out = e[k % N_ENTRIES];
		atomic_thread_fence(memory_order_seq_cst);	/* drdy_rmb #2 */
		w2 = *wp;
		if (w2 == w1)
			return 0;
	}
	return -1;
}

static void cand_dump(unsigned long count, unsigned long *wrong,
		      unsigned long *rejected, unsigned long *correct,
		      unsigned long written)
{
	uint32_t w0 = atomic_load_explicit(&r.widx, memory_order_acquire);
	unsigned long k, first = w0 - count;

	*wrong = *rejected = *correct = 0;
	for (k = first; k < w0; k++) {
		uint64_t v;

		if (cand_read_entry(&r, k, &v)) {
			(*rejected)++;
		} else if (classify(v, k, written) != 0) {
			(*wrong)++;	/* must stay 0 */
		} else {
			(*correct)++;
		}
		nsleep(500);
	}
}

int main(int argc, char **argv)
{
	pthread_t th, th2;
	unsigned long c, m, t, wrong, rej, ok;

	n_edges = argc > 1 ? strtoul(argv[1], NULL, 0) : 4000;

	/* sanity: the encoding is a bijection */
	if (unmix(mix(123456789)) != 123456789 || mix(unmix(42)) != 42) {
		fprintf(stderr, "mix/unmix not bijective\n");
		return 2;
	}

	printf("== test 1: naive cmd_dump vs live writer (wrap overwrite) ==\n"
	       "    full-range oracle: mislabeled = valid value, wrong seq;\n"
	       "    torn = value the writer never wrote to that slot\n");
	memset(&r, 0, sizeof(r));
	pthread_create(&th, NULL, writer_fn, NULL);
	while (atomic_load_explicit(&r.widx, memory_order_acquire) < 600)
		nsleep(1000);
	naive_dump(200, &c, &m, &t, n_edges);
	pthread_join(th, NULL);
	printf("naive reader: correct for seq            : %lu\n"
	       "naive reader: valid value, WRONG seq     : %lu\n"
	       "naive reader: never-stored (torn) values : %lu\n"
	       "verdict: %s\n", c, m, t, m ? "WRAP-OVERWRITE MISLABEL REPRODUCED"
					   : "no mislabel this run");

	printf("\n== test 2: deterministic forced interleave between the two\n"
	       "    32-bit half-stores (protocol-permitted tear; NOT a\n"
	       "    hardware probability measurement) ==\n");
	memset(&r, 0, sizeof(r));
	atomic_store(&half_written, 1);	/* arm the forced stop */
	pthread_create(&th, NULL, writer_fn, NULL);
	pthread_create(&th2, NULL, tear_reader_fn, NULL);
	pthread_join(th, NULL);
	pthread_join(th2, NULL);
	{
		uint64_t d = unmix(tear_val);

		printf("forced interleave: read value decodes to seq %llu\n"
		       "  (writer had fully written seq %lu and was mid-store of\n"
		       "   seq %u; hi half = seq %lu's, lo half = seq %u's)\n"
		       "verdict: %s\n",
		       (unsigned long long)d,
		       (unsigned long)(forced_seq - N_ENTRIES),
		       forced_seq, (unsigned long)(forced_seq - N_ENTRIES),
		       forced_seq,
		       (d != (unsigned long long)forced_seq &&
			(d >= n_edges || d % N_ENTRIES !=
			 forced_seq % N_ENTRIES)) ?
		       "TEAR REPRODUCED deterministically -- value never stored"
		       : "interleave did not produce an invalid value");
	}

	printf("\n== test 3: candidate reader (volatile+fence, mirrors patch)\n"
	       "    under the same live writer ==\n");
	memset(&r, 0, sizeof(r));
	pthread_create(&th, NULL, writer_fn, NULL);
	while (atomic_load_explicit(&r.widx, memory_order_acquire) < 600)
		nsleep(1000);
	cand_dump(200, &wrong, &rej, &ok, n_edges);
	pthread_join(th, NULL);
	printf("candidate: wrong accepted values : %lu (must be 0)\n"
	       "candidate: safely rejected reads : %lu\n"
	       "candidate: correct reads         : %lu\n"
	       "verdict: %s\n", wrong, rej, ok,
	       wrong ? "FIX INCORRECT" : "candidate accepts no wrong value");

	printf("\n== test 4: candidate reader on a calm ring (writer stopped) ==\n");
	cand_dump(200, &wrong, &rej, &ok, n_edges);
	printf("candidate: wrong accepted values : %lu (must be 0)\n"
	       "candidate: safely rejected reads : %lu (must be 0)\n"
	       "verdict: %s\n", wrong, rej,
	       (wrong || rej) ? "FIX UNUSABLE ON CALM RING"
			      : "not over-conservative when idle");

	return 0;
}
