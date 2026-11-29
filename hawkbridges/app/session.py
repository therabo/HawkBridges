"""Coordinate a session without owning the vision or release algorithms."""

import signal
import sys
from time import perf_counter, sleep

import cv2
from mss.exception import ScreenShotError

from ..control.calibration import Profile
from ..control.controller import Controller, State
from ..platforms.io import Keyboard, backend
from ..ui.views import PAUSED, RETRY_CLICK_NOT_SENT, RETRY_FAILED, show_preview, update_overlay
from ..vision.capture import Capture
from ..vision.detector import Vision
from .diagnostics import RunLog
from .round_start import RETRY_CLICK_FAILED, RETRY_NOT_CONFIRMED, RoundStart


INACTIVE_STATES = (State.IDLE, State.GAME_OVER)
DURATION_LIMIT = "Duration limit"
OVERLAY_CLOSED = "Overlay closed"
RETRY_STOP_LABELS = {
    RETRY_NOT_CONFIRMED: RETRY_FAILED,
    RETRY_CLICK_FAILED: RETRY_CLICK_NOT_SENT,
}


class Session:
    def __init__(self, args):
        self.args = args
        self.log = self.capture = self.keyboard = self.overlay = self.restart = None
        self.debug = args.debug
        self.running = True
        self.armed = args.start
        self.previous_frame = self.checked_window = None
        self.last_full_capture = 0.0
        self.capture_failed_at = self.exit_reason = None
        self.key_state = dict.fromkeys((args.toggle, args.debug_key, args.quit), False)
        self.deadline = None
        if args.seconds is not None and (not args.overlay or self.armed):
            self.deadline = perf_counter() + args.seconds

    def run(self):
        args = self.args
        signal.signal(signal.SIGINT, self.handle_signal)
        signal.signal(signal.SIGTERM, self.handle_signal)
        try:
            self.log = RunLog.open(args.log, args.overlay)
            self.profile = Profile.load(args.profile) if args.auto or args.profile.is_file() else None
            self.native = backend()
            self.keyboard = Keyboard(self.native, args.title, args.auto)
            self.capture = Capture(args.width, args.capture)
            self.vision = Vision()
            if args.overlay:
                from ..ui.windows_overlay import Overlay

                self.overlay = Overlay(self.native.user)
                self.restart = RoundStart()
            self.controller = Controller(self.keyboard, self.vision, self.profile, self.log, self.keep_running)
            exit_control = "× closes overlay" if self.overlay is not None else f"{args.quit} quit"
            print(
                f"Capture: {self.capture.name}. {args.toggle} start/pause, "
                f"{args.debug_key} debug, {exit_control}.",
                flush=True,
            )
            if not args.auto:
                print("Visual analysis is active.", flush=True)
            self.log("session", capture=self.capture.name, automatic=args.auto, overlay=args.overlay)
            result = self.run_loop()
            if result:
                return result
            if self.controller.active_attempt:
                self.controller.stop("Session ended during an attempt")
            if args.save_profile and self.profile and self.log.results:
                self.profile.save(args.save_profile)
            return 0
        except (OSError, ValueError, RuntimeError, ImportError, cv2.error) as error:
            print(f"Stopped: {error}", file=sys.stderr, flush=True)
            if self.log is not None:
                self.log("error", reason=str(error), kind=type(error).__name__)
            self.exit_reason = "Error"
            return 1
        finally:
            self.close()

    def handle_signal(self, signum, _):
        self.exit_reason = signal.Signals(signum).name
        self.running = False

    def key_pressed(self, key):
        down = self.native.down(key)
        pressed = down and not self.key_state[key]
        self.key_state[key] = down
        return pressed

    def pause_automation(self, reason=PAUSED):
        self.controller.stop(reason)
        self.armed = False
        if self.overlay is not None:
            self.deadline = None

    def close_requested(self, buttons):
        if "close" in buttons:
            self.exit_reason = OVERLAY_CLOSED
        elif self.overlay is not None or not self.key_pressed(self.args.quit):
            return False
        else:
            self.exit_reason = self.args.quit
        self.running = False
        return True

    def expire_if_due(self, now):
        if self.deadline is None or now < self.deadline:
            return False
        if self.overlay is not None:
            self.pause_automation(DURATION_LIMIT)
        else:
            self.exit_reason = DURATION_LIMIT
            self.running = False
        return True

    def keep_running(self, expected):
        buttons = self.overlay.poll() if self.overlay else ()
        if self.close_requested(buttons) or not self.running:
            self.controller.stop("Stop requested")
            return False
        if self.deadline is not None and self.expire_if_due(perf_counter()):
            if not self.running:
                self.controller.stop("Stop requested")
            return False
        if self.key_pressed(self.args.toggle) or "toggle" in buttons:
            self.pause_automation()
            return False
        if self.keyboard.active() != expected:
            self.controller.stop("Window focus or dimensions changed")
            return False
        return True

    def run_loop(self):
        args, controller, capture = self.args, self.controller, self.capture
        while self.running:
            now = perf_counter()
            buttons = self.overlay.poll() if self.overlay else ()
            if self.close_requested(buttons):
                break
            if self.deadline is not None and self.expire_if_due(now):
                continue
            if self.key_pressed(args.debug_key):
                self.debug = not self.debug
                if not self.debug:
                    cv2.destroyAllWindows()
            window = self.keyboard.active()
            toggled = self.key_pressed(args.toggle) or "toggle" in buttons
            if self.handle_arming(window, toggled):
                return 2
            if window is None:
                self.handle_missing_window()
                continue

            narrow = (
                capture.dx is not None and not self.debug and self.previous_frame is not None
                and controller.state == State.GROWING_STICK and window == controller.window
            )
            plan = controller.release_plan if narrow else None
            if plan and plan.deadline - now <= .003:
                controller.commit_release(window)
                continue
            narrow = narrow and (
                now - self.last_full_capture < .12 or (plan and plan.deadline - now < .034)
            )
            frame = self.read_frame(window, narrow, now)
            if frame is None:
                continue
            if self.keyboard.active() != window:
                if controller.state not in INACTIVE_STATES:
                    controller.stop("Lost focus during capture")
                continue
            if narrow:
                controller.observe_growth(frame, window)
                continue

            processing_ms = self.observe_frame(frame, window)
            if (
                self.overlay is None and args.one_run and controller.state == State.GAME_OVER
                and (self.log.results or self.log.interrupted)
            ):
                self.exit_reason = "Round ended"
                break
            if self.debug:
                show_preview(controller, frame, processing_ms)
            if capture.dx is None or self.debug or controller.state != State.GROWING_STICK:
                sleep(max(0.0, 1 / args.fps - (perf_counter() - now)))
        return 0

    def handle_arming(self, window, toggled):
        controller, args = self.controller, self.args
        inactive = controller.state in INACTIVE_STATES
        if window and args.auto and (
            (self.armed and window.identity != self.checked_window)
            or (toggled and inactive and not self.armed)
        ):
            self.checked_window = window.identity
            access = self.keyboard.input_access(window)
            if access is not None and access.blocked:
                self.log("input_blocked", source_integrity=access.source, target_integrity=access.target)
                controller.stop(access.reason())
                if self.overlay is None:
                    self.exit_reason = "Incompatible input privileges"
                    return True
                self.armed, toggled = False, False
        if toggled and args.auto:
            if not inactive or self.armed:
                self.pause_automation()
            elif self.overlay:
                self.restart.reset()
                self.log.last_stop = None
                self.armed = True
                if args.seconds is not None:
                    self.deadline = perf_counter() + args.seconds
            elif window:
                controller.start()
                self.armed = False
            else:
                self.armed = True
                print("Waiting for the minigame window.", flush=True)
        return False

    def handle_missing_window(self):
        if self.overlay:
            self.overlay.update(None, "", "", False)
            if self.armed and self.restart.first_frame is not None:
                self.armed = False
                self.controller.stop("Lost focus while starting")
        if self.controller.state not in INACTIVE_STATES:
            self.controller.stop("Lost focus")
        if self.debug and self.previous_frame is not None:
            cv2.waitKey(1)
        sleep(.018)

    def read_frame(self, window, narrow, now):
        controller = self.controller
        try:
            if narrow:
                frame = self.capture.growth(window, self.previous_frame, controller.anchor.pivot)
            else:
                frame = self.capture.read(window)
                self.last_full_capture = now
        except (ScreenShotError, OSError, ValueError) as error:
            if self.capture_failed_at is None:
                self.log("capture_error", reason=str(error))
                self.capture_failed_at = now
            if self.keyboard.held:
                controller.stop("Screen capture is unavailable")
            if self.overlay:
                progressing = controller.state not in INACTIVE_STATES
                action = "Cancel" if self.armed else "Stop" if progressing else "Start"
                self.overlay.update(window, "Capture paused", action, self.armed or progressing)
            sleep(.10)
            return None
        if frame is None:
            sleep(.0015)
        elif self.capture_failed_at is not None:
            downtime = now - self.capture_failed_at
            self.log("capture_recovered", downtime_s=downtime)
            if controller.state in (State.CALIBRATING, State.DETECTING_PLATFORM):
                controller.started += downtime
                controller.still_since = None
            self.capture_failed_at = None
        return frame

    def observe_frame(self, frame, window):
        controller = self.controller
        previous = self.previous_frame
        if (
            previous is not None and (previous.size, previous.viewport) != (frame.size, frame.viewport)
            and controller.state not in INACTIVE_STATES
        ):
            controller.stop("Game viewport dimensions changed")
        start = perf_counter()
        controller.observe(frame, window)
        processing_ms = (perf_counter() - start) * 1000
        self.previous_frame = frame
        if self.armed:
            if self.restart:
                action = self.restart.advance(window, frame, controller.scene, self.vision, self.native.click)
                if action == "retry":
                    self.log("retry_clicked")
                elif action == "start":
                    controller.start()
                    self.armed = False
                elif action is not None:
                    controller.stop(action)
                    self.armed = False
            elif controller.scene.ready:
                controller.start()
                self.armed = False
        if self.overlay:
            stop = self.log.last_stop
            update_overlay(
                self.overlay, window, controller, self.armed, self.restart, stop,
                stop_label=RETRY_STOP_LABELS.get(stop),
            )
            if controller.state == State.GAME_OVER and not self.armed:
                self.deadline = None
        return processing_ms

    def close(self):
        if self.keyboard is not None:
            for _ in range(3):
                try:
                    self.keyboard.release()
                    break
                except RuntimeError as error:
                    print(f"Releasing Space: {error}", file=sys.stderr, flush=True)
                    sleep(.008)
        if self.capture is not None:
            self.capture.close()
        if self.overlay is not None:
            self.overlay.close()
        cv2.destroyAllWindows()
        if self.log is not None:
            self.log("exit", reason=self.exit_reason or (DURATION_LIMIT if self.args.seconds else "Exited"))
            self.log.close()
