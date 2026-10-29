#!/usr/bin/env python3
"""ce-hmac-setkey-probe-v1: AF_ALG HMAC setkey probe for the sun60iw2 CE v5
driver (0046 review companion tool).

Cases (per algorithm ss-hmac-sha1 / ss-hmac-sha256, software hashlib oracle):
  fresh-30   fresh parent, the established 30-byte KAT key      -> digest match
  fresh-4    fresh parent, 4-byte nonzero key                   -> digest match
  fresh-64   fresh parent, 64-byte nonzero key (block-aligned)  -> digest match
  rekey-64   first key of the rekey pair on a fresh parent      -> digest match
  rekey-4    documents the AF_ALG same-parent rekey constraint:
             after one accept, setsockopt(ALG_SET_KEY) on the parent is
             rejected by the crypto CORE (alg_setsockopt refcnt check,
             errno EBUSY, identical for hmac(sha1)-generic), and before
             any accept the driver EBUSYs on SS_FLAG_NEW_KEY. A same-tfm
             rekey is therefore unreachable through AF_ALG on 6.6; the
             stale-tail defect itself is verified by the host extraction
             harness only. Expectation: setkey_error (EBUSY) in both
             modes - unchanged by 0046 (NEW_KEY semantics kept).
  fresh-65   65-byte key (RFC 2104: must fold K = H(K))         -> digest match
             (pre-0046: hardware reads the first 64 bytes raw -> MISMATCH)
  fresh-128  128-byte key (same RFC rule)                       -> digest match
             (pre-0046: truncated to first 64 bytes -> MISMATCH)
  fresh-131  131-byte key                                       -> digest match
             (pre-0046: setsockopt rejected with -ENOMEM)

Expectation mode:
  --expect-mode pre  : predictions for the UNFIXED driver (defect
                       reproduction; mismatch/rejection rows are PASS when
                       the defect is actually observed)
  --expect-mode post : predictions for the 0046-fixed driver (all match)

Safety: binds the exact driver names, opens one parent per case (closed in
finally, preserving the four-hardware-flow budget), per-case SIGALRM,
FAIL-stop on unexpected socket errors, never issues RNG requests, and the
calling wrapper must insmod/rmmod the af_alg/algif_hash diagnostic modules
around it (they are never installed into /lib/modules).

Exit: 0 all rows as expected, 1 any unexpected row, 2 incomplete
(missing driver / no cases).
"""
import argparse
import contextlib
import errno
import hashlib
import hmac as hmac_mod
import signal
import socket
import sys
import time

CASE_SECONDS = 8
KEY30 = b"CE-KAT-v6-key-0123456789abcdef"
KEY4 = bytes([0xDE, 0xAD, 0xBE, 0xEF])
KEY64 = bytes(range(1, 65))
KEY65 = bytes([0x55 + (i % 251) for i in range(65)])
KEY128 = bytes([0x20 + (i % 200) for i in range(128)])
KEY131 = bytes([0x11 + (i % 237) for i in range(131)])
MSG = b"The quick brown fox jumps over the lazy dog"

ALGS = [("sha1", "ss-hmac-sha1"), ("sha256", "ss-hmac-sha256")]


class CaseTimeout(TimeoutError):
    pass


def _alarm(sig, frm):
    raise CaseTimeout("per-case alarm (%ds)" % CASE_SECONDS)


def sw_oracle(algo, key, msg):
    return hmac_mod.new(key, msg, getattr(hashlib, algo)).digest()


def open_keyed_parent(driver, key):
    p = socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET)
    p.setblocking(True)
    p.bind(("hash", driver))
    p.setsockopt(socket.SOL_ALG, socket.ALG_SET_KEY, key)
    return p


def one_digest(parent, msg, ds):
    """accept(4) child, one finalized send, one recvmsg (exact length)."""
    conn, _ = parent.accept()
    try:
        n = conn.send(msg, 0)
        if n != len(msg):
            raise OSError(errno.EIO, "short send %d != %d" % (n, len(msg)))
        data, _, flags, _ = conn.recvmsg(ds + 1)
        if flags & socket.MSG_TRUNC:
            raise OSError(errno.EMSGSIZE, "digest truncated (ds=%d)" % ds)
        return data
    finally:
        with contextlib.suppress(Exception):
            conn.close()


def rekey(parent, key):
    parent.setsockopt(socket.SOL_ALG, socket.ALG_SET_KEY, key)


def run_case(driver, key, label, expect, results):
    """returns True if the row matched its expectation"""
    ds = None
    t0 = time.monotonic()
    row = {"case": label, "driver": driver, "keylen": len(key),
           "expect": expect}
    try:
        signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(CASE_SECONDS)
        parent = open_keyed_parent(driver, key)
        try:
            algo = "sha1" if "sha1" in driver else "sha256"
            ds = getattr(hashlib, algo)().digest_size
            digest = one_digest(parent, MSG, ds)
            want = sw_oracle(algo, key, MSG)
            row["observed"] = "match" if digest == want else "mismatch"
        finally:
            with contextlib.suppress(Exception):
                parent.close()
    except CaseTimeout as e:
        row["observed"] = "timeout: %s" % e
    except OSError as e:
        row["observed"] = "setkey_error: errno=%s" % (e.errno or repr(e))
    except Exception as e:  # noqa: BLE001 - recorded, counted as unexpected
        row["observed"] = "error: %r" % (e,)
    finally:
        signal.alarm(0)
    row["seconds"] = round(time.monotonic() - t0, 3)
    ok = row["observed"] == expect or (
        expect == "setkey_error" and str(row["observed"]).startswith("setkey_error"))
    row["verdict"] = "PASS" if ok else "FAIL"
    results.append(row)
    print("RESULT %s %s/%s expect=%s observed=%s -> %s"
          % (label, driver, row.get("keylen"), expect, row["observed"],
             row["verdict"]))
    return ok


def run_rekey_case(driver, results):
    """64B key -> digest (expect match), then rekey attempt (expect EBUSY)."""
    label = "rekey-4"
    t0 = time.monotonic()
    row = {"case": label, "driver": driver, "keylen": 4,
           "expect": "setkey_error"}
    ok = False
    try:
        signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(CASE_SECONDS)
        algo = "sha1" if "sha1" in driver else "sha256"
        ds = getattr(hashlib, algo)().digest_size
        parent = open_keyed_parent(driver, KEY64)
        try:
            d1 = one_digest(parent, MSG, ds)
            want1 = sw_oracle(algo, KEY64, MSG)
            row["first_key_observed"] = "match" if d1 == want1 else "mismatch"
            rekey(parent, KEY4)
            d2 = one_digest(parent, MSG, ds)
            want2 = sw_oracle(algo, KEY4, MSG)
            row["observed"] = "match" if d2 == want2 else "mismatch"
        finally:
            with contextlib.suppress(Exception):
                parent.close()
    except CaseTimeout as e:
        row["observed"] = "timeout: %s" % e
    except OSError as e:
        row["observed"] = "setkey_error: errno=%s" % (e.errno or repr(e))
    except Exception as e:  # noqa: BLE001
        row["observed"] = "error: %r" % (e,)
    finally:
        signal.alarm(0)
    row["seconds"] = round(time.monotonic() - t0, 3)
    ok = row.get("observed") == row["expect"] or (
        row["expect"] == "setkey_error"
        and str(row.get("observed")).startswith("setkey_error"))
    row["verdict"] = "PASS" if ok else "FAIL"
    results.append(row)
    print("RESULT %s %s first=%s expect=%s observed=%s -> %s"
          % (label, driver, row.get("first_key_observed"), row["expect"],
             row.get("observed"), row["verdict"]))
    return ok


def drivers_present():
    present = set()
    cur = {}
    try:
        fh = open("/proc/crypto")
    except OSError:
        return present
    with fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip():
                if cur.get("driver"):
                    present.add(cur["driver"])
                cur = {}
                continue
            if line and line[0].isalpha() and ":" in line:
                k, v = line.split(":", 1)
                if k.strip() == "driver":
                    cur["driver"] = v.strip()
    if cur.get("driver"):
        present.add(cur["driver"])
    return present


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--expect-mode", choices=("pre", "post"), required=True)
    ap.add_argument("--results")
    args = ap.parse_args()

    have = drivers_present()
    needed = {d for _, d in ALGS}
    missing = needed - have
    if missing:
        print("INCOMPLETE: missing drivers: %s" % sorted(missing))
        return 2

    pre = args.expect_mode == "pre"
    # fresh-key expectations
    def fresh_expect(keylen):
        if pre:
            if keylen == 131:
                return "setkey_error"
            if keylen in (65, 128):
                return "mismatch"
            return "match"
        return "match"

    results = []
    fails = 0
    try:
        for algo, driver in ALGS:
            for kname, key in (("fresh-30", KEY30), ("fresh-4", KEY4),
                               ("fresh-64", KEY64), ("fresh-65", KEY65),
                               ("fresh-128", KEY128), ("fresh-131", KEY131)):
                # fail-stop: close nothing extra; one parent per case
                if not run_case(driver, key, kname,
                                fresh_expect(len(key)), results):
                    fails += 1
                    break
            if fails:
                break
            # rekey pair: digest with first key, then the constrained rekey attempt
            if not run_case(driver, KEY64, "rekey-64", "match", results):
                fails += 1
                break
            if not run_rekey_case(driver, results):
                fails += 1
                break
    finally:
        if args.results:
            import json
            with open(args.results, "w") as fh:
                json.dump({"expect_mode": args.expect_mode,
                           "rows": results}, fh, indent=1)

    print("SUMMARY rows=%d unexpected=%d" % (len(results), fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
