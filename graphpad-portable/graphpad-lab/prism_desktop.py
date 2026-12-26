#!/usr/bin/env python3
"""A private Windows desktop for Prism.

Prism shows its main window, dialogs and progress tips even when it is started
hidden.  Moving them away afterwards is always too late: they flash and take
the keyboard focus.  So Prism runs on a desktop object of its own, which is
never displayed.  Windows can be listed and can receive messages only from a
thread on the same desktop; ``hidden`` puts the calling thread there.

If Windows refuses the desktop, Prism runs on the user's desktop as before,
and ``problem`` says why.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as wt
import msvcrt
import os
import subprocess
import sys
import tempfile
import threading
from typing import Iterator, Sequence

_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_u32.CreateDesktopW.argtypes = [wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
_u32.CreateDesktopW.restype = wt.HANDLE
_u32.GetThreadDesktop.argtypes = [wt.DWORD]
_u32.GetThreadDesktop.restype = wt.HANDLE
_u32.SetThreadDesktop.argtypes = [wt.HANDLE]
_u32.SetThreadDesktop.restype = wt.BOOL
_k32.GetCurrentThreadId.restype = wt.DWORD


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
        ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
        ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
        ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD), ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE), ("hStdError", wt.HANDLE),
    ]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


_k32.CreateProcessW.argtypes = [
    wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD, ctypes.c_void_p, wt.LPCWSTR,
    ctypes.POINTER(_STARTUPINFOW), ctypes.POINTER(_PROCESS_INFORMATION),
]
_k32.CreateProcessW.restype = wt.BOOL
_k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
_k32.WaitForSingleObject.restype = wt.DWORD
_k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
_k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
_k32.CloseHandle.argtypes = [wt.HANDLE]

NAME = f"PrismMCP_{os.getpid()}"
problem: str | None = None
_handle: int | None = None
_guard = threading.Lock()


def _desktop() -> int | None:
    global _handle, problem
    with _guard:
        if _handle is None and problem is None:
            _handle = _u32.CreateDesktopW(NAME, None, None, 0, 0x01FF, None)  # all desktop rights
            if not _handle:
                _give_up(f"CreateDesktop failed ({ctypes.get_last_error()})")
        return _handle if problem is None else None


def _give_up(reason: str) -> None:
    global problem
    problem = reason + "; Prism windows may appear on the user's desktop"
    print(f"[graphpad-prism-local] {problem}", file=sys.stderr, flush=True)


def enter_thread() -> int | None:
    """Put the calling thread on the private desktop; returns the former one."""
    desktop = _desktop()
    if desktop is None:
        return None
    former = _u32.GetThreadDesktop(_k32.GetCurrentThreadId())
    if not _u32.SetThreadDesktop(desktop):
        _give_up(f"SetThreadDesktop failed ({ctypes.get_last_error()})")
        return None
    return former


@contextlib.contextmanager
def hidden() -> Iterator[None]:
    former = enter_thread()
    try:
        yield
    finally:
        if former:
            _u32.SetThreadDesktop(former)


class Process:
    """The part of ``subprocess.Popen`` that the bridge uses."""

    def __init__(self, handle: int, pid: int) -> None:
        self._handle, self.pid, self.returncode = handle, pid, None

    def poll(self) -> int | None:
        if self.returncode is None and _k32.WaitForSingleObject(self._handle, 0) == 0:
            code = wt.DWORD()
            _k32.GetExitCodeProcess(self._handle, ctypes.byref(code))
            self.returncode = int(code.value)
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if _k32.WaitForSingleObject(self._handle, 0xFFFFFFFF if timeout is None else int(timeout * 1000)) != 0:
            raise subprocess.TimeoutExpired("process", timeout or 0)
        return int(self.poll() or 0)

    def kill(self) -> None:
        if self.poll() is None:
            _k32.TerminateProcess(self._handle, 1)

    def __del__(self) -> None:
        if self._handle:
            _k32.CloseHandle(self._handle)
            self._handle = 0


started: set[int] = set()  # pids of every program this process started here; any other Prism is someone else's


def spawn(cmdline: str, stdout: int | None = None, stderr: int | None = None) -> Process:
    """Start a program, hidden, on the private desktop.  stdout, stderr: file numbers."""
    si = _STARTUPINFOW()
    si.cb = ctypes.sizeof(si)
    si.dwFlags = 0x1  # STARTF_USESHOWWINDOW with SW_HIDE (0)
    if _desktop() is not None:
        si.lpDesktop = "WinSta0\\" + NAME
    inherit = stdout is not None
    if inherit:
        si.dwFlags |= 0x100  # STARTF_USESTDHANDLES
        for number in (stdout, stderr):
            os.set_inheritable(number, True)
        si.hStdOutput, si.hStdError = msvcrt.get_osfhandle(stdout), msvcrt.get_osfhandle(stderr)
    info = _PROCESS_INFORMATION()
    line = ctypes.create_unicode_buffer(cmdline)
    if not _k32.CreateProcessW(None, line, None, None, inherit, 0x08000000, None, None, ctypes.byref(si), ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    _k32.CloseHandle(info.hThread)
    started.add(int(info.dwProcessId))
    return Process(info.hProcess, int(info.dwProcessId))


def run(args: Sequence[str], timeout: float) -> tuple[int, bytes, bytes]:
    """Run a console program on the private desktop: exit code, stdout, stderr."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = spawn(subprocess.list2cmdline(args), out.fileno(), err.fileno())
        try:
            code = proc.wait(timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise
        out.seek(0), err.seek(0)
        return code, out.read(), err.read()
