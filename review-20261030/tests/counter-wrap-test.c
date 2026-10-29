/*
 * counter-wrap-test.c -- stress model of the tear-free 64-bit read used by
 * both the E902 ISR (drdy.c) and the Linux reader (drdy-ring.c):
 *
 *   lo = LOW;
 *   for (i = 0; i < 4; i++) { hi = HI; lo2 = LOW; if (lo2 >= lo) break; lo = lo2; }
 *   cnt = ((u64)hi << 32) | lo;
 *
 * The audit question: can this ever return a value in the FUTURE of the
 * real counter (e.g. stale-high lo combined with post-wrap hi), or lose a
 * wrap? Model the register pair with a writer thread that advances it
 * ~4 orders of magnitude faster than the real 24 MHz counter wraps
 * (real: 2^32 @ 24 MHz = 179 s; here: ~sub-ms), with random extra advance
 * injected at every register access to emulate slow MMIO.
 *
 * Invariant checked on every return: returned value <= true counter value
 * observed after the call (a sound tear-free read may only lag). A
 * violation means the wrap logic is wrong.
 */
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static _Atomic uint64_t ctr;		/* the true 64-bit counter */
static _Atomic unsigned long n_calls, n_retries, n_future, n_lag_hi;
static volatile int stop;
static unsigned max_advance = 20000;	/* emulated MMIO latency, in counts */

/* register accessors over the one true counter; hi must read the carry of
 * the same total the lo read observed */
static uint32_t rd_lo(void)
{
	uint32_t v = (uint32_t)atomic_load_explicit(&ctr, memory_order_relaxed);

	if (max_advance)	/* counter moves during slow device reads */
		atomic_fetch_add_explicit(&ctr,
					  (unsigned)rand() % max_advance + 1,
					  memory_order_relaxed);
	return v;
}

static uint32_t rd_hi(void)
{
	uint32_t v = (uint32_t)(atomic_load_explicit(&ctr,
					memory_order_relaxed) >> 32);

	if (max_advance)
		atomic_fetch_add_explicit(&ctr,
					  (unsigned)rand() % max_advance + 1,
					  memory_order_relaxed);
	return v;
}

static uint64_t read_counter_model(void)
{
	uint32_t lo, hi, lo2;
	int i;

	lo = rd_lo();
	for (i = 0; i < 4; i++) {
		hi = rd_hi();
		lo2 = rd_lo();
		if (lo2 >= lo)
			break;
		lo = lo2;
		atomic_fetch_add(&n_retries, 1);
	}
	atomic_fetch_add(&n_calls, 1);
	return ((uint64_t)hi << 32) | lo;
}

static void *counter_fn(void *arg)
{
	(void)arg;
	while (!stop)
		atomic_fetch_add_explicit(&ctr, 10000, memory_order_relaxed);
	return NULL;
}

static void *reader_fn(void *arg)
{
	(void)arg;
	while (!stop) {
		uint64_t v = read_counter_model();
		uint64_t now = atomic_load_explicit(&ctr,
						memory_order_relaxed);

		if (v > now)		/* returned a FUTURE value: bug */
			atomic_fetch_add(&n_future, 1);
		else if (now - v > (1ull << 32))	/* lost more than a wrap */
			atomic_fetch_add(&n_lag_hi, 1);
	}
	return NULL;
}

int main(int argc, char **argv)
{
	pthread_t cw, rd1, rd2;
	int secs = argc > 1 ? atoi(argv[1]) : 5;
	unsigned long calls, retries, future, lag;

	ctr = (0xFFFFFFF0ull);		/* start just before a wrap */
	stop = 0;
	pthread_create(&cw, NULL, counter_fn, NULL);
	pthread_create(&rd1, NULL, reader_fn, NULL);
	pthread_create(&rd2, NULL, reader_fn, NULL);
	sleep(secs);
	stop = 1;
	pthread_join(cw, NULL);
	pthread_join(rd1, NULL);
	pthread_join(rd2, NULL);

	calls = atomic_load(&n_calls);
	retries = atomic_load(&n_retries);
	future = atomic_load(&n_future);
	lag = atomic_load(&n_lag_hi);
	printf("calls %lu (retried %lu, wraps exercised ~%llu)\n"
	       "future-value returns : %lu (must be 0)\n"
	       "lag > one full wrap  : %lu (must be 0)\n"
	       "verdict: %s\n", calls, retries,
	       (unsigned long long)(calls * (unsigned long long)max_advance / 40),
	       future, lag,
	       (future || lag) ? "READ LOGIC BROKEN"
			       : "read_counter tear logic is sound under stress");
	return (future || lag) ? 1 : 0;
}
