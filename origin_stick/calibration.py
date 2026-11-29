"""Growth fitting and latency compensation in pixels normalized to 720 px height."""

from dataclasses import asdict, dataclass
from collections import deque
from math import hypot, isfinite, sqrt
from pathlib import Path
import json
from statistics import median

import numpy as np


def growth_fit(samples, acceleration=0.0):
    if len(samples) < 3:
        return None
    t = np.array([s[0] for s in samples], dtype=float)
    y = np.array([s[1] for s in samples], dtype=float)
    t -= t[-1]
    if t[-1] - t[0] < .028:
        return None
    y -= .5 * acceleration * t*t
    speed, at_last = np.linalg.lstsq(np.c_[t, np.ones(len(t))], y, rcond=None)[0]
    residual = float(np.sqrt(np.mean((y - (speed*t + at_last))**2)))
    return float(speed), float(at_last), residual


@dataclass
class Profile:
    speed: float
    geometry: str = "euclidean"
    radius_scale: float = 1.0
    release_ms: float | None = None
    bias: float = 0.0
    acceleration: float = 0.0
    hold_rate: float | None = None
    hold_offset: float = 0.0

    def target(self, dx, dy):
        distance = hypot(dx, dy) if self.geometry == "euclidean" else abs(dx)
        return distance / self.radius_scale + self.bias

    def delay(self, sample_period, observed_onset=None):
        if self.release_ms is None:
            inference = sample_period / 2 if observed_onset is None else observed_onset
        else:
            inference = self.release_ms / 1000
            if observed_onset is not None:
                inference = .80*inference + .20*observed_onset
        return min(max(inference, 0.0), .13)

    def learn(self, speed, pending_delay, length_error):
        if speed is not None and .55*self.speed < speed < 1.65*self.speed:
            self.speed = .82*self.speed + .18*speed
        if pending_delay is not None and 0 <= pending_delay <= .13:
            estimate = 1000*pending_delay
            self.release_ms = estimate if self.release_ms is None else .7*self.release_ms + .3*estimate
        if length_error is not None and abs(length_error) < 14:
            self.bias = min(7.0, max(-7.0, self.bias - .16*length_error))

    def save(self, path):
        target = Path(path)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        temporary.replace(target)

    @classmethod
    def load(cls, path):
        profile = cls(**json.loads(Path(path).read_text(encoding="utf-8")))
        if (
            not isfinite(profile.speed) or not 70 < profile.speed < 1200
            or profile.geometry not in ("euclidean", "horizontal")
            or not isfinite(profile.radius_scale) or not .75 < profile.radius_scale < 1.25
            or not isfinite(profile.bias) or abs(profile.bias) > 20
            or not 0 <= profile.acceleration <= 1500
            or (profile.hold_rate is not None and not 150 <= profile.hold_rate <= 900)
            or not -140 <= profile.hold_offset <= 90
            or (profile.release_ms is not None and not 0 <= profile.release_ms <= 130)
        ):
            raise ValueError("Calibration profile values are out of range")
        return profile


def local_fit(samples, speed_prior, acceleration=0.0):
    latest = samples[-1][0]
    recent = [sample for sample in samples if latest-sample[0] <= .145]
    if len(recent) < 3:
        recent = list(samples)[-3:]
    fit = growth_fit(recent, acceleration)
    if fit is None:
        return speed_prior, samples[-1][1]
    speed, last, error = fit
    if error > 6 or not .45*speed_prior <= speed <= 1.8*speed_prior:
        return speed_prior, samples[-1][1]
    weight = min(.96, .67 + .10*(len(recent)-3))
    return weight*speed + (1-weight)*speed_prior, max(last, samples[-1][1]-3)


def visible_onset(samples, press_time, acceleration, unit):
    fit = growth_fit(samples, acceleration)
    if fit is None:
        return None
    speed, length, error = fit
    if not 140*unit <= speed <= 720*unit or error > 4.5*unit:
        return None
    # Extrapolate the first visible samples back to zero length. This captures
    # command-to-image delay plus any fixed offset that cannot be seen at onset.
    discriminant = speed*speed - 2*acceleration*length
    if discriminant <= 0:
        return None
    observed = samples[-1][0] - press_time - 2*length/(speed+sqrt(discriminant))
    return min(.13, max(0.0, observed))


def distance_in(time, speed, acceleration):
    return speed*time + .5*acceleration*time*time


def time_for(distance, speed, acceleration):
    if distance <= 0:
        return distance/speed
    return 2*distance/(speed+sqrt(speed*speed+2*acceleration*distance))


class HoldCurve:
    """Use the measured duration-to-length relationship alongside the live image."""

    def __init__(self):
        self.samples = deque(maxlen=16)
        self.phase_samples = deque(maxlen=20)

    def fit(self, profile):
        rate, offset = profile.hold_rate, profile.hold_offset
        if rate is None and len(self.samples) >= 6:
            h = np.array([x for x, _ in self.samples])
            y = np.array([y for _, y in self.samples])
            if np.ptp(h) >= .18:
                rate, offset = np.polyfit(h, y, 1)
                if not 260 <= rate <= 680:
                    return None
        if rate is None:
            return None
        residual = representative([y-(rate*x+offset) for x, y in self.samples])
        correction = 0.0 if residual is None else min(8.0, max(-8.0, residual))*min(1.0, len(self.samples)/5)
        return float(rate), float(offset+correction)

    def duration(self, profile, target):
        fit = self.fit(profile)
        if fit is None or not 150 <= target <= 530:
            return None
        rate, offset = fit
        return (target-offset)/rate

    def learn(self, profile, hold, length):
        fit = self.fit(profile)
        if .32 < hold < 1.3 and (fit is None or abs(length-(fit[0]*hold+fit[1])) < 16):
            self.samples.append((hold, length))

    def phase_duration(self, profile, target, step):
        if len(self.phase_samples) < 3 or profile.hold_rate is None or not 150 <= target <= 530:
            return None
        rate = profile.hold_rate
        comparable = [
            length-rate*duration for duration, length, interval in self.phase_samples
            if abs(step-interval) < .0007
        ]
        if len(comparable) < 3:
            return None
        offset = median(comparable)
        if median(abs(value-offset) for value in comparable) > 1.8:
            return None
        return round((target-offset)/(rate*step))*step

    def learn_phase(self, profile, step, hold, length):
        if profile.hold_rate is None or not .30 < hold < 1.25:
            return
        duration = round(hold/step)*step
        if abs(duration-hold) > .002:
            return
        estimate = profile.hold_rate*duration + profile.hold_offset
        if abs(length-estimate) < max(2.2, profile.hold_rate*step*.45):
            self.phase_samples.append((duration, length, step))


def representative(values):
    if not values:
        return None
    middle = median(values)
    deviation = median(abs(v-middle) for v in values)
    limit = max(3.0, 3.5*deviation)
    return median(v for v in values if abs(v-middle) <= limit)
