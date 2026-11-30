"""Lifetime of only the subprocess group created by Pixelwright."""

import ctypes
import os
import signal
import subprocess
from contextlib import contextmanager
from ctypes import wintypes

from .errors import PixelwrightError


class _BasicLimit(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                ("minimum_set", ctypes.c_size_t), ("maximum_set", ctypes.c_size_t), ("active_limit", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [("basic", _BasicLimit), ("io", _IoCounters), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


class _ThreadEntry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("thread_id", wintypes.DWORD),
                ("owner_pid", wintypes.DWORD), ("base_priority", wintypes.LONG),
                ("delta_priority", wintypes.LONG), ("flags", wintypes.DWORD)]


class OwnedProcessGroup:
    def __init__(self):
        self.handle = None
        self.pid = None
        if os.name != "nt":
            return
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
        self.kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self.kernel.SetInformationJobObject.restype = wintypes.BOOL
        self.kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        self.kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        self.kernel.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]
        self.kernel.Thread32First.restype = wintypes.BOOL
        self.kernel.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]
        self.kernel.Thread32Next.restype = wintypes.BOOL
        self.kernel.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenThread.restype = wintypes.HANDLE
        self.kernel.GetProcessIdOfThread.argtypes = [wintypes.HANDLE]
        self.kernel.GetProcessIdOfThread.restype = wintypes.DWORD
        self.kernel.ResumeThread.argtypes = [wintypes.HANDLE]
        self.kernel.ResumeThread.restype = wintypes.DWORD
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise PixelwrightError("tool_error", f"Cannot create owned process job: {ctypes.get_last_error()}")
        limits = _ExtendedLimit()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE，仅限本次新建作业。
        if not self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            self.close()
            raise PixelwrightError("tool_error", f"Cannot configure owned process job: {error}")

    def attach(self, process) -> None:
        self.pid = process.pid
        if os.name != "nt":
            return
        handle = self.kernel.OpenProcess(0x0100 | 0x0001, False, process.pid)
        if not handle:
            raise PixelwrightError("tool_error", f"Cannot open owned process {process.pid}: {ctypes.get_last_error()}")
        try:
            if not self.kernel.AssignProcessToJobObject(self.handle, handle):
                raise PixelwrightError("tool_error", f"Cannot attach owned process {process.pid} to cleanup job: {ctypes.get_last_error()}")
            self._resume_primary_thread(process)
        finally:
            self.kernel.CloseHandle(handle)

    def _resume_primary_thread(self, process) -> None:
        # Popen 关闭创建时的主线程句柄；只枚举并打开本次挂起进程的唯一线程。
        snapshot = self.kernel.CreateToolhelp32Snapshot(0x00000004, 0)  # TH32CS_SNAPTHREAD
        if snapshot == ctypes.c_void_p(-1).value:
            raise PixelwrightError("tool_error", f"Cannot inspect owned suspended process: {ctypes.get_last_error()}")
        matches = []
        try:
            entry = _ThreadEntry()
            entry.size = ctypes.sizeof(entry)
            found = self.kernel.Thread32First(snapshot, ctypes.byref(entry))
            while found:
                if entry.size < _ThreadEntry.owner_pid.offset + ctypes.sizeof(wintypes.DWORD):
                    raise PixelwrightError("tool_error", "Thread snapshot lacks the process-owner field.")
                if entry.owner_pid == process.pid:
                    matches.append(entry.thread_id)
                entry.size = ctypes.sizeof(entry)
                found = self.kernel.Thread32Next(snapshot, ctypes.byref(entry))
            error = ctypes.get_last_error()
            if error != 18:  # ERROR_NO_MORE_FILES 是正常枚举结束。
                raise PixelwrightError("tool_error", f"Cannot enumerate owned suspended thread: {error}")
        finally:
            self.kernel.CloseHandle(snapshot)
        if len(matches) != 1 or process.poll() is not None:
            raise PixelwrightError("tool_error", f"Expected one live suspended primary thread for owned PID {process.pid}; found {len(matches)}.")
        thread = self.kernel.OpenThread(0x0002 | 0x0800, False, matches[0])
        if not thread:
            raise PixelwrightError("tool_error", f"Cannot open owned suspended thread: {ctypes.get_last_error()}")
        try:
            if self.kernel.GetProcessIdOfThread(thread) != process.pid or process.poll() is not None:
                raise PixelwrightError("tool_error", "Suspended thread no longer belongs to the live owned process.")
            previous = self.kernel.ResumeThread(thread)
            if previous != 1:
                raise PixelwrightError("tool_error", f"Owned primary thread has unexpected previous suspend count {previous}; expected 1.")
        finally:
            self.kernel.CloseHandle(thread)

    def close(self) -> None:
        if os.name == "nt":
            if self.handle:
                self.kernel.CloseHandle(self.handle)
                self.handle = None
        elif self.pid:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.pid = None


@contextmanager
def owned_subprocess(argv, **options):
    """Keep launcher, setup and SDK child lifetimes scoped to this call."""
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000004
    else:
        options["start_new_session"] = True
    group = OwnedProcessGroup()
    process = None
    try:
        process = subprocess.Popen(argv, **options)
        group.attach(process)
        yield process
    finally:
        group.close()
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except BrokenPipeError:
                        pass
