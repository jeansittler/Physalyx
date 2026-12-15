"""Run one release test process tree with a hard deadline and progress watchdog."""

import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import subprocess
import sys
import time


_RESULT = re.compile(rb"\.\.\. (?:ok|FAIL|ERROR|skipped\b.*|expected failure|unexpected success)\s*$")
_SUMMARY = re.compile(rb"(?m)^Ran [1-9]\d* tests? in [^\r\n]+\r?\n\s*OK(?: \([^\r\n]*\))?\s*\Z")
_GATE = (
    "import subprocess,sys;"
    "sys.exit(subprocess.call(sys.argv[1:]) if sys.stdin.buffer.read(1)==b'1' else 125)"
)
_CLEANUP_TIMEOUT = 5


class _JobAccounting(ctypes.Structure):
    _fields_ = [
        ("user_time", ctypes.c_int64), ("kernel_time", ctypes.c_int64),
        ("period_user_time", ctypes.c_int64), ("period_kernel_time", ctypes.c_int64),
        ("page_faults", wintypes.DWORD), ("total_processes", wintypes.DWORD),
        ("active_processes", wintypes.DWORD), ("terminated_processes", wintypes.DWORD),
    ]


def _windows_job():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, result, arguments in (
        ("CreateJobObjectW", wintypes.HANDLE, (wintypes.LPVOID, wintypes.LPCWSTR)),
        ("AssignProcessToJobObject", wintypes.BOOL, (wintypes.HANDLE, wintypes.HANDLE)),
        ("TerminateJobObject", wintypes.BOOL, (wintypes.HANDLE, wintypes.UINT)),
        ("CloseHandle", wintypes.BOOL, (wintypes.HANDLE,)),
        ("OpenProcess", wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)),
        ("WaitForSingleObject", wintypes.DWORD, (wintypes.HANDLE, wintypes.DWORD)),
        ("PeekNamedPipe", wintypes.BOOL,
         (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
          ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)),
        ("SetInformationJobObject", wintypes.BOOL,
         (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)),
        ("QueryInformationJobObject", wintypes.BOOL,
         (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
          ctypes.POINTER(wintypes.DWORD))),
    ):
        function = getattr(kernel, name)
        function.restype, function.argtypes = result, arguments
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Use natural pointer alignment.
    class Basic(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
            ("flags", wintypes.DWORD), ("min_ws", ctypes.c_size_t),
            ("max_ws", ctypes.c_size_t), ("active", wintypes.DWORD),
            ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
            ("scheduling", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("basic", Basic), ("io", ctypes.c_uint64 * 6),
            ("memory", ctypes.c_size_t * 4),
        ]

    limits = Extended()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    return kernel, job


def _drain_job(kernel, job, deadline):
    """Wait for all contained processes, not just the gate that we can wait() on."""
    accounting = _JobAccounting()
    while True:
        # JobObjectBasicAccountingInformation
        if not kernel.QueryInformationJobObject(
            job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if not accounting.active_processes:
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"{accounting.active_processes} Windows job process(es) still active")
        # Wait only while Windows reports a live process, within the cleanup budget.
        time.sleep(min(0.02, remaining))


def _process_handles(kernel, job):
    capacity = 32
    while True:
        class JobPids(ctypes.Structure):
            _fields_ = [("assigned", wintypes.DWORD), ("listed", wintypes.DWORD),
                        ("pids", ctypes.c_size_t * capacity)]

        members = JobPids()
        if kernel.QueryInformationJobObject(job, 3, ctypes.byref(members), ctypes.sizeof(members), None):
            break
        error = ctypes.get_last_error()
        if error != 234:
            raise ctypes.WinError(error)
        capacity = max(capacity * 2, members.assigned)
    handles = []
    try:
        for pid in members.pids[:members.listed]:
            handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if handle:
                handles.append(handle)
            elif ctypes.get_last_error() != 87:  # Process already gone.
                raise ctypes.WinError(ctypes.get_last_error())
        return handles
    except BaseException:
        for handle in handles:
            kernel.CloseHandle(handle)
        raise


def _read_pipe(kernel, stream):
    import msvcrt

    available = wintypes.DWORD()
    if not kernel.PeekNamedPipe(msvcrt.get_osfhandle(stream.fileno()), None, 0,
                                None, ctypes.byref(available), None):
        error = ctypes.get_last_error()
        if error in (109, 232):  # All writers have closed.
            return None
        raise ctypes.WinError(error)
    return os.read(stream.fileno(), min(available.value, 65536)) if available.value else b""


def run_tests(command, log, *, timeout=720, stall=300, require_summary=True):
    """Contain the gate before it can start tests or their descendants."""
    kernel, job = _windows_job()
    process = None
    interruption = None
    cleanup_error = None
    started = time.monotonic()
    progress = started
    pending = b""
    last_result = b""
    with log.open("wb") as output:
        try:
            process = subprocess.Popen(
                [sys.executable, "-c", _GATE, *command],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            if not kernel.AssignProcessToJobObject(job, int(process._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
            process.stdin.write(b"1")
            process.stdin.close()
            deadline = started + timeout
            while process.poll() is None:
                chunk = _read_pipe(kernel, process.stdout) or b""
                output.write(chunk)
                output.flush()
                complete = (pending + chunk).split(b"\n")
                pending = complete.pop()
                for line in complete:
                    if _RESULT.search(line):
                        progress, last_result = time.monotonic(), line
                now = time.monotonic()
                if now >= deadline:
                    interruption = f"deadline exceeded ({timeout:g} s)"
                elif now - progress >= stall:
                    interruption = f"no completed test for {stall:g} s"
                if interruption:
                    break
                time.sleep(min(0.1, deadline - now, stall - (now - progress)))
        except KeyboardInterrupt:
            interruption = "interrupted"
        finally:
            cleanup_deadline = time.monotonic() + _CLEANUP_TIMEOUT
            handles = []
            try:
                if process is not None and process.stdin and not process.stdin.closed:
                    process.stdin.close()
                handles = _process_handles(kernel, job)
                if not kernel.TerminateJobObject(job, 124):
                    raise ctypes.WinError(ctypes.get_last_error())
                for handle in handles:
                    remaining_ms = max(0, int((cleanup_deadline - time.monotonic()) * 1000))
                    if kernel.WaitForSingleObject(handle, remaining_ms) != 0:
                        raise TimeoutError("A Windows job process did not signal termination")
                _drain_job(kernel, job, cleanup_deadline)
                if process is not None:
                    process.wait(timeout=max(0, cleanup_deadline - time.monotonic()))
                    # The log itself is never inherited. EOF also confirms that
                    # late descendants have released all inherited output handles.
                    while True:
                        chunk = _read_pipe(kernel, process.stdout)
                        if chunk is None:
                            break
                        output.write(chunk)
                        if time.monotonic() >= cleanup_deadline:
                            raise TimeoutError("Windows job output pipe did not close")
                        if not chunk:
                            time.sleep(min(0.02, max(0, cleanup_deadline - time.monotonic())))
            except (OSError, subprocess.TimeoutExpired) as error:
                cleanup_error = str(error)
            finally:
                for handle in handles:
                    kernel.CloseHandle(handle)
                kernel.CloseHandle(job)  # KILL_ON_JOB_CLOSE as fallback.
                if process is not None:
                    process.stdout.close()

    elapsed = time.monotonic() - started
    if interruption or cleanup_error:
        tail = (pending or last_result).decode(errors="replace").strip()
        with log.open("a", encoding="utf-8") as output:
            if interruption:
                output.write(f"\nWatchdog: {interruption}; last test output: {tail}\n")
            if cleanup_error:
                output.write(f"\nWatchdog: Windows job cleanup unconfirmed: {cleanup_error}\n")
        if cleanup_error:
            print(f"Windows job cleanup unconfirmed after {elapsed:.1f} s. See {log}.", file=sys.stderr)
            return 125
        print(f"Tests stopped after {elapsed:.1f} s: {interruption}. See {log}.", file=sys.stderr)
        return 124
    if process.returncode:
        print(f"Tests failed after {elapsed:.1f} s. See {log}.", file=sys.stderr)
        return process.returncode
    if require_summary and not _SUMMARY.search(log.read_bytes()):
        print(f"Complete successful unittest summary missing. See {log}.", file=sys.stderr)
        return 125
    print(f"Tests passed in {elapsed:.1f} s. See {log}.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    return run_tests(
        [sys.executable, "-u", "-m", "unittest", "discover", "-s", "tests", "-v"],
        args.log,
    )


if __name__ == "__main__":
    sys.exit(main())
