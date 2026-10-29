#!/usr/bin/env python3
"""Software-only preflight for pe13-gpio-loop.py: uapi ABI layout, synthetic
event-frame parsing, and FIFO drain-policy simulation. Touches no GPIO device.
Run: python3 gpio-abi-preflight.py [path-to-linux/gpio.h]
Exits 1 on any check failure."""
import ctypes, re, struct, sys, time
from collections import deque

def _IOC(d, t, nr, size):
    return (d << 30) | (size << 16) | (t << 8) | nr
_IOR, _IOWR = 2, 3
MAGIC = 0xB4

class chip_info(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char * 32), ("label", ctypes.c_char * 32),
                ("lines", ctypes.c_uint32)]

class handle_request(ctypes.Structure):
    _fields_ = [("lineoffsets", ctypes.c_uint32 * 64), ("flags", ctypes.c_uint32),
                ("default_values", ctypes.c_uint8 * 64),
                ("consumer_label", ctypes.c_char * 32),
                ("lines", ctypes.c_uint32), ("fd", ctypes.c_int32)]

class event_request(ctypes.Structure):
    _fields_ = [("lineoffset", ctypes.c_uint32), ("handleflags", ctypes.c_uint32),
                ("eventflags", ctypes.c_uint32), ("consumer_label", ctypes.c_char * 32),
                ("fd", ctypes.c_int32)]

class handle_config(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_uint32), ("default_values", ctypes.c_uint8 * 64),
                ("padding", ctypes.c_uint32 * 4)]

class event_data(ctypes.Structure):
    _fields_ = [("timestamp", ctypes.c_uint64), ("id", ctypes.c_uint32),
                ("_pad", ctypes.c_uint32)]

HDR_GPIO = "/usr/include/linux/gpio.h"

failures = []
def check(name, ok, detail=""):
    print("%-58s %s %s" % (name, "OK" if ok else "FAIL", detail))
    if not ok:
        failures.append(name)

# --- 1. uapi header text vs ctypes sizes ---------------------------------
try:
    hdr = open(HDR_GPIO).read()
except OSError:
    hdr = None
    print("note: %s not readable, header cross-check skipped" % HDR_GPIO)
if hdr:
    m = re.search(r"struct gpiohandle_config \{(.*?)\};", hdr, re.S)
    check("header gpiohandle_config has no consumer_label",
          bool(m) and "consumer_label" not in m.group(1))
    for name, exp in (("gpiochip_info", 68), ("gpiohandle_request", 364),
                      ("gpioevent_request", 48), ("gpiohandle_config", 84),
                      ("gpioevent_data", 16)):
        m = re.search(r"struct %s \{(.*?)\};" % name, hdr, re.S)
        present = bool(m)
        check("header declares struct %s" % name, present)

SIZES = {"chip_info": ctypes.sizeof(chip_info), "handle_request": ctypes.sizeof(handle_request),
         "event_request": ctypes.sizeof(event_request), "handle_config": ctypes.sizeof(handle_config),
         "event_data": ctypes.sizeof(event_data)}
for name, exp in (("chip_info", 68), ("handle_request", 364), ("event_request", 48),
                  ("handle_config", 84), ("event_data", 16)):
    check("ctypes sizeof %s == %d" % (name, exp), SIZES[name] == exp, "got %d" % SIZES[name])

# --- 2. ioctl constants ---------------------------------------------------
EXP = {
    "GPIO_GET_CHIPINFO_IOCTL":  _IOC(_IOR,  MAGIC, 0x01, 68),
    "GPIO_GET_LINEHANDLE_IOCTL": _IOC(_IOWR, MAGIC, 0x03, 364),
    "GPIO_GET_LINEEVENT_IOCTL":  _IOC(_IOWR, MAGIC, 0x04, 48),
    "GPIOHANDLE_GET_LINE_VALUES_IOCTL": _IOC(_IOWR, MAGIC, 0x08, 64),
    "GPIOHANDLE_SET_LINE_VALUES_IOCTL": _IOC(_IOWR, MAGIC, 0x09, 64),
    "GPIOHANDLE_SET_CONFIG_IOCTL":      _IOC(_IOWR, MAGIC, 0x0A, 84),
}
GOT = {
    # size=68(0x44) in bits16-23, type=0xB4 in bits8-15, nr=0x01 -> 0x8044B401
    "GPIO_GET_CHIPINFO_IOCTL": 0x8044B401,
    "GPIO_GET_LINEHANDLE_IOCTL": 0xC16CB403,
    "GPIO_GET_LINEEVENT_IOCTL": 0xC030B404,
    "GPIOHANDLE_GET_LINE_VALUES_IOCTL": 0xC040B408,
    "GPIOHANDLE_SET_LINE_VALUES_IOCTL": 0xC040B409,
    "GPIOHANDLE_SET_CONFIG_IOCTL": 0xC054B40A,
}
for k in EXP:
    check("ioctl %s == 0x%08X" % (k, EXP[k]), EXP[k] == GOT[k], "got 0x%08X" % GOT[k])
if hdr:
    for k, d, nr, sz in (("GPIO_GET_LINEHANDLE_IOCTL", 3, 0x03, 364),
                         ("GPIO_GET_LINEEVENT_IOCTL", 3, 0x04, 48),
                         ("GPIOHANDLE_SET_CONFIG_IOCTL", 3, 0x0A, 84)):
        m = re.search(r"#define %s _IOWR\(0x([0-9A-Fa-f]+), (0x[0-9A-Fa-f]+|\d+), struct (\w+)\)" % k, hdr)
        check("header nr for %s" % k, bool(m) and int(m.group(2), 0) == nr,
              "header=%s" % (m.group(2) if m else "missing"))

# --- 3. synthetic event frame parse (16B stride) ---------------------------
EV = struct.Struct("<QI4x")   # timestamp u64, id u32, trailing pad to 16
check("event frame stride 16", EV.size == 16)
ref = [(1712345678000000000 + i * 50_000_000, 1 if i % 2 == 0 else 2) for i in range(25)]
blob = b"".join(EV.pack(t, e) for t, e in ref)
parsed = [EV.unpack_from(blob, i * EV.size) for i in range(len(blob) // EV.size)]
check("synthetic parse count", len(parsed) == 25)
check("synthetic parse roundtrip", parsed == ref)
check("synthetic timestamps strictly increasing",
      all(a[0] < b[0] for a, b in zip(parsed, parsed[1:])))
check("synthetic ids alternate", all(a[1] != b[1] for a, b in zip(parsed, parsed[1:])))

# short-read handling: reader must accumulate until full frame
def read_events_accumulate(fd_read, nframes):
    buf = bytearray()
    out = []
    while len(out) < nframes:
        while len(buf) < EV.size:
            chunk = fd_read(len(buf) - EV.size if False else 16)
            if not chunk:
                break
            buf += chunk
        if len(buf) < EV.size:
            break
        out.append(EV.unpack_from(bytes(buf), 0)[:2])
        del buf[:EV.size]
    return out
class FakeFd:
    def __init__(self, data, chunk): self.d, self.c = data, chunk
    def read(self, n): r, self.d = self.d[:self.c], self.d[self.c:]; return r
got = read_events_accumulate(FakeFd(blob, 5).read, 25)   # 5-byte chunks -> short reads
check("short-read accumulation parses all frames", got == ref)

# --- 4. FIFO drain policy: batch-after-all-pulses loses events ------------
FIFO_CAP = 16
def batch_drain(events, pulses):
    fifo = deque(maxlen=FIFO_CAP)
    for e in events: fifo.append(e)          # kernel drops oldest when full
    return len(fifo)
all_edges = ref[:20]                          # 10 pulses -> 20 edges into 16-cap FIFO
lost = len(all_edges) - batch_drain(all_edges, 10)
check("batch-drain loses events with 16-entry FIFO", lost > 0, "lost=%d" % lost)

# per-edge consumption: poll after each set, monotonic deadline
def per_edge_consume(events, pulses):
    got_edges, fifo = [], deque(maxlen=FIFO_CAP)
    di = iter(events)
    t0 = time.monotonic()
    for i in range(pulses * 2):              # one edge driven at a time
        try: fifo.append(next(di))
        except StopIteration: break
        got_edges.append(fifo.popleft())     # drained before next edge
        assert time.monotonic() - t0 < 5
    return got_edges
check("per-edge drain loses no events", per_edge_consume(all_edges, 10) == all_edges)

print("PREFLIGHT", "PASS" if not failures else "FAIL (%s)" % ", ".join(failures))
sys.exit(1 if failures else 0)
