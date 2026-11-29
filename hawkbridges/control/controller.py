"""State machine and closed-loop release planning."""

from collections import deque
from enum import Enum, auto
from math import ceil, cos, hypot
from statistics import median
from time import perf_counter, sleep
from typing import NamedTuple

from ..vision.geometry import scene_stable, target_geometry
from .calibration import HoldCurve, distance_in, growth_fit, local_fit, representative, time_for, visible_onset


class State(Enum):
    IDLE = auto()
    CALIBRATING = auto()
    DETECTING_PLATFORM = auto()
    CALCULATING_TARGET = auto()
    GROWING_STICK = auto()
    RELEASING_STICK = auto()
    WAITING_FOR_CROSSING = auto()
    EVALUATING_RESULT = auto()
    GAME_OVER = auto()


class ReleasePlan(NamedTuple):
    deadline: float
    visual_deadline: float
    observation: float
    length: float
    speed: float
    acceleration: float
    delay: float


class Controller:
    def __init__(self, keyboard, vision, profile, log, keep_running):
        self.keyboard, self.vision, self.profile = keyboard, vision, profile
        self.log, self.keep_running = log, keep_running
        self.state = State.IDLE
        self.scene = self.anchor = self.rod = None
        self.target = self.predicted = self.error = self.speed = None
        self.sample_period = 1/40
        self.last = None
        self.periods = deque(maxlen=16)
        self.still_since = None
        self.press_time = self.release_time = None
        self.miss = 0
        self.active_attempt = False
        self.started = None
        self.hold_curve = HoldCurve()
        self.recent_tick = None
        self.detection_wait = None
        self.reported_detection_wait = None

    def transition(self, state):
        if self.state != state:
            self.state = state
            self.log("state", value=state.name)

    def start(self):
        self.still_since = None
        self.scene = None
        self.last = None
        self.periods.clear()
        self.started = perf_counter()
        self.detection_wait = None
        self.reported_detection_wait = None
        self.transition(State.CALIBRATING)

    def stop(self, reason):
        self.keyboard.release()
        if self.active_attempt:
            self.log("attempt_interrupted", reason=reason)
            self.active_attempt = False
        self.anchor = self.rod = None
        self.still_since = None
        self.log("stop", reason=reason)
        self.transition(State.IDLE)

    def observe(self, frame, window):
        vision = self.vision
        vision.update(frame.image)
        if self.last is not None and .004 < frame.time - self.last < .25:
            self.periods.append(frame.time - self.last)
            self.sample_period = median(self.periods)
        self.last = frame.time
        previous, self.scene = self.scene, vision.scene()
        if self.scene.result == "GAME OVER":
            self.keyboard.release()
            if self.active_attempt:
                self.evaluate(False, frame.time)
            self.transition(State.GAME_OVER)
            return
        if self.state in (State.IDLE, State.GAME_OVER):
            if self.scene.pivot:
                self.rod = vision.vertical(self.scene.pivot)
            else:
                self.rod = None
            if self.scene.ready and self.profile:
                dx, dy, _ = target_geometry(self.scene)
                self.target = self.profile.target(dx / vision.unit, dy / vision.unit) * vision.unit
            return
        if self.state == State.CALIBRATING:
            if len(self.periods) >= 4 and frame.time-self.started >= .45:
                self.transition(State.DETECTING_PLATFORM)
            return
        if self.state == State.DETECTING_PLATFORM:
            self.detect(previous, frame, window)
        elif self.state == State.GROWING_STICK:
            prior = self.samples[-1][1] if self.samples else None
            self.grow(frame, window, vision.vertical(self.anchor.pivot, prior))
        elif self.state == State.WAITING_FOR_CROSSING:
            self.cross(previous, frame)

    def detect(self, previous, frame, window):
        scene, vision = self.scene, self.vision
        if (
            frame.time-self.started > 7.0 and self.detection_wait
            and self.detection_wait["reason"] != self.reported_detection_wait
        ):
            self.log("target_unavailable", **self.detection_wait)
            self.reported_detection_wait = self.detection_wait["reason"]
        if not scene_stable(previous, scene, vision.px(5)):
            self.detection_wait = dict(reason="Unstable scene or unreadable marker")
            self.still_since = None
            return
        if self.still_since is None:
            self.still_since = frame.time
        if frame.time - self.still_since < max(.105, 2.1*self.sample_period):
            return
        if not self.profile or not self.keep_running(window):
            return
        dx, dy, angle = target_geometry(scene)
        target = self.profile.target(dx/vision.unit, dy/vision.unit) * vision.unit
        # At the top edge, a visible tip and a clipped one are indistinguishable.
        if (
            dx <= vision.px(65) or target >= scene.pivot[1]
            or abs(dy) > vision.px(145)
            or not vision.px(20) < scene.pivot[0] - scene.player[0] < vision.px(50)
            or self.sample_period > .095
        ):
            self.detection_wait = dict(reason="Geometry or frame cadence out of range",
                                       dx_px720=dx/vision.unit, dy_px720=dy/vision.unit,
                                       length_px720=target/vision.unit, period_ms=self.sample_period*1000)
            return
        # Avoid arming when starting during an existing hold or crossing.
        if vision.vertical(scene.pivot) or vision.rotated(scene.pivot, hypot(dx, dy), angle):
            self.detection_wait = dict(reason="Stick already visible")
            return
        self.transition(State.CALCULATING_TARGET)
        self.anchor, self.window = scene, window
        self.angle = angle
        self.target = target
        self.hold_duration = self.hold_curve.duration(self.profile, target/vision.unit)
        self.samples = deque(maxlen=24)
        self.growth_intervals = deque(maxlen=10)
        self.last_growth_frame = None
        self.release_plan = None
        self.growth_tick = None
        self.onset_samples = []
        self.onset_delay = None
        self.growth_seen = None
        self.rotation = []
        self.final_angles = []
        self.rating = self.error = self.rod = None
        self.miss = 0
        self.speed = self.profile.speed * vision.unit
        self.predicted = 0.0
        self.phase_tick = self.recent_tick if getattr(frame, "present_time", False) else None
        if self.phase_tick is not None:
            now = perf_counter()
            phase = frame.time + self.phase_tick/2
            pressing = phase+ceil((now+.0015-phase)/self.phase_tick)*self.phase_tick
            if not self.wait_for(pressing, window):
                return
        self.press_time = perf_counter()
        self.release_time = None
        if not self.keyboard.press(window):
            self.stop("Could not press Space with the current window focus")
            return
        self.active_attempt = True
        self.log("press", command_s=self.press_time, input_ms=(perf_counter()-self.press_time)*1000,
                 target_px720=self.target/vision.unit, dx_px720=dx/vision.unit, dy_px720=dy/vision.unit,
                 yellow_width_px720=scene.next.yellow_width/vision.unit,
                 curve_hold_ms=None if self.hold_duration is None else self.hold_duration*1000,
                 phase_tick_ms=None if self.phase_tick is None else self.phase_tick*1000)
        self.transition(State.GROWING_STICK)

    def grow(self, frame, window, rod, narrow=False):
        unit = self.vision.unit
        if window != self.window or self.scene.result:
            self.stop("Scene changed while the stick was growing")
            return
        if self.scene.current is None or abs(self.scene.pivot[0] - self.anchor.pivot[0]) > 5*unit:
            self.miss += 1
        else:
            self.miss = 0
        if self.miss >= 2:
            self.stop("Stick origin could not be confirmed during growth")
            return
        if self.last_growth_frame is not None and frame.time <= self.last_growth_frame:
            return
        if narrow and self.last_growth_frame is not None and frame.time-self.last_growth_frame < .05:
            self.growth_intervals.append(frame.time-self.last_growth_frame)
        self.last_growth_frame = frame.time
        self.rod = rod
        if not self.rod:
            lost = frame.time - (self.growth_seen if self.growth_seen is not None else self.press_time)
            if lost > (max(.065, self.sample_period * 2.2) if self.samples else .34):
                self.stop("Stick growth is not visible")
            return
        if self.growth_seen is None:
            self.log("growth_detected", age_after_press_ms=(frame.time-self.press_time)*1000,
                     length_px720=self.rod.length/unit)
        self.growth_seen = frame.time
        if not self.samples or self.rod.length > self.samples[-1][1]:
            self.samples.append((frame.time, self.rod.length))
            if not self.onset_samples or (len(self.onset_samples) < 20
                                          and frame.time-self.onset_samples[0][0] <= .115):
                self.onset_samples.append(self.samples[-1])
                candidate = visible_onset(self.onset_samples, self.press_time, self.profile.acceleration*unit, unit)
                if candidate is not None:
                    self.onset_delay = candidate
        elif frame.time - self.samples[-1][0] > max(.095, 3*self.sample_period):
            self.stop("Stick length stopped changing during growth")
            return
        prior_speed = self.profile.speed * unit
        acceleration = self.profile.acceleration * unit
        self.speed, length = local_fit(self.samples, prior_speed, acceleration)
        observation = self.samples[-1][0]
        self.log("growth", frame_time=frame.time, length_px720=self.rod.length/unit,
                 speed_px720_s=self.speed/unit, capture_ms=frame.capture_ms)
        delay = self.profile.delay(self.sample_period, self.onset_delay)
        now = perf_counter()
        self.predicted = length + distance_in(now-observation+delay, self.speed, acceleration)
        travel = time_for(self.target-length, self.speed, acceleration)
        tick = None
        if self.growth_intervals:
            intervals = [
                b[0]-a[0] for a, b in zip(self.samples, list(self.samples)[1:])
                if b[1]-a[1] > 2*unit and .006 < b[0]-a[0] < .046
            ]
            if len(intervals) >= 4:
                base = median(intervals)
                tolerance = min(.0015, .085*base)
                if sum(abs(value-base) <= tolerance for value in intervals) >= .70*len(intervals):
                    tick = base
                    self.recent_tick = base
        self.growth_tick = tick
        visual_deadline = observation + travel - delay
        deadline = visual_deadline
        if self.hold_duration is not None:
            curve_deadline = self.press_time+self.hold_duration
            deadline += .68*min(.036, max(-.036, curve_deadline-visual_deadline))
        if tick is not None and self.phase_tick is not None and abs(tick-self.phase_tick) < .0008:
            duration = round((deadline-self.press_time)/self.phase_tick)*self.phase_tick
            calibrated = self.hold_curve.phase_duration(
                self.profile, self.target/unit-self.profile.bias, self.phase_tick)
            if calibrated is not None and abs(calibrated-duration) <= 1.1*self.phase_tick:
                duration = calibrated
            deadline = self.press_time+duration
        self.release_plan = ReleasePlan(deadline, visual_deadline, observation, length, self.speed, acceleration, delay)
        processing = max(0.0, now - frame.time - frame.capture_ms/2000)
        interval = min(.016, median(self.growth_intervals)) if self.growth_intervals else self.sample_period
        if deadline-now > interval + min(processing, .012):
            if now-self.press_time > 2.5:
                self.stop("Key hold duration limit")
            return
        self.commit_release(window)

    def wait_for(self, deadline, window):
        while perf_counter() < deadline:
            if not self.keep_running(window):
                return False
            remaining = deadline - perf_counter()
            if remaining > .001:
                sleep(min(remaining-.0005, .003))
        return self.keep_running(window)

    def commit_release(self, window):
        deadline, visual_deadline, observation, length, speed, acceleration, delay = self.release_plan
        unit = self.vision.unit
        if perf_counter()-observation > max(.065, 2.2*self.sample_period):
            self.stop("Stale stick growth sample")
            return
        if not self.wait_for(deadline, window):
            return
        self.transition(State.RELEASING_STICK)
        self.release_time = perf_counter()
        self.keyboard.release()
        self.release_sample = observation, length, speed, acceleration
        self.predicted = length + distance_in(self.release_time-observation+delay, speed, acceleration)
        self.log("release", command_s=self.release_time, input_ms=(perf_counter()-self.release_time)*1000,
                 predicted_px720=self.predicted/unit,
                 visual_hold_ms=(visual_deadline-self.press_time)*1000,
                 tick_ms=None if self.growth_tick is None else self.growth_tick*1000,
                 late_ms=max(0.0,(self.release_time-deadline)*1000),
                 delay_used_ms=delay*1000, onset_estimate_ms=None if self.onset_delay is None else self.onset_delay*1000,
                 hold_ms=(self.release_time-self.press_time)*1000,
                 observed_px720=self.samples[-1][1]/unit, frame_age_ms=(self.release_time-observation)*1000)
        self.still_since = None
        self.transition(State.WAITING_FOR_CROSSING)

    def observe_growth(self, frame, window):
        prior = self.samples[-1][1] if self.samples else None
        rod = self.vision.growth_stick(frame, self.anchor.pivot, prior)
        self.grow(frame, window, rod, narrow=True)

    def cross(self, previous, frame):
        scene, vision = self.scene, self.vision
        age = frame.time - self.release_time
        if age < .9 and scene.result in ("GOOD", "GREAT", "PERFECT", "OOPS"):
            if self.rating is None or self.rating == "GOOD" or scene.result == "OOPS":
                self.rating = scene.result
        if age < .62 and not self.final_angles:
            expected = representative(self.rotation) or self.predicted
            self.rod = vision.rotated(self.anchor.pivot, expected, self.angle)
            if self.rod and abs(self.rod.length - expected) < vision.px(48):
                if -1.46 < self.rod.angle < min(-.16, self.angle-.18):
                    self.rotation.append(self.rod.length)
                elif abs(self.rod.angle-self.angle) < .078:
                    self.final_angles.append(self.rod.angle)
        moved = (
            scene.ready and age > .50
            and scene.current.center < self.anchor.next.center - vision.px(23)
            and abs((scene.current.right-scene.current.left)
                    - (self.anchor.next.right-self.anchor.next.left)) <= vision.px(7)
            and abs(scene.current.right - scene.player[0] - vision.px(34)) < vision.px(15)
        )
        if moved and scene_stable(previous, scene, vision.px(4)):
            self.still_since = self.still_since or frame.time
            if frame.time - self.still_since > max(.07, 1.6*self.sample_period):
                self.evaluate(True, frame.time)
                self.still_since = None
                self.started = frame.time
                self.detection_wait = None
                self.reported_detection_wait = None
                self.transition(State.DETECTING_PLATFORM)
        else:
            self.still_since = None
        if self.rating == "OOPS" and age > .65:
            self.evaluate(False, frame.time)
            self.transition(State.GAME_OVER)
        elif age > 3.5 and self.active_attempt:
            self.stop("Crossing was not confirmed")

    def evaluate(self, success, time):
        self.transition(State.EVALUATING_RESULT)
        if self.release_time is None:
            self.log("result", success=False, rating=self.rating, error_x_px720=None,
                     time_s=None, delay_s=None)
            self.active_attempt = False
            return
        unit = self.vision.unit
        radius = representative(self.rotation)
        speed, delay, length_error = None, None, None
        fit = growth_fit(self.samples)
        if fit is not None and fit[2] <= 5*unit:
            speed = fit[0]/unit
        if radius is not None and len(self.rotation) >= 2 and max(self.rotation)-min(self.rotation) < 13*unit:
            observation, length, velocity, acceleration = self.release_sample
            delay = observation + time_for(radius/self.profile.radius_scale-length, velocity, acceleration)-self.release_time
            self.hold_curve.learn(self.profile, self.release_time-self.press_time, radius/unit)
            if self.phase_tick is not None:
                self.hold_curve.learn_phase(
                    self.profile, self.phase_tick, self.release_time-self.press_time, radius/unit)
            if self.final_angles:
                dx, _, _ = target_geometry(self.anchor)
                self.error = (radius*cos(median(self.final_angles))-dx)/unit
                length_error = (radius/self.profile.radius_scale-self.target)/unit + self.profile.bias
        prior_delay = self.profile.delay(self.sample_period, self.onset_delay)
        self.profile.learn(speed, delay, None)
        if success:
            if length_error is not None:
                compensated = (self.profile.delay(self.sample_period, self.onset_delay)-prior_delay)*self.speed/unit
                self.profile.learn(None, None, length_error-compensated)
        self.log("result", success=success, rating=self.rating, error_x_px720=self.error,
                 time_s=time-self.release_time, delay_s=delay,
                 measured_release_px720=None if radius is None else radius/unit,
                 capture_period_ms=self.sample_period*1000)
        self.active_attempt = False
