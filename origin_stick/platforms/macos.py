"""Track the foreground macOS window and send Quartz keyboard events."""

from time import perf_counter

from . import Window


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
            raise RuntimeError("Grant Screen Recording permission to the terminal in macOS settings")
        self.cached = (None, 0.0, None)

    def active(self, title):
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
            raise RuntimeError("Grant Accessibility permission to the terminal in macOS settings")
        event = q.CGEventCreateKeyboardEvent(None, self.KEYS["space"], pressed)
        if event is None:
            raise RuntimeError("Could not create the keyboard event")
        q.CGEventPost(q.kCGHIDEventTap, event)
