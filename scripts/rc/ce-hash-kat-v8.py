#!/usr/bin/env python3
"""CE-HASH-KAT-v8: AF_ALG hash KAT harness for the frozen sun60iw2 CE v5
hash candidates (v5 patch 3ac6372e... and successors).  Board run belongs to
exec; this lane runs only py_compile / dry-list / pure-helper validation and
socket-free mocks (mocks are never board evidence).

v8 fixes over v7:
  - case_chunks no longer nests tuples (cs int -> (cs,), tuple kept as-is);
  - one payload per case: case_payload() (ab|c case really sends b"abc"),
    expected digest, single send and chunk split all derive from it;
  - generic software cases send the labelled message (real b"abc" etc.);
  - large matrix: ALL 6 sizes x {single, chunk-4096, chunk-65536} fresh
    (18/algo) + 2 reuse accepts per algo (32769 + 1048576 on the SAME parent,
    proving reuse needs successive accepts) = 20/algo, 80 total;
  - dry-list shows the generic section only when it would run (do_sw) and
    prints exactly the planned rows;
  - shared det buffer; stop-on-first-FAIL / INCOMPLETE(exit 2) / single-send
    finalize / one-recvmsg semantics retained from v7.

Non-secret fixed vectors: KEY (30 bytes, len(KEY) measured at runtime),
data = bytes((i*7+3)&0xff ...).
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
TOTAL_BUDGET = 180.0
KEY = b"CE-KAT-v6-key-0123456789abcdef"

# algo -> (driver, block size, keyed); digest size from hashlib only.
ALGOS = [
    ("md5",    "ss-md5",      64,  False),
    ("sha1",   "ss-sha1",     64,  False),
    ("sha224", "ss-sha224",   64,  False),
    ("sha256", "ss-sha256",   64,  False),
    ("sha384", "ss-sha384",  128,  False),
    ("sha512", "ss-sha512",  128,  False),
    ("sha1",   "ss-hmac-sha1",   64, True),
    ("sha256", "ss-hmac-sha256", 64, True),
]
GENERIC_DRIVERS = ["md5-generic", "sha1-generic", "sha224-generic",
                   "sha256-generic", "sha384-generic", "sha512-generic"]
SMALL_CHUNK_SET = (1, 63, 64, 65)      # 1B chunking only on small inputs
LARGE_ALGOS = [a for a in ALGOS if a[1] in
               ("ss-sha256", "ss-sha512", "ss-hmac-sha1", "ss-hmac-sha256")]
# fresh: ALL 6 sizes x {single, chunk-4096, chunk-65536} = 18 per algo;
# reuse: 2 successive accepts on the SAME parent (one accept cannot prove
# reuse) = 2 per algo -> 20 per algo, 80 total.
LARGE_SIZES = (32767, 32768, 32769, 1048575, 1048576, 1048577)
LARGE_FRESH = [(sz, mode, cs)
               for sz in LARGE_SIZES
               for mode, cs in (("single", None), ("chunk", 4096),
                                ("chunk", 65536))]
LARGE_REUSE = [(32769, "chunk", 4096), (1048576, "chunk", 65536)]

# Published constants (kernel crypto/testmgr.h vectors: FIPS 180-2, RFC 1321,
# RFC 2202 tc1, RFC 4231 tc1) - oracle sanity, never counted as PASS.
ORACLE_CONSTANTS = [
    ("md5",    False, b"abc",
     "900150983cd24fb0d6963f7d28e17f72"),
    ("sha1",   False, b"abc",
     "a9993e364706816aba3e25717850c26c9cd0d89d"),
    ("sha224", False, b"abc",
     "23097d223405d8228642a477bda255b32aadbce4bda0b3f7e36c9da7"),
    ("sha256", False, b"abc",
     "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
    ("sha384", False, b"abc",
     "cb00753f45a35e8bb5a03d699ac65007272c32ab0eded1631a8b605a43ff5bed"
     "8086072ba1e7cc2358baeca134c825a7"),
    ("sha512", False, b"abc",
     "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
     "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"),
    ("sha1",   True,  (b"\x0b" * 20, b"Hi There"),
     "b617318655057264e28bc0b6fb378c8ef146be00"),
    ("sha256", True,  (b"\x0b" * 20, b"Hi There"),
     "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"),
]


class CaseTimeout(TimeoutError):
    pass


def _alarm(sig, frm):
    raise CaseTimeout("per-case alarm (%ds)" % CASE_SECONDS)


def det_bytes(n):
    return bytes((i * 7 + 3) & 0xff for i in range(n))


def read_proc_crypto_drivers():
    drivers = set()
    cur = {}
    try:
        fh = open("/proc/crypto")
    except OSError:
        return drivers
    with fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip():
                if cur.get("driver"):
                    drivers.add(cur["driver"])
                cur = {}
                continue
            if line and line[0].isalpha() and ":" in line:
                k, v = line.split(":", 1)
                if k.strip() == "driver":
                    cur["driver"] = v.strip()
    if cur.get("driver"):
        drivers.add(cur["driver"])
    return drivers


def chunk_fixed(data, sizes):
    """sizes: iterable of ints."""
    chunks = []
    pos = 0
    i = 0
    while pos < len(data):
        n = sizes[i % len(sizes)]
        chunks.append(data[pos:pos + n])
        pos += n
        i += 1
    assert b"".join(chunks) == data
    assert sum(map(len, chunks)) == len(data)
    return chunks


def digest_of(algo, keyed, arg):
    if keyed:
        key, data = arg
        return hmac_mod.new(key, data, getattr(hashlib, algo)).digest()
    return hashlib.new(algo, arg).digest()


def case_payload(item, det):
    """The exact bytes this case sends.  The ab|c regression case really
    sends b"abc" (not det[:3]); everything else is det[:size]."""
    algo, driver, keyed, sz, mode, scope, cs = item
    if mode == "chunk-ab-c":
        return b"abc"
    return det[:sz]


def case_chunks(item, payload):
    """Chunk list whose concatenation is exactly `payload`."""
    algo, driver, keyed, sz, mode, scope, cs = item
    if mode == "single":
        return [payload] if payload else []
    if mode == "chunk-ab-c":
        return [b"ab", b"c"]
    if isinstance(cs, int):
        cs = (cs,)                 # large-plan chunk size -> 1-tuple
    return chunk_fixed(payload, cs)  # small plan already carries tuples


def validate_plan(plan, det):
    """Pure consistency check over every planned case: payload length ==
    labelled msglen and chunks reassemble to the payload exactly.  No
    sockets.  Raises AssertionError on any inconsistency."""
    for item in plan:
        algo, driver, keyed, sz, mode, scope, cs = item
        payload = case_payload(item, det)
        assert len(payload) == sz, (label_of(item), len(payload))
        if mode != "single":
            chunks = case_chunks(item, payload)
            assert b"".join(chunks) == payload, label_of(item)
            assert sum(map(len, chunks)) == len(payload), label_of(item)


def label_of(item):
    """chunk_pattern is the split PATTERN (repr of the chunk sizes; single =
    none; chunk-ab-c = "2+1" i.e. 2 data chunks + 1 zero-length finalize).
    No fabricated chunk-count field: the real syscall count depends on the
    payload and MSG_MORE partial sends, so it is deliberately not labelled
    from cs alone."""
    algo, driver, keyed, sz, mode, scope, cs = item
    if mode == "single":
        pattern = "none"
    elif mode == "chunk-ab-c":
        pattern = "2+1"
    else:
        pattern = repr((cs,) if isinstance(cs, int) else cs)
    return ("algo=%s driver=%s keylen=%d msglen=%d mode=%s chunk_pattern=%s "
            "scope=%s"
            % (algo, driver, len(KEY) if keyed else 0, sz, mode, pattern,
               scope))


def open_parent(driver, keyed):
    p = socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET)
    p.setblocking(True)
    p.bind(("hash", driver))
    if keyed:
        p.setsockopt(socket.SOL_ALG, socket.ALG_SET_KEY, KEY)
    return p


_PARENTS = {}


def reused_parent(driver, keyed):
    p = _PARENTS.get(driver)
    if p is None:
        p = open_parent(driver, keyed)
        _PARENTS[driver] = p
    return p


def close_reused_parents():
    for p in _PARENTS.values():
        with contextlib.suppress(Exception):
            p.close()
    _PARENTS.clear()


def send_single(conn, data):
    """One finalized send.  A short write means the hash was finalized on
    partial data - the case FAILS, nothing may be spliced on afterwards."""
    n = conn.send(data, 0)
    if n != len(data):
        raise OSError(errno.EIO,
                      "single send %d != %d (hash finalized on partial data)"
                      % (n, len(data)))
    return n


def send_chunks(conn, chunks):
    """All chunks with MSG_MORE (explicit partial handling), then the
    zero-length finalize (must return 0)."""
    sent = 0
    for ch in chunks:
        if not ch:
            continue
        view = memoryview(ch)
        while view:
            n = conn.send(view, socket.MSG_MORE)
            if n <= 0:
                raise OSError(errno.EIO, "no send progress")
            view = view[n:]
            sent += n
    if conn.send(b"", 0) != 0:
        raise OSError(errno.EIO, "zero-length final send != 0")
    return sent


def recv_digest(conn, ds):
    """ONE recvmsg: SOCK_SEQPACKET preserves the digest message boundary.
    Exact length and MSG_TRUNC unset are both required."""
    data, _, flags, _ = conn.recvmsg(ds + 1)
    if flags & socket.MSG_TRUNC:
        raise OSError(errno.EIO, "MSG_TRUNC: digest message longer than %d" % ds)
    if len(data) != ds:
        raise OSError(errno.EIO, "digest %d bytes, expected %d" % (len(data), ds))
    return data


def run_case(res, item, data, budget):
    """data IS the payload this case sends (label and digest derive from it)."""
    if time.monotonic() > budget:
        res.add(label_of(item), "INCOMPLETE", "global budget reached")
        return "incomplete"
    label = label_of(item)
    algo, driver, keyed, sz, mode, scope, cs = item
    expected = digest_of(algo, keyed, (KEY, data) if keyed else data)
    ds = len(expected)
    conn = None
    parent = None
    oh = signal.signal(signal.SIGALRM, _alarm)
    oa = signal.alarm(CASE_SECONDS)
    try:
        if scope == "fresh":
            parent = open_parent(driver, keyed)
        else:
            parent = reused_parent(driver, keyed)
        conn, _ = parent.accept()
        conn.setblocking(True)
        if mode == "single":
            sent = send_single(conn, data)
        else:
            sent = send_chunks(conn, case_chunks(item, data))
        if sent != len(data):
            raise OSError(errno.EIO,
                          "sent %d != msglen %d" % (sent, len(data)))
        got = recv_digest(conn, ds)
        if got != expected:
            res.add(label, "FAIL",
                    "got=%s exp=%s" % (got.hex()[:24], expected.hex()[:24]))
            return "fail"
        res.add(label, "PASS", "")
        return "pass"
    except (CaseTimeout, OSError, socket.timeout) as e:
        if isinstance(e, OSError) and e.errno == errno.EAFNOSUPPORT:
            res.add(label, "INCOMPLETE",
                    "AF_ALG unavailable; load the reviewed diagnostic "
                    "modules before running the KAT")
            return "incomplete"
        res.add(label, "FAIL", "%s" % e)
        return "fail"
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, oh)
        if conn is not None:
            with contextlib.suppress(Exception):
                conn.close()
        if scope == "fresh" and parent is not None:
            with contextlib.suppress(Exception):
                parent.close()


class Results:
    def __init__(self, path):
        self.rows = []
        self.path = path

    def add(self, label, status, detail=""):
        if status in ("FAIL", "INCOMPLETE"):
            print("[%s] %s %s" % (status, label, detail), flush=True)
        self.rows.append((label, status, detail))

    def counts(self):
        c = {}
        for _, s, _ in self.rows:
            c[s] = c.get(s, 0) + 1
        return c

    def dump(self, note):
        with open(self.path, "w") as fh:
            for label, status, detail in self.rows:
                fh.write("%s %s %s\n" % (status, label, detail))
            fh.write("SUMMARY %s %s\n" % (note, dict(self.counts())))


def build_plan(section):
    plan = []
    if section == "small":
        for algo, driver, blk, keyed in ALGOS:
            sizes = sorted({0, 1, 2, 3, blk - 1, blk, blk + 1})
            for scope in ("fresh", "reuse"):
                for sz in sizes:
                    plan.append((algo, driver, keyed, sz, "single", scope,
                                 None))
                for sz in (1, 2, 3):
                    plan.append((algo, driver, keyed, sz, "chunk-1B", scope,
                                 (1,)))
                for sz in (blk - 1, blk, blk + 1):
                    plan.append((algo, driver, keyed, sz, "chunk-1636465",
                                 scope, SMALL_CHUNK_SET))
                plan.append((algo, driver, keyed, 3, "chunk-ab-c", scope,
                             None))
    elif section == "large":
        for algo, driver, blk, keyed in LARGE_ALGOS:
            for sz, mode, cs in LARGE_FRESH:
                plan.append((algo, driver, keyed, sz, mode, "fresh", cs))
            for sz, mode, cs in LARGE_REUSE:
                plan.append((algo, driver, keyed, sz, mode, "reuse", cs))
    return plan


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--small-only", action="store_true")
    g.add_argument("--large-only", action="store_true")
    g.add_argument("--software-only", action="store_true")
    g.add_argument("--all", action="store_true")
    # --dry-list is OUTSIDE the exclusive group and combines with section
    # flags; it binds nothing and is never a test pass.
    ap.add_argument("--dry-list", action="store_true")
    ap.add_argument("--results", default="kat-v8-results.txt")
    args = ap.parse_args()

    do_small = do_sw = True
    do_large = False
    if args.small_only:
        do_sw = False
    elif args.large_only:
        do_small = do_sw = False
        do_large = True
    elif args.software_only:
        do_small = do_large = False
    elif args.all:
        do_large = True

    plan = []
    if do_small:
        plan += build_plan("small")
    if do_large:
        plan += build_plan("large")

    if args.dry_list:
        print("DRY-LIST (not a test run, nothing bound, no PASS implied):")
        for item in plan:
            print("  PLAN %s" % label_of(item))
        if do_sw:
            for gdrv in GENERIC_DRIVERS:
                print("  PLAN generic driver=%s (msgs: empty, abc, 300B; "
                      "SKIP if absent)" % gdrv)
        print("DRY-LIST total=%d (ss-=%d generic-rows=%d)"
              % (len(plan) + (len(GENERIC_DRIVERS) * 3 if do_sw else 0),
                 len(plan), len(GENERIC_DRIVERS) * 3 if do_sw else 0))
        return 0

    t0 = time.monotonic()
    budget = t0 + TOTAL_BUDGET
    res = Results(args.results)
    drivers = read_proc_crypto_drivers()
    print("proc/crypto ss-* present: %s" % sorted(
        d for d in drivers if d.startswith("ss-")), flush=True)

    incomplete = False

    need = {i[1] for i in plan}
    missing = sorted(d for d in need if d not in drivers)
    if missing:
        for d in missing:
            res.add("driver=%s" % d, "INCOMPLETE",
                    "required ss-* driver absent from /proc/crypto")
        incomplete = True

    det = det_bytes(max(LARGE_SIZES)) if do_large else \
        det_bytes(max((i[3] for i in plan), default=300))
    validate_plan(plan, det)   # pure CPU; raises on any payload/chunk bug

    oracle_failed = False
    if not incomplete:
        res.add("oracle-provider", "INFO",
                "hashlib/hmac; validated against published "
                "kernel-testmgr/RFC constants")
        for algo, keyed, arg, want in ORACLE_CONSTANTS:
            if keyed:
                key, data = arg
                got = hmac_mod.new(key, data,
                                   getattr(hashlib, algo)).hexdigest()
                prov = "keylen=%d" % len(key)
            else:
                got = hashlib.new(algo, arg).hexdigest()
                prov = "msg=abc"
            if got != want:
                res.add("oracle-constant algo=%s" % algo, "FAIL",
                        "got=%s want=%s" % (got[:16], want[:16]))
                oracle_failed = True
                break
            res.add("oracle-constant algo=%s %s" % (algo, prov), "INFO",
                    "matches published vector")

    executed = 0
    stopped_early = False

    if not incomplete and not oracle_failed:
        active_driver = None
        for item in plan:
            # CE reserves one of four hardware flows for each live transform
            # (the AF_ALG parent), not for each accepted operation socket.
            # Preserve successive accepts within an algorithm, then release
            # its parent before testing the next algorithm.
            if item[1] != active_driver:
                close_reused_parents()
                active_driver = item[1]
            outcome = run_case(res, item, case_payload(item, det), budget)
            if outcome == "incomplete":
                incomplete = True
                break
            if outcome == "fail":
                stopped_early = True
                break
            executed += 1
        close_reused_parents()
        if not stopped_early and not incomplete and do_sw:
            gdet = det_bytes(300)
            for gdrv in GENERIC_DRIVERS:
                algo = gdrv.replace("-generic", "")
                if gdrv not in drivers:
                    res.add("driver=%s" % gdrv, "SKIP",
                            "generic driver not registered")
                    continue
                for msg in (b"", b"abc", gdet):
                    item = (algo, gdrv, False, len(msg), "single",
                            "fresh", None)
                    outcome = run_case(res, item, msg, budget)  # data=msg!
                    if outcome == "incomplete":
                        incomplete = True
                        break
                    if outcome == "fail":
                        stopped_early = True
                        break
                    executed += 1
                if stopped_early or incomplete:
                    break

    if executed == 0 and not stopped_early:
        if not incomplete:
            res.add("run", "INCOMPLETE", "zero cases executed")
        incomplete = True

    close_reused_parents()
    c = res.counts()
    note = ("stopped-early-after-fail" if stopped_early else
            "incomplete" if incomplete else "complete")
    res.dump(note)
    print("RESULT kat-v8: pass=%d fail=%d skip=%d incomplete=%d info=%d "
          "executed=%d planned=%d elapsed=%.1fs note=%s"
          % (c.get("PASS", 0), c.get("FAIL", 0), c.get("SKIP", 0),
             c.get("INCOMPLETE", 0), c.get("INFO", 0), executed, len(plan),
             time.monotonic() - t0, note), flush=True)
    if c.get("FAIL", 0):
        return 1
    if incomplete or executed == 0:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
