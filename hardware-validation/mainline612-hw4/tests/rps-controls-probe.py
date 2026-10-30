#!/usr/bin/env python3
"""Ensure local HEVC compound controls retain upstream invalid-flag validation."""
import ctypes
import errno
import json
import os


class Control(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("id", ctypes.c_uint32), ("size", ctypes.c_uint32),
                ("reserved", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]


class Controls(ctypes.Structure):
    _fields_ = [("which", ctypes.c_uint32), ("count", ctypes.c_uint32),
                ("error_idx", ctypes.c_uint32), ("request_fd", ctypes.c_int32),
                ("reserved", ctypes.c_uint32), ("controls", ctypes.POINTER(Control))]


assert ctypes.sizeof(Control) == 20 and ctypes.sizeof(Controls) == 32
libc = ctypes.CDLL(None, use_errno=True)
fd = os.open("/dev/video4", os.O_RDWR | os.O_CLOEXEC)
results = []
try:
    for kind, cid, size, flags_offset in [("ST", 0x00a40900 + 408, 80, 78),
                                         ("LT", 0x00a40900 + 409, 4, 2)]:
        payload = ctypes.create_string_buffer(size)
        ctypes.c_uint16.from_buffer(payload, flags_offset).value = 0x8000
        ctrl = Control(id=cid, size=size, ptr=ctypes.addressof(payload))
        ctrls = Controls(count=1, controls=ctypes.pointer(ctrl))
        rc = libc.ioctl(fd, 0xc0205648, ctypes.byref(ctrls))
        err = ctypes.get_errno()
        assert rc == -1 and err == errno.EINVAL, (kind, rc, err)
        results.append({"control": kind, "invalid_flags": "0x8000", "errno": err, "result": "PASS"})
finally:
    os.close(fd)
print(json.dumps({"result": "PASS", "invalid_rps_controls": results}))
