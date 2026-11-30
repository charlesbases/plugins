"""Win32 当前 Job 所有权、挂起启动与精确子树清理回归。"""

import ctypes
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from support import SCRATCH, scratch_case, write_json
from pixelwright.aseprite import _run
from pixelwright.contracts import PixelwrightError
from pixelwright.process import OwnedProcessGroup

HELPER = '''import json, os, subprocess, sys, tempfile, time
from pathlib import Path
root=Path(sys.argv[1]); mode=sys.argv[2]
with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=root,prefix=mode+"-",suffix=".tmp",delete=False) as marker:
 json.dump({"pid":os.getpid(),"parent":os.getppid()},marker)
 temporary=Path(marker.name)
os.replace(temporary,root/(mode+".json"))
if mode=="parent":
 subprocess.Popen([sys.executable,"-B",__file__,str(root),"child"],creationflags=subprocess.CREATE_NO_WINDOW)
if mode=="normal":
 print("owned-normal")
else:
 time.sleep(30)
'''


def membership(group, process):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    kernel.IsProcessInJob.restype = ctypes.c_int
    answer = ctypes.c_int()
    handle = kernel.OpenProcess(0x1000, False, process.pid)
    if not handle:
        raise OSError(ctypes.get_last_error(), "Cannot open owned process")
    try:
        if not kernel.IsProcessInJob(handle, group.handle, ctypes.byref(answer)):
            raise OSError(ctypes.get_last_error(), "IsProcessInJob failed")
        return bool(answer.value)
    finally:
        kernel.CloseHandle(handle)


def owned_handle_alive(handle, wait_ms):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    result = kernel.WaitForSingleObject(handle, wait_ms)
    if result not in (0, 258):
        raise OSError(ctypes.get_last_error(), "Cannot wait for retained owned process handle")
    return result == 258


def stop_owned_handle(handle):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    try:
        if owned_handle_alive(handle, 0):
            if not kernel.TerminateProcess(handle, 99):
                raise OSError(ctypes.get_last_error(), "Cannot stop owned helper")
            if owned_handle_alive(handle, 5000):
                raise AssertionError("Owned helper did not terminate during cleanup")
    finally:
        kernel.CloseHandle(handle)


@unittest.skipUnless(os.name == "nt", "Native Windows Job regression")
class ProcessTests(unittest.TestCase):
    def execute_case(self, mode, failure=None):
        with scratch_case("windows-job") as folder:
            root = Path(folder); script = root / "owned.py"; script.write_text(HELPER, encoding="utf-8")
            records, owned = [], {}
            base_python = getattr(sys, "_base_executable", sys.executable)
            environment = os.environ.copy()
            for name in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "ASEPRITE_USER_FOLDER"):
                local = root / name; local.mkdir(); environment[name] = str(local)
            sentinel = subprocess.Popen([base_python, "-B", str(script), str(root), "unrelated"], env=environment,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
            original_attach = OwnedProcessGroup.attach
            original_resume = OwnedProcessGroup._resume_primary_thread
            testcase = self

            def observe_attach(group, process):
                handle = group.kernel.OpenProcess(0x100001 | 0x1000, False, process.pid)
                testcase.assertTrue(handle)
                owned[process.pid] = handle
                testcase.assertFalse(membership(group, process))
                testcase.assertFalse((root / (mode + ".json")).exists())
                time.sleep(0.3)
                testcase.assertFalse((root / (mode + ".json")).exists(), "Application ran before owned Job association")
                records.append({"pid": process.pid, "pre_attach_current_job": False, "application_marker_absent_after_ms": 300})
                if failure == "attach":
                    raise RuntimeError("Injected failure before Job association")
                original_attach(group, process)
                testcase.assertTrue(membership(group, process))
                if mode == "parent":
                    deadline = time.monotonic() + 5
                    while not (root / "child.json").exists() and time.monotonic() < deadline:
                        time.sleep(0.02)
                    testcase.assertTrue((root / "child.json").exists())
                    child_pid = json.loads((root / "child.json").read_text())["pid"]
                    kernel = group.kernel
                    handle = kernel.OpenProcess(0x100001 | 0x1000, False, child_pid)
                    testcase.assertTrue(handle)
                    owned[child_pid] = handle
                    answer = ctypes.c_int()
                    kernel.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
                    kernel.IsProcessInJob.restype = ctypes.c_int
                    testcase.assertTrue(kernel.IsProcessInJob(handle, group.handle, ctypes.byref(answer)))
                    testcase.assertTrue(answer.value)
                    records.append({"descendant_pid": child_pid, "in_this_exact_job": True})
                    if failure == "cancel":
                        raise KeyboardInterrupt("Injected cancellation after descendant startup")
                    if failure == "error":
                        raise RuntimeError("Injected error after descendant startup")

            def observe_resume(group, process):
                testcase.assertTrue(membership(group, process))
                testcase.assertFalse((root / (mode + ".json")).exists())
                records.append({"pid": process.pid, "in_this_exact_job_before_resume": True})
                original_resume(group, process)

            try:
                with patch.object(OwnedProcessGroup, "attach", observe_attach), patch.object(OwnedProcessGroup, "_resume_primary_thread", observe_resume):
                    if failure in ("attach", "error"):
                        with self.assertRaisesRegex(RuntimeError, "Injected"):
                            _run([base_python, "-B", str(script), str(root), mode], root, environment, timeout=2)
                    elif failure == "cancel":
                        with self.assertRaises(KeyboardInterrupt):
                            _run([base_python, "-B", str(script), str(root), mode], root, environment, timeout=2)
                    elif mode == "parent":
                        with self.assertRaises(PixelwrightError) as caught:
                            _run([base_python, "-B", str(script), str(root), mode], root, environment, timeout=1)
                        self.assertEqual(caught.exception.code, "tool_error")
                        self.assertIn("timed out", str(caught.exception))
                        records.append(caught.exception.result())
                        self.assertTrue((root / "child.json").exists())
                    else:
                        result = _run([base_python, "-B", str(script), str(root), mode], root, environment)
                        self.assertEqual(result["returncode"], 0)
                        self.assertEqual(result["stdout"].strip(), "owned-normal")
                        records.append(result)
                for name in (mode, "child"):
                    path = root / (name + ".json")
                    if path.exists():
                        self.assertIn(json.loads(path.read_text())["pid"], owned)
                for pid, handle in owned.items():
                    started = time.monotonic()
                    self.assertFalse(owned_handle_alive(handle, 2000), f"Owned PID {pid} remains alive after bounded wait")
                    records.append({"pid": pid, "terminated": True, "wait_seconds": round(time.monotonic() - started, 4)})
                self.assertIsNone(sentinel.poll(), "Unrelated sentinel was terminated")
            finally:
                for handle in owned.values():
                    stop_owned_handle(handle)
                if sentinel.poll() is None:
                    sentinel.terminate()
                sentinel.wait(timeout=5)
                write_json(SCRATCH / ("process-" + mode + "-" + str(failure) + ".json"), records)

    def test_application_starts_only_after_exact_job_association(self):
        self.execute_case("normal")

    def test_timeout_ends_parent_and_descendant_not_unrelated_process(self):
        self.execute_case("parent")

    def test_cancellation_ends_owned_subtree(self):
        self.execute_case("parent", "cancel")

    def test_error_ends_owned_subtree(self):
        self.execute_case("parent", "error")

    def test_attach_failure_never_executes_application(self):
        self.execute_case("normal", "attach")
