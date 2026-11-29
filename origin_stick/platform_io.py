"""Active-window geometry and ordinary OS input events."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    identity: int
    title: str
    rect: tuple[int, int, int, int]


class Windows:
    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w
        from .windows_privilege import WindowsIntegrity

        self.c, self.w = c, w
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
        u, c, w = self.user, self.c, self.w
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
        if self.user.SendInput(1, self.c.byref(event), self.c.sizeof(event)) != 1:
            raise RuntimeError("SendInput non accettato dal sistema")

    def click(self, window, x, y):
        u, c = self.user, self.c
        left, top, right, bottom = window.rect
        if not (left <= x < right and top <= y < bottom) or u.GetAsyncKeyState(1) & 0x8000:
            return False
        target = u.WindowFromPoint(self.w.POINT(x, y))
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


class Mac:
    KEYS = dict(zip(
        ("space", *(f"F{i}" for i in range(1, 21))),
        (49, 122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111,
         105, 107, 113, 106, 64, 79, 80, 90),
    ))

    def __init__(self):
        import Quartz as q
        from AppKit import NSWorkspace

        self.q, self.workspace = q, NSWorkspace.sharedWorkspace()
        if not q.CGPreflightScreenCaptureAccess():
            raise RuntimeError("Serve il permesso macOS di registrazione schermo per il terminale")
        self.cached = (None, 0.0, None)

    def active(self, title):
        from time import perf_counter

        app = self.workspace.frontmostApplication()
        if app is None:
            return None
        pid, now = app.processIdentifier(), perf_counter()
        cached_pid, cached_time, cached_window = self.cached
        if pid == cached_pid and now - cached_time < 0.10:
            return cached_window
        q = self.q
        info = q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly, q.kCGNullWindowID)
        result = None
        for window in info or ():
            if window["kCGWindowOwnerPID"] != pid or window["kCGWindowLayer"] != 0:
                continue
            name = window.get("kCGWindowName") or app.localizedName() or ""
            bounds = window["kCGWindowBounds"]
            x, y, width, height = (round(bounds[k]) for k in ("X", "Y", "Width", "Height"))
            if width >= 320 and height >= 200:
                if title.search(name):
                    result = Window(window["kCGWindowNumber"], name, (x, y, x + width, y + height))
                break
        self.cached = (pid, now, result)
        return result

    def down(self, key):
        return bool(self.q.CGEventSourceKeyState(self.q.kCGEventSourceStateCombinedSessionState, self.KEYS[key]))

    def space(self, pressed):
        q = self.q
        if not q.CGPreflightPostEventAccess():
            raise RuntimeError("Serve il permesso macOS Accessibilità per il terminale")
        event = q.CGEventCreateKeyboardEvent(None, self.KEYS["space"], pressed)
        if event is None:
            raise RuntimeError("Impossibile creare l'evento tastiera")
        q.CGEventPost(q.kCGHIDEventTap, event)


class Linux:
    def __init__(self):
        from Xlib import X, XK, display, error
        from Xlib.ext import xtest

        if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
            raise RuntimeError("Il backend Linux richiede una sessione nativa X11 con EWMH")
        self.X, self.XK, self.error, self.xtest = X, XK, error, xtest
        self.display = display.Display()
        self.root = self.display.screen().root
        self.active_atom = self.display.intern_atom("_NET_ACTIVE_WINDOW")
        self.name_atom = self.display.intern_atom("_NET_WM_NAME")

    def active(self, title):
        x = self.X
        try:
            prop = self.root.get_full_property(self.active_atom, x.AnyPropertyType)
            if prop is None or not len(prop.value) or not prop.value[0]:
                return None
            window = self.display.create_resource_object("window", int(prop.value[0]))
            name = window.get_full_property(self.name_atom, x.AnyPropertyType)
            name = bytes(name.value).decode(errors="replace") if name else window.get_wm_name() or ""
            if not title.search(name):
                return None
            size = window.get_geometry()
            corner = self.root.translate_coords(window, 0, 0)
            return Window(window.id, name, (corner.x, corner.y, corner.x + size.width, corner.y + size.height))
        except self.error.BadWindow:
            return None

    def keycode(self, key):
        return self.display.keysym_to_keycode(self.XK.string_to_keysym(key))

    def down(self, key):
        code = self.keycode(key)
        keys = self.display.query_keymap()
        return bool(code and keys[code // 8] & (1 << (code % 8)))

    def space(self, pressed):
        if not self.display.has_extension("XTEST"):
            raise RuntimeError("Estensione XTEST non disponibile")
        self.xtest.fake_input(self.display, self.X.KeyPress if pressed else self.X.KeyRelease, self.keycode("space"))
        self.display.sync()


def backend():
    if sys.platform == "win32":
        return Windows()
    if sys.platform == "darwin":
        return Mac()
    if sys.platform.startswith("linux"):
        return Linux()
    raise RuntimeError(f"Sistema non supportato: {sys.platform}")


class Keyboard:
    def __init__(self, native, title, enabled):
        self.native = native
        self.title = re.compile(title, re.IGNORECASE)
        self.enabled = enabled
        self.held = False

    def active(self):
        return self.native.active(self.title)

    def input_access(self, window):
        probe = getattr(self.native, "input_access", None)
        return probe(window) if probe is not None else None

    def press(self, expected):
        if not self.enabled or self.held or self.native.down("space") or self.active() != expected:
            return False
        access = self.input_access(expected)
        if access is not None and access.blocked:
            raise RuntimeError(access.reason())
        if self.active() != expected:
            return False
        self.held = True
        self.native.space(True)
        return True

    def release(self):
        if self.held:
            self.native.space(False)
            self.held = False
