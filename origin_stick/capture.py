import sys
from dataclasses import dataclass
from time import perf_counter

import cv2
import numpy as np
from mss import MSS
from mss.exception import ScreenShotError


@dataclass
class Frame:
    image: np.ndarray
    time: float
    capture_ms: float
    scale: float
    size: tuple[int, int]
    present_time: bool = False
    viewport: tuple[int, int, int, int] | None = None


@dataclass
class GrowthFrame:
    pixels: np.ndarray
    time: float
    capture_ms: float
    analysis_scale: float


def symmetric_bands(lines):
    """Find matching near-black bands at the two ends of an image axis."""
    count, across = lines.shape[:2]
    # Sampling away from the upper-left corner keeps the toolbar from
    # interrupting black-band detection on either axis.
    columns = np.linspace(across*.54, across*.83, 24, dtype=int)
    edges = lines[[2, count-3]][:, columns, :3]
    if not np.all(np.max(edges, axis=2) <= 12):
        return 0, count
    visible = np.count_nonzero(np.max(lines[:, columns, :3], axis=2) > 12, axis=1) >= 3
    bright = np.flatnonzero(visible)
    if not len(bright):
        return 0, count
    start, end = int(bright[0]), int(bright[-1] + 1)
    other = count-end
    if min(start, other) < max(6, round(.013*count)) or abs(start-other) > max(3, round(.013*count)):
        return 0, count
    if end-start < .40*count:
        return 0, count
    return start, end


def content_bounds(pixels):
    top, bottom = symmetric_bands(pixels)
    left, right = symmetric_bands(np.swapaxes(pixels[top:bottom], 0, 1))
    return left, top, right, bottom


class Capture:
    def __init__(self, width=1280, mode="auto"):
        self.width = width
        self.mss = MSS()
        self.dx = None
        self.name = "MSS"
        if mode != "mss" and sys.platform == "win32" and len(self.mss.monitors) == 2:
            try:
                import dxcam

                self.dx = dxcam.create(output_color="BGRA")
                self.name = "DXGI"
            except (ImportError, OSError, RuntimeError):
                if mode == "dxgi":
                    self.mss.close()
                    raise
        if mode == "dxgi" and self.dx is None:
            self.mss.close()
            raise RuntimeError("DXGI richiede Windows e un monitor singolo in questa implementazione")

    def close(self):
        if self.dx is not None:
            self.dx.release()
        self.mss.close()

    def dxgi_time(self, start, end):
        # DXcam 0.3 exposes the present time on its DXGI duplicator in one-shot
        # mode. Keep the capture midpoint if this version supplies no QPC time.
        stamp = getattr(getattr(self.dx, "_duplicator", None), "latest_frame_time", None)
        if isinstance(stamp, (int, float)) and end-.25 <= stamp <= end:
            return stamp, True
        return (start+end)/2, False

    def growth(self, window, reference, pivot):
        left, top, _, _ = window.rect
        native_width, native_height = reference.size
        vx, vy, vr, vb = reference.viewport or (0, 0, native_width, native_height)
        height, width = reference.image.shape[:2]
        sx, sy = (vr-vx)/width, (vb-vy)/height
        x, y = round(pivot[0]*sx), round(pivot[1]*sy)
        margin = max(3, round(7*height/720*sx))
        if not 0 <= x < vr-vx or not 1 <= y <= vb-vy:
            return None
        virtual = self.mss.monitors[0]
        x0, y0 = left-virtual["left"]+vx, top-virtual["top"]+vy
        region = (x0+max(0, x-margin), y0, x0+min(vr-vx, x+margin+1), y0+y)
        start = perf_counter()
        pixels = self.dx.grab(region=region, copy=False, new_frame_only=True)
        end = perf_counter()
        if pixels is None:
            return None
        stamp, _ = self.dxgi_time(start, end)
        return GrowthFrame(pixels, stamp, (end-start)*1000, 1/sy)

    def read(self, window):
        left, top, right, bottom = window.rect
        virtual = self.mss.monitors[0]
        if (
            right - left < 320 or bottom - top < 200
            or left < virtual["left"] or top < virtual["top"]
            or right > virtual["left"] + virtual["width"] or bottom > virtual["top"] + virtual["height"]
        ):
            raise ValueError("La finestra deve essere interamente visibile sul desktop")
        start = perf_counter()
        if self.dx is None:
            pixels = np.asarray(self.mss.grab(window.rect))
        else:
            roi = (left-virtual["left"], top-virtual["top"], right-virtual["left"], bottom-virtual["top"])
            pixels = self.dx.grab(region=roi, copy=False, new_frame_only=False)
            if pixels is None:
                raise ScreenShotError("DXGI non ha restituito un fotogramma")
        end = perf_counter()
        height, width = pixels.shape[:2]
        x0, y0, x1, y1 = content_bounds(pixels)
        content_width, content_height = x1-x0, y1-y0
        pixels = pixels[y0:y1, x0:x1]
        scale = min(self.width / content_width, 1.0)
        if scale < 1.0:
            pixels = cv2.resize(pixels, (self.width, round(content_height * scale)), interpolation=cv2.INTER_AREA)
        bgr = cv2.cvtColor(pixels, cv2.COLOR_BGRA2BGR)
        stamp, timed = self.dxgi_time(start, end) if self.dx is not None else ((start+end)/2, False)
        view = None if (width, height) == (content_width, content_height) else (x0, y0, x1, y1)
        return Frame(bgr, stamp, (end - start) * 1000, scale, (width, height), timed, view)
