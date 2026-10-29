#!/usr/bin/env python3
"""Zero3W 40-pin 21<->23 loopback: PE3 <-> PE1 via standard GPIO cdev v1 ABI.

Framework notes (post-review fixes):
- gpioevent_data is 16 bytes on 64-bit ({u64,u32} + tail padding); frames are
  accumulated across short reads and parsed with a 16-byte stride.
- The v1 event FIFO holds ~16 events; every edge is drained via select() with a
  monotonic deadline immediately after it is driven, so the FIFO never fills.
- Closing a line FD does not put the hardware back to input. Every output handle
  is explicitly switched to input via GPIOHANDLE_SET_CONFIG_IOCTL before close,
  and all FDs are closed in a finally block. The monitor pin is requested as
  input BEFORE the driver pin becomes output; only one pin is ever an output.
- Level reads are done while the output handle is continuously held by this
  process (a gpioset-style release would float the line and prove nothing).

Usage: sudo python3 pe13-gpio-loop.py /dev/gpiochip0 OUT_OFF IN_OFF [pulses]
The SPI3 controller (2543000.spi) must be temporarily unbound by the caller;
this script never touches pinmux registers.
Exit code: 0 = all checks pass, 1 = result FAIL, 2 = usage/ABI error."""
import ctypes, fcntl, json, os, select, struct, sys, time

GPIOHANDLE_REQUEST_INPUT = 1
GPIOHANDLE_REQUEST_OUTPUT = 2
GPIOEVENT_REQUEST_BOTH_EDGES = 3
GPIOEVENT_EVENT_RISING_EDGE = 1
GPIOEVENT_EVENT_FALLING_EDGE = 2
PULSE_LIMIT = (1, 32)
EDGE_WAIT_S = 0.5          # per-edge drain deadline
SETTLE_S = 0.01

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

GPIO_GET_CHIPINFO_IOCTL = _IOC(_IOR, MAGIC, 0x01, 68)                    # 0x8044B401
GPIO_GET_LINEHANDLE_IOCTL = _IOC(_IOWR, MAGIC, 0x03, 364)                # 0xC16CB403
GPIO_GET_LINEEVENT_IOCTL = _IOC(_IOWR, MAGIC, 0x04, 48)                  # 0xC030B404
HANDLE_GET_VALUES_IOCTL = _IOC(_IOWR, MAGIC, 0x08, 64)                   # 0xC040B408
HANDLE_SET_LINE_VALUES_IOCTL = _IOC(_IOWR, MAGIC, 0x09, 64)              # 0xC040B409
HANDLE_SET_CONFIG_IOCTL = _IOC(_IOWR, MAGIC, 0x0A, 84)                   # 0xC054B40A
EV = struct.Struct("<QI4x")                                              # 16-byte frame

class Gpio:
    def __init__(self, chipdev, cleanup):
        self.fd = os.open(chipdev, os.O_RDONLY | os.O_CLOEXEC)
        cleanup.append(("chip", self.fd))
        info = chip_info()
        fcntl.ioctl(self.fd, GPIO_GET_CHIPINFO_IOCTL, info)
        self.lines = info.lines
        self.name = info.name.decode()

    def output(self, off, init, consumer=b"pe13-loop"):
        r = handle_request()
        r.lineoffsets[0], r.lines = off, 1
        r.flags = GPIOHANDLE_REQUEST_OUTPUT
        r.default_values[0] = 1 if init else 0
        r.consumer_label = consumer[:31]
        fcntl.ioctl(self.fd, GPIO_GET_LINEHANDLE_IOCTL, r)
        return r.fd

    def input(self, off, consumer=b"pe13-loop"):
        r = handle_request()
        r.lineoffsets[0], r.lines = off, 1
        r.flags = GPIOHANDLE_REQUEST_INPUT
        r.consumer_label = consumer[:31]
        fcntl.ioctl(self.fd, GPIO_GET_LINEHANDLE_IOCTL, r)
        return r.fd

    def events(self, off, consumer=b"pe13-loop"):
        r = event_request()
        r.lineoffset = off
        r.handleflags = GPIOHANDLE_REQUEST_INPUT
        r.eventflags = GPIOEVENT_REQUEST_BOTH_EDGES
        r.consumer_label = consumer[:31]
        fcntl.ioctl(self.fd, GPIO_GET_LINEEVENT_IOCTL, r)
        return r.fd

def set_values(chipfd, hfd, v):
    d = (ctypes.c_uint8 * 64)(1 if v else 0)
    fcntl.ioctl(hfd, HANDLE_SET_LINE_VALUES_IOCTL, d, True)

def get_value(chipfd, hfd):
    d = (ctypes.c_uint8 * 64)()
    fcntl.ioctl(hfd, HANDLE_GET_VALUES_IOCTL, d, True)
    return d[0]

def set_config_input(hfd):
    """Reconfigure a line handle to input; ioctl goes on the handle FD."""
    c = handle_config()
    c.flags = GPIOHANDLE_REQUEST_INPUT
    fcntl.ioctl(hfd, HANDLE_SET_CONFIG_IOCTL, c)

def read_event_frame(efd, deadline):
    """Accumulate one 16-byte event frame across short reads. None on timeout/EOF."""
    buf = bytearray()
    while len(buf) < EV.size:
        remain = deadline - time.monotonic()
        if remain <= 0:
            return None
        r, _, _ = select.select([efd], [], [], remain)
        if not r:
            return None
        chunk = os.read(efd, EV.size - len(buf))
        if not chunk:
            return None          # EOF: never spin on a closed/failed fd
        buf += chunk
    ts, eid = EV.unpack_from(bytes(buf), 0)[:2]
    return (ts, eid)

def drain_events(efd, deadline):
    out = []
    while True:
        ev = read_event_frame(efd, deadline)
        if ev is None:
            break
        out.append(ev)
        deadline = min(deadline, time.monotonic() + 0.05)   # contiguous batch
    return out

def phase(chip, out_off, in_off, tag, pulses, cleanup):
    res = {"phase": tag, "out": out_off, "in": in_off}
    # All handle/event fds are registered in the shared cleanup registry so
    # main's finally converts any survivor to input and closes it even if an
    # ioctl raises mid-phase.
    # Stage L: level passthrough; monitor requested as input FIRST, then the
    # driver pin as output which is held for the whole stage (never released).
    ifd = chip.input(in_off); cleanup.append(("handle-in", ifd))
    ofd = chip.output(out_off, 0); cleanup.append(("handle-out", ofd))
    set_values(chip.fd, ofd, 0); time.sleep(SETTLE_S); lo = get_value(chip.fd, ifd)
    set_values(chip.fd, ofd, 1); time.sleep(SETTLE_S); hi = get_value(chip.fd, ifd)
    set_values(chip.fd, ofd, 0); time.sleep(SETTLE_S); lo2 = get_value(chip.fd, ifd)
    res["levels"] = {"low": lo, "high": hi, "low2": lo2}
    print("%s levels (out handle held): low=%d high=%d low2=%d" % (tag, lo, hi, lo2))
    set_config_input(ofd)      # explicitly back to input before close
    os.close(ifd); cleanup.remove(("handle-in", ifd))
    os.close(ofd); cleanup.remove(("handle-out", ofd))
    # Stage E: bounded pulses; every edge drained immediately (16-entry FIFO).
    ofd = chip.output(out_off, 0); cleanup.append(("handle-out", ofd))
    time.sleep(SETTLE_S)                # settle baseline low before arming events
    efd = chip.events(in_off); cleanup.append(("events", efd))
    # Measurement window starts only after the driven baseline has been stable:
    # drain (and record) any pre-pulse transients, e.g. float glitches between
    # stage L's release and this stage's drive-low. Pulses themselves must be
    # exact; pre-window events are reported but do not fail the phase.
    time.sleep(0.03)
    pre = drain_events(efd, time.monotonic() + 0.1)
    evs = []
    for i in range(pulses):
        set_values(chip.fd, ofd, 1)
        evs += drain_events(efd, time.monotonic() + EDGE_WAIT_S)
        set_values(chip.fd, ofd, 0)
        evs += drain_events(efd, time.monotonic() + EDGE_WAIT_S)
    set_config_input(ofd)
    os.close(efd); cleanup.remove(("events", efd))
    os.close(ofd); cleanup.remove(("handle-out", ofd))
    rising = [t for t, e in evs if e == GPIOEVENT_EVENT_RISING_EDGE]
    falling = [t for t, e in evs if e == GPIOEVENT_EVENT_FALLING_EDGE]
    ev = {"total": len(evs), "rising": len(rising), "falling": len(falling),
          "pre_pulse_events": len(pre)}
    if evs:
        ev["first_ts_ns"] = evs[0][0]
        ev["last_ts_ns"] = evs[-1][0]
        mono = [t for t, _ in evs]
        ev["timestamps_strictly_increasing"] = all(a < b for a, b in zip(mono, mono[1:]))
        ev["alternating_rf"] = all(evs[i][1] != evs[i + 1][1] for i in range(len(evs) - 1))
        ev["first_ts_rising"] = evs[0][1] == GPIOEVENT_EVENT_RISING_EDGE
        highs = [f - r for r, f in zip(rising, falling) if f > r]
        ev["high_width_us"] = [round(w / 1000, 1) for w in highs]
    res["events"] = ev
    print("%s events: %s" % (tag, ev))
    return res

def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    try:
        chipdev = sys.argv[1]
        out_off, in_off = int(sys.argv[2]), int(sys.argv[3])
        pulses = int(sys.argv[4]) if len(sys.argv) > 4 else 10
    except ValueError:
        print("offsets/pulses must be integers")
        return 2
    if out_off == in_off:
        print("out/in offsets must differ")
        return 2
    if not PULSE_LIMIT[0] <= pulses <= PULSE_LIMIT[1]:
        print("pulses out of bounded range %s" % (PULSE_LIMIT,))
        return 2
    cleanup = []
    chip = None
    try:
        chip = Gpio(chipdev, cleanup)
        print("chip %s lines=%d out=%d in=%d pulses=%d"
              % (chip.name, chip.lines, out_off, in_off, pulses))
        if max(out_off, in_off) >= chip.lines:
            print("offset out of chip range")
            return 2
        results = []
        # Direction A, then B. Each phase ends with the driver pin explicitly
        # switched back to input and all its FDs closed before B starts.
        for tag, o, i in (("A", out_off, in_off), ("B", in_off, out_off)):
            results.append(phase(chip, o, i, tag, pulses, cleanup))
    finally:
        for kind, fd in cleanup:
            try:
                if kind == "handle-out":
                    set_config_input(fd)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass
        cleanup.clear()
    ok = True
    for r in results:
        lv = r["levels"]
        if not (lv["low"] == 0 and lv["high"] == 1 and lv["low2"] == 0):
            ok = False
        ev = r["events"]
        if ev["rising"] != pulses or ev["falling"] != pulses:
            ok = False
        if not (ev.get("timestamps_strictly_increasing") and ev.get("alternating_rf")
                and ev.get("first_ts_rising")):
            ok = False
    print("RESULT", "PASS" if ok else "FAIL")
    print(json.dumps(results, indent=1))
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
