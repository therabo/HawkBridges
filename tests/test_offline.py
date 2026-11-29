"""Deterministic tests of timing, coordinates, and safety. No desktop I/O."""

from math import ceil, floor, hypot
from types import SimpleNamespace
from unittest import TestCase, mock

import numpy as np

from origin_stick import control
from origin_stick.calibration import Profile
from origin_stick.capture import Frame, content_bounds
from origin_stick.control import Controller, State
from origin_stick.round_start import RoundStart
from origin_stick.vision import Platform, Scene, Stick


class Clock:
    def __init__(self):
        self.time = 4.0

    def now(self):
        self.time += .00002
        return self.time

    def sleep(self, duration):
        self.time += duration


class Plant:
    speed, acceleration, input_delay = 390, 235, .007

    def __init__(self, clock, fps):
        self.clock, self.step = clock, 1/fps
        self.held = False
        self.presses = []
        self.releases = []
        self.lengths = []

    def press(self, _):
        assert not self.held
        self.held = True
        self.presses.append(self.clock.time)
        return True

    def release(self):
        if self.held:
            self.held = False
            self.releases.append(self.clock.time)
            last_tick = ceil((self.releases[-1]+self.input_delay)/self.step - 1e-7)
            self.lengths.append(self.at_tick(last_tick))

    def at_tick(self, tick):
        if not self.presses:
            return 0.0
        first = ceil((self.presses[-1]+self.input_delay)/self.step - 1e-7)
        duration = max(0, (tick-first)*self.step)
        return self.speed*duration + .5*self.acceleration*duration**2


class FixtureVision:
    distances = (166, 231, 321, 479)

    def __init__(self, plant, unit):
        self.plant, self.unit = plant, unit
        self.round = 0
        self.frame = None

    def px(self, value):
        return max(1, round(value*self.unit))

    def platform(self, left, right, top):
        u = self.unit
        return Platform(left*u, right*u, top*u, (left+right)*u/2, round(12*u), (left+25)*u, (right-25)*u)

    def scene(self):
        distance = self.distances[self.round % len(self.distances)]
        rise = (18, -44, 51, -22)[self.round % 4]
        width = (102, 116, 96, 88)[self.round % 4]
        previous_width = (102, 116, 96, 88)[(self.round-1) % 4]
        current = self.platform(300-previous_width, 300, 541)
        candidate = self.platform(299+distance-width/2, 299+distance+width/2, 541+rise)
        rating = None
        if self.plant.releases and len(self.plant.releases) > self.round:
            age = self.frame.wall-self.plant.releases[-1]
            if .35 < age < .64:
                rating = "PERFECT" if abs(self.plant.lengths[-1]-hypot(distance, rise)) <= 7 else "GREAT"
        return Scene((current, candidate), (266*self.unit, 537*self.unit), current, candidate, rating)

    def update(self, frame):
        self.frame = frame
        if self.plant.releases and len(self.plant.releases) > self.round:
            if frame.wall-self.plant.releases[-1] >= .85:
                self.round += 1

    def vertical(self, pivot, prior=None):
        return self.growth_stick(self.frame, pivot, prior)

    def growth_stick(self, frame, pivot, prior):
        length = self.plant.at_tick(frame.tick)*self.unit
        if not self.plant.held or length < self.px(9):
            return None
        return Stick((pivot[0], pivot[1]-length), length, -1.57)

    def rotated(self, pivot, expected, angle):
        if len(self.plant.releases) <= self.round:
            return None
        age = self.frame.wall-self.plant.releases[-1]
        if not .08 <= age < .64:
            return None
        return Stick(pivot, self.plant.lengths[-1]*self.unit, -.60 if age < .3 else angle)


def run_case(engine_fps, capture_fps, *, unit=1., roi=True, variable=False, latency=.024, events=None):
    """Return signed release errors in 720 px coordinates from four attempts."""
    clock = Clock()
    game = Plant(clock, engine_fps)
    vision = FixtureVision(game, unit)
    window = object()
    if events is None:
        events = []

    def log(event, **info):
        events.append((event, info))
    controller = Controller(game, vision, Profile(speed=game.speed, acceleration=game.acceleration),
                            log, lambda expected: expected is window)
    next_capture = clock.time
    elapsed = 0
    sequence = (1.,) if not variable else (.61, 1.34, 1.22, .86, 1.09, .88, 2.0, .92, .78)
    with mock.patch.multiple(control, perf_counter=clock.now, sleep=clock.sleep):
        controller.start()
        for i in range(3000):
            next_capture += sequence[i % len(sequence)]/capture_fps
            planned = controller.release_plan if controller.state == State.GROWING_STICK else None
            if roi and planned and clock.time <= planned[0] < next_capture:
                clock.time = max(clock.time, planned[0])
                controller.commit_release(window)
            clock.time = max(clock.time, next_capture)
            wall = clock.time
            tick = floor((wall-latency)/game.step)
            frame = SimpleNamespace(time=tick*game.step+latency if roi else wall,
                                    tick=tick, wall=wall, capture_ms=.65 if roi else 4.,
                                    present_time=roi)
            frame.image = frame
            if roi and controller.state == State.GROWING_STICK:
                controller.observe_growth(frame, window)
            else:
                controller.observe(frame, window)
            if controller.state in (State.IDLE, State.GAME_OVER):
                break
            elapsed = sum(event == "result" for event,_ in events)
            if elapsed == len(vision.distances):
                break
        if game.held:
            controller.stop("cleanup")
    targets = [info["target_px720"] for event,info in events if event == "press"]
    errors = [actual-target for actual,target in zip(game.lengths,targets)]
    notes = [info["reason"] for event,info in events if event in ("stop","attempt_interrupted")]
    return errors, notes, elapsed


class OfflineTimingTests(TestCase):
    def test_fps_and_scale_matrix(self):
        cases = [(fps, fps, False) for fps in (24, 30, 45, 60, 75, 90, 120, 144)]
        cases += [(60, 24, False), (120, 60, False), (144, 30, False), (60, 60, True), (120, 60, True)]
        for engine, capture, variable in cases:
            for roi in (False, True):
                for scale in (.5, 1., 2.):
                    with self.subTest(engine=engine, capture=capture, variable=variable, roi=roi, scale=scale):
                        errors, notes, completed = run_case(engine, capture, unit=scale, roi=roi, variable=variable)
                        self.assertEqual(completed, 4, (errors, notes))
                        self.assertEqual(len(errors), completed)
                        self.assertFalse(notes)
                        self.assertLessEqual(max(abs(value) for value in errors), 38)

    def test_release_plan_survives_a_missing_sample(self):
        clock = Clock()
        game = Plant(clock, 60)
        vision = FixtureVision(game, 1)
        window = object()
        controller = Controller(game, vision, Profile(speed=390), lambda *args, **kwargs: None, lambda _: True)
        with mock.patch.multiple(control, perf_counter=clock.now, sleep=clock.sleep):
            game.press(window)
            controller.state = State.GROWING_STICK
            controller.active_attempt = True
            controller.press_time = 3.8
            controller.rod = None
            controller.samples = [(3.995, 175)]
            controller.growth_tick = None
            controller.onset_delay = None
            controller.release_plan = (4.005, 4.005, 3.995, 175, 390, 0, .02)
            controller.commit_release(window)
        self.assertEqual(controller.state, State.WAITING_FOR_CROSSING)
        self.assertFalse(game.held)

    def test_stable_roi_cadence_is_used_to_synchronize(self):
        for fps in (24, 30, 45, 60, 75, 90, 120, 144):
            with self.subTest(fps=fps):
                events = []
                run_case(fps, fps, events=events)
                releases = [info for event, info in events if event == "release"]
                presses = [info for event, info in events if event == "press"]
                self.assertEqual(len(releases), 4)
                self.assertEqual(len(presses), 4)
                self.assertIsNone(presses[0]["phase_tick_ms"])
                for press, release in zip(presses[1:], releases[1:]):
                    self.assertAlmostEqual(press["phase_tick_ms"], 1000/fps, places=3)
                    self.assertAlmostEqual(release["tick_ms"], 1000/fps, places=3)
                    periods = release["hold_ms"]/press["phase_tick_ms"]
                    self.assertAlmostEqual(periods, round(periods), delta=.01)

    def test_stale_release_plan_releases_the_key_and_stops(self):
        clock = Clock()
        game = Plant(clock, 60)
        window = object()
        events = []
        controller = Controller(game, FixtureVision(game, 1), Profile(speed=390),
                                lambda event, **info: events.append((event, info)), lambda _: True)
        with mock.patch.multiple(control, perf_counter=clock.now, sleep=clock.sleep):
            game.press(window)
            controller.active_attempt = True
            controller.state = State.GROWING_STICK
            controller.release_plan = (4.005, 4.005, 3.8, 175, 390, 0, .02)
            controller.commit_release(window)
        self.assertEqual(controller.state, State.IDLE)
        self.assertFalse(game.held)
        self.assertIn(("stop", {"reason": "Campione di crescita non aggiornato"}), events)

    def test_viewport_and_retry_with_negative_window_origin(self):
        bright = np.full((576, 1024, 4), 90, dtype=np.uint8)
        letterbox = np.pad(bright, ((96,96),(0,0),(0,0)))
        pillarbox = np.pad(bright, ((0,0),(128,128),(0,0)))
        self.assertEqual(content_bounds(letterbox), (0,96,1024,672))
        self.assertEqual(content_bounds(pillarbox), (128,0,1152,576))
        letterbox[12:68, 14:325, :3] = 120
        pillarbox[12:55, 14:325, :3] = 120
        self.assertEqual(content_bounds(letterbox), (0,96,1024,672))
        self.assertEqual(content_bounds(pillarbox), (128,0,1152,576))
        self.assertEqual(content_bounds(np.zeros_like(bright)), (0,0,1024,576))
        self.assertEqual(content_bounds(np.pad(bright, ((96,0),(0,0),(0,0)))), (0,0,1024,672))
        for view, size in [((0,96,1024,672),(1024,768)), ((128,0,1152,576),(1280,576))]:
            window = SimpleNamespace(rect=(-1300,-90,-1300+size[0],-90+size[1]))
            frame = Frame(bright[:,:,:3], 1., .5, 1., size, viewport=view)
            vision = SimpleNamespace(retry_button=lambda: (400.,480.), px=lambda value: value)
            scene = Scene((), None, None, None, "GAME OVER")
            finder = RoundStart()
            clicks = []

            def click(_, x, y):
                clicks.append((x,y))
                return True

            for timestamp in (1.,1.04,1.08):
                frame.time = timestamp
                finder.advance(window,frame,scene,vision,click)
            self.assertEqual(clicks, [(-1300+view[0]+400,-90+view[1]+480)])
            ready = SimpleNamespace(result=None, ready=True)
            frame.time = 1.25
            self.assertIsNone(finder.advance(window,frame,ready,vision,click))
            frame.time = 1.28
            self.assertEqual(finder.advance(window,frame,ready,vision,click), "start")
