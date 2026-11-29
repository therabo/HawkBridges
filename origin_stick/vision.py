"""Detect the bridge scene in screen pixels using color and shape."""

from dataclasses import dataclass
from math import atan2

import cv2
import numpy as np


@dataclass(frozen=True)
class Platform:
    left: int
    right: int
    y: int
    center: float
    yellow_width: int
    blue_left: int
    blue_right: int

    @property
    def target(self):
        return self.center, self.y - 1.0


@dataclass(frozen=True)
class Scene:
    platforms: tuple[Platform, ...]
    player: tuple[float, float] | None
    current: Platform | None
    next: Platform | None
    result: str | None

    @property
    def pivot(self):
        if self.current is None:
            return None
        return self.current.right - 1.0, self.current.y - 1.0

    @property
    def ready(self):
        return self.pivot is not None and self.next is not None and self.result is None


@dataclass(frozen=True)
class Stick:
    tip: tuple[float, float]
    length: float
    angle: float


def mask(hsv, lower, upper):
    return cv2.inRange(hsv, lower, upper)


def regions(binary):
    _, _, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    return stats[1:]


def spans(binary):
    edges = np.flatnonzero(np.diff(np.pad(np.asarray(binary, dtype=np.int8), 1)))
    return zip(edges[::2], edges[1::2])


class Vision:
    def __init__(self):
        self.image = self.hsv = None

    def update(self, image):
        self.image = image
        self.hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        self.h, self.w = image.shape[:2]
        self.unit = self.h / 720
        self._wood = None

    def px(self, units):
        return max(1, round(units * self.unit))

    def scene(self):
        result = self.banner()
        if result == "GAME OVER":
            return Scene((), None, None, None, result)
        platforms = self.platforms()
        candidates = []
        for platform in platforms:
            player = self.player_on(platform)
            if player is not None:
                candidates.append((platform, player))
        if len(candidates) != 1:
            return Scene(platforms, None, None, None, result)
        current, player = candidates[0]
        if current.right >= self.w - 1:
            return Scene(platforms, player, None, None, result)
        following = next((p for p in platforms if p.left > current.right + self.px(8)), None)
        if following is not None:
            # A missing or occluded marker must never cause a platform to be skipped.
            y = self.h - self.px(20)
            floor = mask(self.hsv[y:y+1], (11, 73, 111), (26, 139, 151))[0]
            if any(a > current.right + self.px(8) and b < following.left - self.px(5)
                   and b-a >= self.px(28) for a, b in spans(floor)):
                following = None
        return Scene(platforms, player, current, following, result)

    def platforms(self):
        y0 = round(self.h * .57)
        layer = self.hsv[y0:]
        yellow = mask(layer, (11, 66, 166), (40, 255, 255))
        found = []
        for x, yy, width, height, area in regions(yellow):
            if not (self.px(3) <= width <= self.px(28)
                    and self.px(13) <= height <= self.px(104)
                    and area >= self.px(30) * self.unit):
                continue
            center = x + (width - 1) / 2
            bottom = y0 + yy + height
            cap = self.cap(center, bottom)
            if cap is not None:
                found.append(cap)
        return tuple(sorted(set(found), key=lambda p: p.center))

    def cap(self, center, bottom):
        y0, y1 = max(0, bottom - self.px(17)), min(bottom, self.h - 2)
        x = round(center)
        margin = self.px(130)
        x0, x1 = max(0, x - margin), min(self.w, x + margin)
        strip = self.hsv[y0:y1, x0:x1]
        if strip.size == 0:
            return None
        blue = mask(strip, (99, 66, 102), (132, 250, 238))
        gold = mask(strip, (11, 64, 164), (40, 255, 255))
        brown = mask(strip, (8, 58, 39), (37, 255, 158))
        ix = x - x0
        for row in range(len(strip) - 1, -1, -1):
            if not gold[row, ix]:
                continue
            inner = next(((a, b) for a, b in spans(gold[row]) if a <= ix < b), None)
            a, b = inner
            pad, gap = self.px(23), self.px(4)
            blue_runs = [(u, v) for u, v in spans(blue[row]) if self.px(3) <= v - u <= pad]
            left = [(u, v) for u, v in blue_runs if a - gap <= v <= a + gap and u < a]
            right = [(u, v) for u, v in blue_runs if b - gap <= u <= b + gap and v > b]
            if not left or not right:
                continue
            blue_left = left[-1][0]
            blue_right = right[0][1]
            whole = brown[row].copy()
            whole[blue_left - gap if blue_left >= gap else 0:min(blue_right + gap, len(whole))] = 255
            whole = cv2.morphologyEx(whole[None, :], cv2.MORPH_CLOSE,
                                     np.ones((1, 2 * self.px(5) + 1), np.uint8))[0]
            lft, rgt = next((u, v) for u, v in spans(whole) if u <= ix < v)
            if min(blue_left - lft, rgt - blue_right) < self.px(5):
                continue
            cap_left, cap_right = lft+x0, rgt-1+x0
            if cap_left == 0:
                cap_left = min(0, round(2*center-cap_right))
            if not self.px(30) <= cap_right - cap_left + 1 <= self.px(200):
                continue
            if abs((cap_left + cap_right) / 2 - center) > self.px(5):
                continue
            left_fill = np.mean(brown[:, lft:blue_left] != 0, axis=1)
            right_fill = np.mean(brown[:, blue_right:rgt] != 0, axis=1)
            continuous = (left_fill >= .52) & (right_fill >= .52)
            top = next((u for u, v in spans(continuous) if u <= row < v and row - u >= self.px(5)), None)
            if top is None:
                continue
            # A cast shadow and a dark trim occur just above the solid brown cap.
            top_y = y0 + top
            if not self.px(6) <= y0 + row - top_y <= self.px(17):
                continue
            return Platform(cap_left, cap_right, top_y, center, b - a, blue_left+x0, blue_right-1+x0)
        return None

    def player_on(self, platform):
        x0, x1 = max(0, platform.left - self.px(34)), min(self.w, platform.right + self.px(35))
        y0, y1 = max(0, platform.y - self.px(77)), min(self.h, platform.y + self.px(5))
        pink = mask(self.hsv[y0:y1, x0:x1], (0, 36, 175), (10, 129, 255))
        for x, y, w, h, area in regions(pink):
            center = x0 + x + w / 2
            feet = y0 + y + h
            if (
                self.px(42) <= w <= self.px(95) and self.px(29) <= h <= self.px(62)
                and area >= self.px(750) * self.unit and area / (w*h) > .48
                and abs(feet - platform.y) <= self.px(10)
                and platform.left <= center <= platform.right + self.px(5)
            ):
                return center, feet
        return None

    def hud_bounds(self):
        # The results ribbon and its buttons are centered. Extra gameplay
        # visible at either side on an ultrawide screen is not part of the HUD.
        width = min(self.w, round(self.h*16/9))
        left = (self.w-width)//2
        return left, left+width

    def banner(self):
        left, right = self.hud_bounds()
        hud = self.hsv[:, left:right]
        h, w = hud.shape[:2]
        mid = hud[round(.32*h):round(.60*h), round(.28*w):round(.72*w)]
        gold = mask(mid, (9, 59, 195), (35, 255, 255))
        strong_gold = any(
            a >= self.px(180) * self.unit and hh >= self.px(20)
            for _, _, _, hh, a in regions(gold)
        )
        if strong_gold:
            if self.retry_button() is not None:
                return "GAME OVER"
            if np.mean(hud[round(.30*h), w//10:9*w//10, 2]) < 155:
                return "START"
        # The result ribbon crosses both edges, leaving the platforms visible below.
        ribbon = hud[round(.43*h):round(.57*h)]
        rows = np.concatenate((ribbon[:, w//14:w//4: max(1, w//70)],
                               ribbon[:, 3*w//4:13*w//14: max(1, w//70)]), axis=1)
        edge = ribbon[:, w//28]
        if len(rows) and np.count_nonzero(np.mean(rows[:, :, 2] < 147, axis=1) > .65) > .52 * len(rows):
            hue = np.median(edge[:, 0])
            red = mask(mid, (0, 105, 146), (10, 255, 255))
            if cv2.countNonZero(red) > 850 * self.unit**2:
                return "OOPS"
            if cv2.countNonZero(gold) > 3000 * self.unit**2 and hue < 45:
                return "PERFECT"
            if 45 <= hue < 93:
                return "GOOD"
            if 93 <= hue <= 130:
                return "GREAT"
            return "RESULT"
        if strong_gold and np.mean(hud[round(.34*h), w//10:9*w//10, 2]) < 185:
            return "START"
        return None

    def retry_button(self):
        """Return the center of the blue retry button in analysis pixels."""
        left, right = self.hud_bounds()
        width = right-left
        x0, y0 = left+round(.22*width), round(.70*self.h)
        bottom = self.hsv[y0:round(.86*self.h), x0:left+round(.57*width)]
        blue = mask(bottom, (108, 75, 94), (128, 232, 245))
        candidates = [
            (x0 + x + width/2, y0 + y + height/2) for x, y, width, height, area in regions(blue)
            if self.px(125) <= width <= self.px(410) and self.px(13) <= height <= self.px(70)
            and width/height >= 3 and area > width*height*.55
        ]
        return candidates[0] if len(candidates) == 1 else None

    def wood(self):
        if self._wood is None:
            self._wood = mask(self.hsv, (6, 53, 42), (36, 255, 136))
        return self._wood

    def vertical(self, pivot, prior=None):
        x, y = map(round, pivot)
        radius = self.px(4)
        x0, x1 = max(0, x - radius), min(self.w, x + radius + 1)
        max_length = y
        if max_length <= self.px(7):
            return None
        return self.vertical_slice(self.hsv[:y, x0:x1], pivot, 1, prior)

    def vertical_slice(self, local, pivot, scale, prior):
        wood = mask(local, (6, 53, 42), (36, 255, 136))
        gap = max(1, round(2*self.unit/scale))
        good = (np.count_nonzero(wood, axis=1) >= gap).astype(np.uint8)
        good = cv2.morphologyEx(good[:, None], cv2.MORPH_CLOSE, np.ones((2*gap+1, 1), np.uint8))[:, 0]
        height = len(local)
        for start, end in reversed(list(spans(good))):
            length = (height-start)*scale
            if length < self.px(9) or (height-end)*scale > self.px(12):
                continue
            if prior is not None and length < prior - self.px(7):
                continue
            return Stick((pivot[0], pivot[1]-length), float(length), -np.pi/2)
        return None

    def growth_stick(self, frame, pivot, prior):
        bgr = cv2.cvtColor(frame.pixels, cv2.COLOR_BGRA2BGR)
        local = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        return self.vertical_slice(local, pivot, frame.analysis_scale, prior)

    def rotated(self, pivot, expected, angle):
        x, y = pivot
        if expected < self.px(15):
            return None
        minimum = max(self.px(10), round(.70*expected))
        maximum = min(self.px(620), round(1.28*expected + self.px(14)))
        if maximum <= minimum:
            return None
        angles = np.unique(np.r_[np.linspace(-np.pi/2, min(.6, angle + .33), 220), angle])
        radii = np.arange(self.px(8), maximum, dtype=np.float32)
        cos, sin = np.cos(angles)[:, None], np.sin(angles)[:, None]
        xs, ys = x + cos*radii, y + sin*radii
        wood = self.wood()
        total = np.zeros(xs.shape, np.uint8)
        for offset in (-self.unit, 0, self.unit):
            hit = cv2.remap(wood, (xs - offset*sin).astype(np.float32), (ys + offset*cos).astype(np.float32),
                            cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
            total += (hit != 0).astype(np.uint8)
        binary = np.asarray(total >= 2, dtype=np.uint8)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((1, 2*self.px(3) + 1), np.uint8))
        lengths = np.where(binary == 0, radii[None, :], maximum).min(axis=1)
        valid = (lengths >= minimum) & (lengths <= maximum - self.px(4))
        if not valid.any():
            return None
        # Rank by continuity, preferring the known length when a platform overlaps the tip.
        scores = lengths - .68*np.abs(lengths - expected)
        i = np.argmax(np.where(valid, scores, -np.inf))
        length, theta = float(lengths[i] - .5), float(angles[i])
        return Stick((x + np.cos(theta)*length, y + np.sin(theta)*length), length, theta)


def target_geometry(scene):
    x, y = scene.pivot
    tx, ty = scene.next.target
    return tx - x, ty - y, atan2(ty - y, tx - x)


def scene_stable(a, b, epsilon):
    if not (a and b and a.ready and b.ready):
        return False
    ap, bp = (*a.pivot, *a.next.target, *a.player), (*b.pivot, *b.next.target, *b.player)
    return max(abs(x - y) for x, y in zip(ap, bp)) <= epsilon
