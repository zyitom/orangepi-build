#!/usr/bin/env python3
"""Socket-free guardrail suite for ce-hash-kat-v8.py: proves the harness
run semantics (all-pass exit 0, digest-mismatch stop exit 1, budget and
missing-driver INCOMPLETE exit 2, MSG_TRUNC and short-write FAILs) with
mocked parents.  GUARDRAIL ONLY - this is NOT board evidence and never
touches AF_ALG."""
import os

import importlib.util, hashlib, hmac as hm, socket, sys, time

KAT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "ce-hash-kat-v8.py")
spec = importlib.util.spec_from_file_location("kat8", KAT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

ALL_DRIVERS = set(d for _, d, _, _ in m.ALGOS) | set(m.GENERIC_DRIVERS)

class MockConn:
    def __init__(self, parent, corrupt=False, trunc=False, short=False):
        self.p = parent; self.corrupt = corrupt; self.trunc = trunc
        self.short = short; self.sent = []; self.more = None
    def setblocking(self, v): pass
    def send(self, data, flags=0):
        if self.short and len(data) > 1:
            self.more = (flags & socket.MSG_MORE) != 0
            return len(data) - 1          # short write, hash finalized
        self.more = (flags & socket.MSG_MORE) != 0
        if data or not self.sent:
            self.sent.append(bytes(data)) # zero-length finalize appends nothing
        return len(data)
    def recvmsg(self, n):
        data = b"".join(self.sent)
        if self.p.keyed:
            d = hm.new(m.KEY, data, getattr(hashlib, self.p.algo)).digest()
        else:
            d = hashlib.new(self.p.algo, data).digest()
        if self.corrupt:
            d = bytes([d[0] ^ 0xff]) + d[1:]
        if self.trunc:
            return d + b"\x00", None, socket.MSG_TRUNC, None
        return d, None, 0, None

class MockParent:
    def __init__(self, driver, keyed, algo, corrupt=None, trunc=False, short=False):
        self.driver = driver; self.keyed = keyed; self.algo = algo
        self.corrupt = corrupt; self.trunc = trunc; self.short = short
        self.accepts = 0
    def accept(self):
        self.accepts += 1
        return MockConn(self, corrupt=(self.corrupt == self.accepts),
                        trunc=self.trunc, short=self.short), None

MOCK = {}

def make_mock(corrupt=None, trunc=False, short=False):
    def open_parent(driver, keyed):
        algo = next(a for a, d, b, k in m.ALGOS + [(g.replace("-generic",""), g, 0, False) for g in m.GENERIC_DRIVERS] if d == driver)
        p = MockParent(driver, keyed, algo, corrupt=corrupt, trunc=trunc, short=short)
        MOCK[driver] = p
        return p
    def reused_parent(driver, keyed):
        if driver not in MOCK:
            open_parent(driver, keyed)
        return MOCK[driver]
    return open_parent, reused_parent

def run(argv, patch_open, patch_reuse, drivers=ALL_DRIVERS, fake_time=None):
    for a in ("open_parent", "reused_parent", "close_reused_parents",
              "read_proc_crypto_drivers", "time"):
        if hasattr(m, "_orig_" + a): setattr(m, a, getattr(m, "_orig_" + a))
    m._orig_open_parent = m.open_parent; m._orig_reused_parent = m.reused_parent
    m._orig_close = m.close_reused_parents; m._orig_read = m.read_proc_crypto_drivers
    m._orig_time = m.time
    m.open_parent, m.reused_parent = patch_open, patch_reuse
    m.close_reused_parents = lambda: [p.close() for p in ()]
    m.read_proc_crypto_drivers = lambda: set(drivers)
    if fake_time is not None:
        m.time = type("T", (), {"monotonic": staticmethod(fake_time), "time": staticmethod(time.time)})
    sys.argv = ["kat8"] + argv
    rc = m.main()
    rows = open(m.Results("").path if False else sys.argv[sys.argv.index("--results")+1]).read()
    return rc, rows

# 1. all-correct -> exit 0
rc, rows = run(["--all", "--results", "/tmp/k8a.txt"], *make_mock())
assert rc == 0 and rows.count("PASS") >= 304 and "SUMMARY complete" in rows, (rc, rows[-200:])
# reuse parents actually got >=2 accepts for large drivers
for drv in ("ss-sha256", "ss-hmac-sha1"):
    assert MOCK[drv].accepts >= 2, (drv, MOCK[drv].accepts)
print("mock1 all-pass rc=0, accepts(ss-sha256)=", MOCK["ss-sha256"].accepts)

# 2. digest mismatch on 2nd accept -> exit 1, stopped early
rc, rows = run(["--all", "--results", "/tmp/k8b.txt"], *make_mock(corrupt=2))
assert rc == 1 and "FAIL" in rows and "stopped-early-after-fail" in rows, rc
print("mock2 mismatch rc=1 stopped-early OK")

# 3. MSG_TRUNC -> FAIL exit 1
rc, rows = run(["--small-only", "--results", "/tmp/k8c.txt"], *make_mock(trunc=True))
assert rc == 1 and "MSG_TRUNC" in rows, rc
print("mock3 MSG_TRUNC rc=1 OK")

# 4. short write -> FAIL exit 1
rc, rows = run(["--small-only", "--results", "/tmp/k8d.txt"], *make_mock(short=True))
assert rc == 1 and "finalized on partial data" in rows, rc
print("mock4 short-write rc=1 OK")

# 5. budget exhausted -> INCOMPLETE exit 2 (stateful fake clock: t0=0,
#    every later call is far beyond the 180s budget)
_state = {"n": 0}
def fake_monotonic():
    _state["n"] += 1
    return 0.0 if _state["n"] == 1 else 1e9
rc, rows = run(["--small-only", "--results", "/tmp/k8e.txt"], *make_mock(),
               fake_time=fake_monotonic)
assert rc == 2 and "INCOMPLETE" in rows and "budget" in rows, (rc, rows[-300:])
print("mock5 budget rc=2 OK")

# 6. missing required driver -> INCOMPLETE exit 2, zero executed
few = ALL_DRIVERS - {"ss-sha512"}
rc, rows = run(["--small-only", "--results", "/tmp/k8f.txt"], *make_mock(), drivers=few)
assert rc == 2 and "required ss-* driver absent" in rows, rc
print("mock6 missing-driver rc=2 OK")

# 7. real budget math: normal monotonic, --all wall time (no sleeps)
t0 = time.monotonic()
rc, rows = run(["--all", "--results", "/tmp/k8g.txt"], *make_mock())
assert rc == 0 and time.monotonic() - t0 < m.TOTAL_BUDGET
print("mock7 --all elapsed=%.1fs within budget" % (time.monotonic() - t0))
print("ALL MOCK CHECKS rc=0 (not board evidence)")
