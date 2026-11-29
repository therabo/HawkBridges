"""A translucent, non-activating Win32 toolbar for the game window."""

import ctypes as c
from ctypes import wintypes as w
from uuid import uuid4


WndProc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WindowClass(c.Structure):
    _fields_ = [
        ("style", w.UINT), ("proc", WndProc), ("extra_class", c.c_int), ("extra_window", c.c_int),
        ("instance", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE), ("brush", w.HBRUSH),
        ("menu", w.LPCWSTR), ("name", w.LPCWSTR),
    ]


class Paint(c.Structure):
    _fields_ = [
        ("dc", w.HDC), ("erase", w.BOOL), ("rect", w.RECT), ("restore", w.BOOL),
        ("update", w.BOOL), ("reserved", c.c_byte * 32),
    ]


def bind(lib, name, args, result):
    function = getattr(lib, name)
    function.argtypes, function.restype = args, result
    return function


def rgb(value):
    return int(value[0:2], 16) | (int(value[2:4], 16) << 8) | (int(value[4:6], 16) << 16)


class Overlay:
    WIDTH, HEIGHT = 370, 66
    MAIN, EXIT = (177, 13, 321, 53), (328, 13, 358, 53)
    CLEAR = rgb("010203")

    def __init__(self, user):
        gdi = c.WinDLL("gdi32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)
        self.def_proc = bind(user, "DefWindowProcW", [w.HWND, w.UINT, w.WPARAM, w.LPARAM], c.c_ssize_t)
        self.destroy = bind(user, "DestroyWindow", [w.HWND], w.BOOL)
        self.unregister = bind(user, "UnregisterClassW", [w.LPCWSTR, w.HINSTANCE], w.BOOL)
        self.set_pos = bind(user, "SetWindowPos", [w.HWND, w.HWND, *([c.c_int] * 4), w.UINT], w.BOOL)
        self.show_window = bind(user, "ShowWindow", [w.HWND, c.c_int], w.BOOL)
        self.dpi = bind(user, "GetDpiForWindow", [w.HWND], w.UINT)
        self.redraw = bind(user, "InvalidateRect", [w.HWND, c.POINTER(w.RECT), w.BOOL], w.BOOL)
        self.peek = bind(user, "PeekMessageW", [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT], w.BOOL)
        self.dispatch = bind(user, "DispatchMessageW", [c.POINTER(w.MSG)], c.c_ssize_t)
        self.begin = bind(user, "BeginPaint", [w.HWND, c.POINTER(Paint)], w.HDC)
        self.end = bind(user, "EndPaint", [w.HWND, c.POINTER(Paint)], w.BOOL)
        self.fill = bind(user, "FillRect", [w.HDC, c.POINTER(w.RECT), w.HBRUSH], c.c_int)
        self.text = bind(user, "DrawTextW", [w.HDC, w.LPCWSTR, c.c_int, c.POINTER(w.RECT), w.UINT], c.c_int)
        self.brush = bind(gdi, "CreateSolidBrush", [w.DWORD], w.HBRUSH)
        self.stock = bind(gdi, "GetStockObject", [c.c_int], w.HANDLE)
        self.select = bind(gdi, "SelectObject", [w.HDC, w.HANDLE], w.HANDLE)
        self.delete = bind(gdi, "DeleteObject", [w.HANDLE], w.BOOL)
        self.round_rect = bind(gdi, "RoundRect", [w.HDC, *([c.c_int] * 6)], w.BOOL)
        self.text_color = bind(gdi, "SetTextColor", [w.HDC, w.DWORD], w.DWORD)
        self.bk_mode = bind(gdi, "SetBkMode", [w.HDC, c.c_int], c.c_int)
        self.font = bind(gdi, "CreateFontW", [*([c.c_int] * 5), *([w.DWORD] * 8), w.LPCWSTR], w.HFONT)

        self.bounds = None
        self.scale = 1.0
        self.view = ("Pronto", "Avvia", False)
        self.actions = set()
        self.pressed = None
        self.instance = bind(kernel, "GetModuleHandleW", [w.LPCWSTR], w.HINSTANCE)(None)
        self.class_name = "OriginStickOverlay_" + uuid4().hex
        self.proc = WndProc(self.handle)
        cursor = bind(user, "LoadCursorW", [w.HINSTANCE, c.c_void_p], w.HANDLE)(None, 32512)
        register = bind(user, "RegisterClassW", [c.POINTER(WindowClass)], w.ATOM)
        if not register(c.byref(WindowClass(proc=self.proc, instance=self.instance, cursor=cursor, name=self.class_name))):
            raise c.WinError(c.get_last_error())
        create = bind(user, "CreateWindowExW", [
            w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *([c.c_int] * 4),
            w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p,
        ], w.HWND)
        flags = 0x08000000 | 0x00080000 | 0x00000080  # NOACTIVATE, LAYERED, TOOLWINDOW
        self.hwnd = create(flags, self.class_name, "Origin Stick", 0x80000000,
                           0, 0, self.WIDTH, self.HEIGHT, None, None, self.instance, None)
        if not self.hwnd:
            error = c.WinError(c.get_last_error())
            self.close()
            raise error
        layer = bind(user, "SetLayeredWindowAttributes", [w.HWND, w.DWORD, w.BYTE, w.DWORD], w.BOOL)
        if not layer(self.hwnd, self.CLEAR, 235, 3):
            error = c.WinError(c.get_last_error())
            self.close()
            raise error

    def px(self, value):
        return round(self.scale*value)

    def button_at(self, param):
        x, y = (c.c_short((param >> shift) & 0xFFFF).value for shift in (0, 16))
        for name, (left, top, right, bottom) in (("toggle", self.MAIN), ("close", self.EXIT)):
            if self.px(left) <= x < self.px(right) and self.px(top) <= y < self.px(bottom):
                return name
        return None

    def handle(self, hwnd, message, wparam, lparam):
        if message == 0x0021:  # WM_MOUSEACTIVATE
            return 3  # MA_NOACTIVATE
        if message == 0x0014:  # WM_ERASEBKGND
            return 1
        if message == 0x000F:
            self.paint(hwnd)
            return 0
        if message == 0x0201:
            self.pressed = self.button_at(lparam)
            return 0
        if message == 0x0202:
            action = self.button_at(lparam)
            if action is not None and action == self.pressed:
                self.actions.add(action)
            self.pressed = None
            return 0
        return self.def_proc(hwnd, message, wparam, lparam)

    def shape(self, dc, box, color, radius=0):
        brush = self.brush(color)
        bounds = tuple(map(self.px, box))
        try:
            if radius:
                old_brush = self.select(dc, brush)
                old_pen = self.select(dc, self.stock(8))  # NULL_PEN
                try:
                    self.round_rect(dc, *bounds, self.px(radius), self.px(radius))
                finally:
                    self.select(dc, old_pen)
                    self.select(dc, old_brush)
            else:
                self.fill(dc, c.byref(w.RECT(*bounds)), brush)
        finally:
            self.delete(brush)

    def label(self, dc, box, text, color, size, weight=400, centered=False):
        font = self.font(-self.px(size), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 4, 0, "Segoe UI")
        previous = self.select(dc, font)
        self.text_color(dc, rgb(color))
        rect = w.RECT(*map(self.px, box))
        try:
            self.text(dc, text, -1, c.byref(rect), 0x8824 | int(centered))
        finally:
            self.select(dc, previous)
            self.delete(font)

    def paint(self, hwnd):
        info = Paint()
        dc = self.begin(hwnd, c.byref(info))
        try:
            status, action, active = self.view
            self.shape(dc, (0, 0, self.WIDTH, self.HEIGHT), self.CLEAR)
            self.shape(dc, (0, 0, self.WIDTH, self.HEIGHT), rgb("384858"), 23)
            self.shape(dc, (1, 1, self.WIDTH-1, self.HEIGHT-1), rgb("101B27"), 21)
            self.shape(dc, (12, 40, 19, 47), rgb("77E6BA" if active else "9DB7CF"), 7)
            self.shape(dc, self.MAIN, rgb("2A4256" if active else "80E5BE"), 13)
            self.shape(dc, self.EXIT, rgb("233344"), 11)
            self.bk_mode(dc, 1)
            self.label(dc, (13, 10, 167, 32), "Origin Stick", "F5F8FC", 17, 650)
            self.label(dc, (24, 33, 170, 54), status, "C6D4E0", 13)
            self.label(dc, self.MAIN, action, "F4FAFF" if active else "09261E", 15, 650, True)
            self.label(dc, self.EXIT, "×", "E4EEF8", 20, 600, True)
        finally:
            self.end(hwnd, c.byref(info))

    def update(self, window, status, action, active):
        if window is None:
            if self.bounds is not None:
                self.show_window(self.hwnd, 0)
                self.bounds = None
                self.pressed = None
            return
        left, top, right, bottom = window.rect
        self.scale = max(.46, min((self.dpi(window.identity) or 96) / 96, (right-left)/810, (bottom-top)/165))
        inset = self.px(18)
        bounds = (left+inset, top+inset, self.px(self.WIDTH), self.px(self.HEIGHT))
        if bounds != self.bounds:
            if not self.set_pos(self.hwnd, c.c_void_p(-1), *bounds, 0x0050):  # NOACTIVATE | SHOWWINDOW
                raise c.WinError(c.get_last_error())
            self.bounds = bounds
            self.redraw(self.hwnd, None, False)
        view = (status, action, active)
        if view != self.view:
            self.view = view
            self.redraw(self.hwnd, None, False)

    def poll(self):
        message = w.MSG()
        while self.peek(c.byref(message), self.hwnd, 0, 0, 1):
            self.dispatch(c.byref(message))
        actions = self.actions
        self.actions = set()
        return actions

    def close(self):
        if self.hwnd:
            self.destroy(self.hwnd)
            self.hwnd = None
        self.unregister(self.class_name, self.instance)
