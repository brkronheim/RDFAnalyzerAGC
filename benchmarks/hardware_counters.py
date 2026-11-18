"""Optional Linux/x86-64 own-thread user-space counters; no sampling or sysctl edits.

Uses the stable perf_event_open UAPI (perf_event_attr v0, 64 bytes). Descriptors
are disabled until start(), grouped, not inherited, and closed on all paths.
No ROOT/Numba dependency and no per-event callback.
"""
import ctypes
import fcntl
import os
import platform
import struct

EVENTS = (('cycles', 0), ('instructions', 1), ('reference_cycles', 9),
          ('branches', 4), ('branch_misses', 5), ('cache_misses', 3))


class ThreadHardwareCounters:
    def __init__(self):
        if platform.system() != 'Linux' or platform.machine() != 'x86_64':
            raise NotImplementedError('hardware diagnostic supports Linux/x86-64 only')
        self._fds = []
        self._running = False
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        try:
            for _, config in EVENTS:
                attr = ctypes.create_string_buffer(64)
                # GROUP | TOTAL_TIME_ENABLED | TOTAL_TIME_RUNNING. Exclude kernel
                # and hypervisor; pid=0/cpu=-1 observes only this calling thread.
                struct.pack_into('IIQQQQQ', attr, 0, 0, 64, config, 0, 0, 1|2|8, 1|32|64)
                fd = libc.syscall(298, ctypes.byref(attr), 0, -1,
                                  self._fds[0] if self._fds else -1, 8)  # CLOEXEC
                if fd < 0:
                    error = ctypes.get_errno()
                    raise OSError(error, 'perf_event_open: '+os.strerror(error))
                self._fds.append(fd)
        except BaseException:
            self.close()
            raise

    def start(self):
        if not self._fds or self._running:
            raise RuntimeError('counter group is closed or already running')
        fcntl.ioctl(self._fds[0], 0x2403, 1)  # RESET, group
        fcntl.ioctl(self._fds[0], 0x2400, 1)  # ENABLE, group
        self._running = True

    def stop(self):
        if not self._running:
            raise RuntimeError('counter group is not running')
        fcntl.ioctl(self._fds[0], 0x2401, 1)  # DISABLE, group
        self._running = False
        data = os.read(self._fds[0], 8*(3+len(EVENTS)))
        if len(data) != 8*(3+len(EVENTS)):
            raise RuntimeError('short grouped counter read')
        number, enabled, running, *values = struct.unpack('Q'*(3+len(EVENTS)), data)
        if number != len(EVENTS) or enabled <= 0 or running <= 0:
            raise RuntimeError('hardware group was not scheduled')
        return dict(scope='calling thread, user space, execution phase; no kernel/hypervisor/other-thread counts',
            time_enabled_ns=enabled, time_running_ns=running, coverage_fraction=running/enabled,
            raw_counts=dict(zip((name for name, _ in EVENTS), values)),
            scaling='raw counts; same group scheduling; no extrapolation')

    def close(self):
        for fd in self._fds:
            os.close(fd)
        self._fds = []
        self._running = False

    def __enter__(self):return self
    def __exit__(self, *unused):self.close()
