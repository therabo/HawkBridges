"""Compare ordinary Windows input privileges using read-only token metadata."""

import ctypes as c
import os
from ctypes import wintypes as w
from dataclasses import dataclass


@dataclass(frozen=True)
class InputAccess:
    source: int | None
    target: int | None
    ui_access: bool

    @property
    def blocked(self):
        return (
            self.source is not None and self.target is not None
            and self.source < self.target and not self.ui_access
        )

    def reason(self):
        if not self.blocked:
            return None
        return (
            f"Windows UIPI blocca Spazio (controller {self.source:#x}, gioco {self.target:#x}). "
            "Avvia il controller con lo stesso livello di integrità del gioco."
        )


class WindowsIntegrity:
    def __init__(self, user32):
        kernel = c.WinDLL("kernel32", use_last_error=True)
        security = c.WinDLL("advapi32", use_last_error=True)

        def bind(lib, name, args, result):
            function = getattr(lib, name)
            function.argtypes, function.restype = args, result
            return function

        self.window_pid = bind(user32, "GetWindowThreadProcessId", [w.HWND, c.POINTER(w.DWORD)], w.DWORD)
        self.open_process = bind(kernel, "OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE)
        self.close = bind(kernel, "CloseHandle", [w.HANDLE], w.BOOL)
        self.open_token = bind(security, "OpenProcessToken", [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)], w.BOOL)
        self.info = bind(security, "GetTokenInformation",
                         [w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.POINTER(w.DWORD)], w.BOOL)
        self.sid_count = bind(security, "GetSidSubAuthorityCount", [c.c_void_p], c.POINTER(c.c_ubyte))
        self.sid_part = bind(security, "GetSidSubAuthority", [c.c_void_p, w.DWORD], c.POINTER(w.DWORD))
        self.source, self.ui_access = self.token(os.getpid())

    def token(self, pid):
        process = self.open_process(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return None, False
        token = w.HANDLE()
        try:
            if not self.open_token(process, 0x0008, c.byref(token)):  # TOKEN_QUERY
                return None, False
            size, access = w.DWORD(), w.DWORD()
            self.info(token, 25, None, 0, c.byref(size))  # TokenIntegrityLevel
            if not size.value:
                return None, False
            buffer = c.create_string_buffer(size.value)
            if not self.info(token, 25, buffer, size, c.byref(size)):
                return None, False
            sid = c.cast(buffer, c.POINTER(c.c_void_p))[0]
            integrity = self.sid_part(sid, self.sid_count(sid)[0] - 1)[0]
            self.info(token, 26, c.byref(access), c.sizeof(access), c.byref(size))  # TokenUIAccess
            return integrity, bool(access.value)
        finally:
            if token:
                self.close(token)
            self.close(process)

    def access(self, hwnd):
        pid = w.DWORD()
        if not self.window_pid(hwnd, c.byref(pid)):
            return InputAccess(self.source, None, self.ui_access)
        destination, _ = self.token(pid.value)
        return InputAccess(self.source, destination, self.ui_access)
