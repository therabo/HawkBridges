"""Screen-space game objects and target geometry."""

from dataclasses import dataclass
from math import atan2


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


def target_geometry(scene):
    x, y = scene.pivot
    tx, ty = scene.next.target
    return tx - x, ty - y, atan2(ty - y, tx - x)


def scene_stable(a, b, epsilon):
    if not (a and b and a.ready and b.ready):
        return False
    ap, bp = (*a.pivot, *a.next.target, *a.player), (*b.pivot, *b.next.target, *b.player)
    return max(abs(x - y) for x, y in zip(ap, bp)) <= epsilon
