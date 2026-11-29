"""Select a native backend and guard Space input against focus changes."""

import re
import sys


def backend():
    if sys.platform == "win32":
        from .platforms.windows import Windows

        return Windows()
    if sys.platform == "darwin":
        from .platforms.macos import Mac

        return Mac()
    if sys.platform.startswith("linux"):
        from .platforms.x11 import X11

        return X11()
    raise RuntimeError(f"Unsupported platform: {sys.platform}")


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
