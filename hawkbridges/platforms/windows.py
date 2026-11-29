"""Read the foreground window and send guarded Win32 input."""

import ctypes as c
import os
from ctypes import wintypes as w
from dataclasses import dataclass

from . import Window


def bind(lib, name, args, result):
    function = getattr(lib, name)
    function.argtypes, function.restype = args, result
    return function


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
            f"Windows UIPI blocks Space (controller {self.source:#x}, game {self.target:#x}). "
            "Run the controller at the same integrity level as the game."
        )


class WindowsIntegrity:
    def __init__(self, user32):
        kernel = c.WinDLL("kernel32", use_last_error=True)
        security = c.WinDLL("advapi32", use_last_error=True)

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


class Windows:
    def __init__(self):
        self.user = u = c.WinDLL("user32", use_last_error=True)
        u.SetProcessDpiAwarenessContext.argtypes = [c.c_void_p]
        u.SetProcessDpiAwarenessContext(c.c_void_p(-4))
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
        u.GetClientRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
        u.ClientToScreen.argtypes = [w.HWND, c.POINTER(w.POINT)]
        u.GetAsyncKeyState.argtypes = [c.c_int]
        u.GetAsyncKeyState.restype = c.c_short
        u.MapVirtualKeyW.argtypes = [w.UINT, w.UINT]
        u.GetSystemMetrics.argtypes = [c.c_int]
        u.WindowFromPoint.argtypes = [w.POINT]
        u.WindowFromPoint.restype = w.HWND
        u.GetAncestor.argtypes = [w.HWND, w.UINT]
        u.GetAncestor.restype = w.HWND

        class Keyboard(c.Structure):
            _fields_ = [
                ("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", c.c_size_t),
            ]

        class Mouse(c.Structure):
            _fields_ = [
                ("x", w.LONG), ("y", w.LONG), ("data", w.DWORD),
                ("flags", w.DWORD), ("time", w.DWORD), ("extra", c.c_size_t),
            ]

        class Payload(c.Union):
            _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]

        class Input(c.Structure):
            _fields_ = [("type", w.DWORD), ("payload", Payload)]

        self.Input, self.Payload, self.Keyboard, self.Mouse = Input, Payload, Keyboard, Mouse
        u.SendInput.argtypes = [w.UINT, c.POINTER(Input), c.c_int]
        u.SendInput.restype = w.UINT
        self.integrity = WindowsIntegrity(u)

    def input_access(self, window):
        return self.integrity.access(window.identity)

    def active(self, title):
        u = self.user
        handle = u.GetForegroundWindow()
        name = c.create_unicode_buffer(512)
        if not handle or not u.GetWindowTextW(handle, name, len(name)):
            return None
        if not title.search(name.value):
            return None
        box, corner = w.RECT(), w.POINT()
        if not u.GetClientRect(handle, c.byref(box)) or not u.ClientToScreen(handle, c.byref(corner)):
            return None
        return Window(handle, name.value, (corner.x, corner.y, corner.x + box.right, corner.y + box.bottom))

    def down(self, key):
        return bool(self.user.GetAsyncKeyState(0x20 if key == "space" else 111 + int(key[1:])) & 0x8000)

    def space(self, pressed):
        scan = self.user.MapVirtualKeyW(0x20, 0)
        keyboard = self.Keyboard(0x20, scan, 0 if pressed else 0x0002, 0, 0)
        event = self.Input(1, self.Payload(keyboard=keyboard))
        if self.user.SendInput(1, c.byref(event), c.sizeof(event)) != 1:
            raise RuntimeError("Windows rejected the SendInput event")

    def click(self, window, x, y):
        u = self.user
        left, top, right, bottom = window.rect
        if not (left <= x < right and top <= y < bottom) or u.GetAsyncKeyState(1) & 0x8000:
            return False
        target = u.WindowFromPoint(w.POINT(x, y))
        if not target or u.GetAncestor(target, 2) != window.identity:
            return False
        access = self.input_access(window)
        if access.blocked or u.GetForegroundWindow() != window.identity:
            return False
        vx, vy, width, height = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        if not (vx <= x < vx + width and vy <= y < vy + height):
            return False
        dx = int((x-vx+.5)*65536/width)
        dy = int((y-vy+.5)*65536/height)
        move = self.Input(0, self.Payload(mouse=self.Mouse(dx, dy, 0, 0xC001, 0, 0)))
        down = self.Input(0, self.Payload(mouse=self.Mouse(0, 0, 0, 0x0002, 0, 0)))
        up = self.Input(0, self.Payload(mouse=self.Mouse(0, 0, 0, 0x0004, 0, 0)))
        events = (self.Input * 3)(move, down, up)
        accepted = u.SendInput(len(events), events, c.sizeof(self.Input))
        if accepted == 2:
            u.SendInput(1, c.byref(up), c.sizeof(self.Input))
        return accepted == len(events)
