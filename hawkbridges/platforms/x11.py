"""Track the active X11 window and send XTEST keyboard events."""

import os

from . import Window


class X11:
    def __init__(self):
        from Xlib import X, XK, display, error
        from Xlib.ext import xtest

        if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
            raise RuntimeError("The Linux backend requires a native X11 session with EWMH")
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
            raise RuntimeError("The XTEST extension is unavailable")
        self.xtest.fake_input(self.display, self.X.KeyPress if pressed else self.X.KeyRelease, self.keycode("space"))
        self.display.sync()
