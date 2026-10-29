// SPDX-License-Identifier: GPL-2.0
/*
 * ce-rng-diag v2: board verification for 0045 (post-fix only).
 *
 * v1 had NO runtime identity gate: its first case was an over-limit request
 * that, on a pre-0045 kernel, would have exercised the known heap-OOB path.
 * v2 is gated three independent ways before any over-limit request:
 *
 *  1. compiled-in kernel identity: EXPECTED_UTS_VERSION below is fixed at
 *     build time to the acl6 (0045+0046) kernel this module was produced
 *     for. On load it is compared with utsname()->version; a mismatch
 *     refuses dangerous probes outright (no parameter can re-enable them).
 *  2. safe contract gate: before anything else, ONE 1-byte ss-trng request
 *     is issued. The fixed driver returns 0 (crypto_rng_generate
 *     contract); the pre-0045 driver returned dlen (1). Any nonzero rc
 *     aborts the run - no over-limit call is ever made.
 *  3. dangerous probes are opt-in: they run only when the module parameter
 *     ce-rng-diag.probes=1 is given AND gates 1+2 pass.
 *
 * Probes (dmesg "ce-rng-diag:" lines; RESULT line carries the verdict):
 *   A  prng dlen=8193 -> -EOVERFLOW (was: silent truncation + heap OOB)
 *   B  prng dlen=8192 -> -EOVERFLOW (aligned 8200 > SS_RNG_MAX_LEN)
 *   C  prng dlen=8181 -> -EOVERFLOW (aligned 8200)
 *   D  prng dlen=8180 -> 0, data written (floor(8192/20)*20 PRNG max)
 *   E  trng dlen=8192 -> 0, data written (TRNG stays exact at 8192)
 *   F  trng dlen=8193 -> -EOVERFLOW (aligned 8224)
 *   G  prng dlen=0    -> 0, nothing allocated/written (observed rc only)
 *   H  success contract: rc==0 on the D/E successes (not dlen)
 *   I  rejected requests leave the poisoned output untouched
 *   J  PRNG liveness: seeded with crypto_rng_reset() using
 *      crypto_rng_seedsize() bytes of a public fixed pattern, two 256-byte
 *      generations must differ. If they do NOT differ, that is recorded as
 *      a separate legacy PRNG observation - NOT a 0045 failure (PRNG state
 *      evolution is out of 0045 scope; no crypto-quality claim is made for
 *      TRNG either).
 *
 * Out-of-tree diagnostic module: insmod, read dmesg, rmmod. Never install
 * into /lib/modules. Never load on a kernel without 0045 (gates 1+2 make
 * that refusal automatic, but do not rely on them alone).
 */
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/slab.h>
#include <linux/utsname.h>
#include <crypto/rng.h>

/* Compiled-in identity of the intended kernel (see utsversion.h at build
 * time). Update this line whenever the module is rebuilt for a kernel
 * whose version stamp changed. */
#define EXPECTED_UTS_VERSION "#11 SMP PREEMPT_RT Thu Oct 29 19:31:01 UTC 2026"

#define POISON 0x5C
#define SEED_FILL 0xA5

static int probes;
module_param_named(probes, probes, int, 0444);
MODULE_PARM_DESC(probes, "opt-in 1: run over-limit probes (gated by kernel identity and safe contract check)");

struct rngenv {
	struct crypto_rng *prng;
	struct crypto_rng *trng;
	u8 *buf;	/* 8193 */
	u8 *cmp;	/* 8193 */
};

static struct rngenv *env;
static int fails;
static int gates_ok;
static bool identity_ok;
static bool contract_ok;

static void report_fail(const char *what, const char *fmt, ...)
{
	va_list ap;

	char msg[160];

	fails++;
	va_start(ap, fmt);
	vscnprintf(msg, sizeof(msg), fmt, ap);
	va_end(ap);
	pr_err("ce-rng-diag: FAIL %s %s (recorded)", what, msg);
	pr_cont("\n");
}

static int untouched(u32 len)
{
	u32 i;

	for (i = 0; i < len && i < 8193; i++)
		if (env->buf[i] != POISON)
			return 0;
	return 1;
}

static int any_written(u32 len)
{
	u32 i;

	for (i = 0; i < len; i++)
		if (env->buf[i] != POISON)
			return 1;
	return 0;
}

static void do_gen(struct crypto_rng *tfm, const char *name, u32 dlen,
		   int expect_rc)
{
	int rc;

	if (!gates_ok) {
		pr_err("ce-rng-diag: REFUSED %s dlen=%u (gate failed)\n", name, dlen);
		return;
	}

	memset(env->buf, POISON, 8193);
	rc = crypto_rng_generate(tfm, NULL, 0, env->buf, dlen);

	if (rc != expect_rc) {
		report_fail(name, "dlen=%u rc=%d expect=%d\n", dlen, rc, expect_rc);
		return;
	}
	pr_info("ce-rng-diag: OK   %s dlen=%u rc=%d\n", name, dlen, rc);

	if (rc < 0) {
		if (untouched(dlen))
			pr_info("ce-rng-diag: OK   %s dlen=%u rejected without writing\n",
				name, dlen);
		else
			report_fail(name, "dlen=%u rejected but output written\n", dlen);
	} else if (dlen > 0) {
		if (!any_written(dlen))
			report_fail(name, "dlen=%u rc=0 but output all-poison\n", dlen);
		else if (rc > 0)
			report_fail(name, "positive rc=%d violates crypto_rng_generate contract\n", rc);
		else
			pr_info("ce-rng-diag: OK   %s dlen=%u wrote data, rc==0 (contract)\n",
				name, dlen);
	}
}

static void run_probes(void)
{
	unsigned int seedsize;
	u8 *seed = NULL;
	int rc, i, differ;

	pr_info("ce-rng-diag: running dangerous probes (opt-in accepted)\n");

	do_gen(env->prng, "prng", 8193, -EOVERFLOW);	/* A */
	do_gen(env->prng, "prng", 8192, -EOVERFLOW);	/* B */
	do_gen(env->prng, "prng", 8181, -EOVERFLOW);	/* C */
	do_gen(env->trng, "trng", 8193, -EOVERFLOW);	/* F */
	do_gen(env->prng, "prng", 0, 0);		/* G */
	do_gen(env->prng, "prng", 8180, 0);		/* D + H */
	do_gen(env->trng, "trng", 8192, 0);		/* E + H */

	/* J: PRNG liveness, seeded with a public fixed pattern */
	seedsize = crypto_rng_seedsize(env->prng);
	pr_info("ce-rng-diag: prng seedsize=%u\n", seedsize);
	if (seedsize && seedsize <= 8193)
		seed = kmalloc(seedsize, GFP_KERNEL);
	if (seed) {
		memset(seed, SEED_FILL, seedsize);
		rc = crypto_rng_reset(env->prng, seed, seedsize);
		if (rc) {
			report_fail("prng-seed", "crypto_rng_reset rc=%d (seedsize %u)\n", rc, seedsize);
		} else {
			memset(env->buf, 0, 8193);
			memset(env->cmp, 0, 8193);
			rc = crypto_rng_generate(env->prng, NULL, 0, env->buf, 256);
			if (rc != 0)
				report_fail("liveness", "gen1 rc=%d\n", rc);
			else {
				rc = crypto_rng_generate(env->prng, NULL, 0, env->cmp, 256);
				if (rc != 0) {
					report_fail("liveness", "gen2 rc=%d\n", rc);
				} else {
					differ = 0;
					for (i = 0; i < 256; i++)
						if (env->buf[i] != env->cmp[i]) {
							differ = 1;
							break;
						}
					if (differ)
						pr_info("ce-rng-diag: OK   prng liveness: seeded consecutive outputs differ\n");
					else
						pr_warn("ce-rng-diag: OBSERVATION prng seeded consecutive outputs identical - separate legacy PRNG behavior, NOT a 0045 failure (state evolution out of scope)\n");
				}
			}
		}
	} else {
		pr_warn("ce-rng-diag: OBSERVATION prng seedsize=%u, liveness test skipped (not a 0045 check)\n", seedsize);
	}
	kfree(seed);
}

static void safe_gate(void)
{
	int rc;

	/* gate 1: compiled-in identity vs running kernel */
	identity_ok = strcmp(utsname()->version, EXPECTED_UTS_VERSION) == 0;
	if (identity_ok) {
		pr_info("ce-rng-diag: gate1 OK  running kernel identity matches compiled-in '%s'\n",
			EXPECTED_UTS_VERSION);
	} else {
		pr_err("ce-rng-diag: gate1 MISMATCH running='%s' expected='%s'\n",
		       utsname()->version, EXPECTED_UTS_VERSION);
	}

	/* gate 2: safe contract probe, trng dlen=1; pre-0045 returns 1 */
	memset(env->buf, POISON, 8193);
	rc = crypto_rng_generate(env->trng, NULL, 0, env->buf, 1);
	if (rc == 0 && any_written(1)) {
		contract_ok = true;
		pr_info("ce-rng-diag: gate2 OK  trng dlen=1 rc=0 (crypto_rng_generate contract)\n");
	} else {
		pr_err("ce-rng-diag: gate2 FAIL trng dlen=1 rc=%d - kernel appears PRE-0045, over-limit probes refused\n", rc);
	}

	gates_ok = identity_ok && contract_ok;
}

static int __init ce_rng_diag_init(void)
{
	int rc;

	env = kzalloc(sizeof(*env), GFP_KERNEL);
	if (!env)
		return -ENOMEM;
	env->buf = kmalloc(8193, GFP_KERNEL);
	env->cmp = kmalloc(8193, GFP_KERNEL);
	if (!env->buf || !env->cmp) {
		rc = -ENOMEM;
		goto err_free;
	}

	env->prng = crypto_alloc_rng("ss-prng", 0, 0);
	if (IS_ERR(env->prng)) {
		pr_err("ce-rng-diag: INCOMPLETE ss-prng not available: %ld\n", PTR_ERR(env->prng));
		rc = PTR_ERR(env->prng);
		goto err_free;
	}
	env->trng = crypto_alloc_rng("ss-trng", 0, 0);
	if (IS_ERR(env->trng)) {
		pr_err("ce-rng-diag: INCOMPLETE ss-trng not available: %ld\n", PTR_ERR(env->trng));
		rc = PTR_ERR(env->trng);
		goto err_put_prng;
	}

	safe_gate();

	if (probes == 1 && gates_ok) {
		run_probes();
	} else if (probes != 1) {
		pr_info("ce-rng-diag: over-limit probes SKIPPED (opt-in with ce-rng-diag.probes=1; gates_ok=%d)\n", gates_ok);
	} else {
		pr_err("ce-rng-diag: over-limit probes REFUSED (probes=1 given but gates_ok=%d)\n", gates_ok);
	}

	if (fails)
		pr_err("ce-rng-diag: RESULT FAIL fails=%d\n", fails);
	else if (probes == 1 && gates_ok)
		pr_info("ce-rng-diag: RESULT PASS fails=0\n");
	else
		pr_info("ce-rng-diag: RESULT GATES-ONLY fails=0 (no dangerous probes executed)\n");

	crypto_free_rng(env->trng);
	crypto_free_rng(env->prng);
	kfree(env->buf);
	kfree(env->cmp);
	kfree(env);
	env = NULL;
	return fails ? -EINVAL : 0;

err_put_prng:
	crypto_free_rng(env->prng);
err_free:
	kfree(env->buf);
	kfree(env->cmp);
	kfree(env);
	env = NULL;
	return rc;
}

static void __exit ce_rng_diag_exit(void)
{
	pr_info("ce-rng-diag: unloaded (fails=%d)\n", fails);
}

module_init(ce_rng_diag_init);
module_exit(ce_rng_diag_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("gated post-fix board verifier for sunxi CE RNG 0045 (diagnostic)");
