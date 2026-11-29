"""Parse launch options and dispatch the session or input check."""

import argparse
import re
import sys
from pathlib import Path
from time import perf_counter, sleep

import cv2

from .application import Session
from .platform_io import Keyboard, backend


DEFAULT_TITLE = r"Seven\s*Deadly\s*Sins"


def default_profile_path():
    # Retain the working-directory default for existing installations.
    legacy = Path("profilo.json")
    return legacy if legacy.is_file() else Path("config/profile.json")


def args_from_cli():
    parser = argparse.ArgumentParser(description="Visual controller for the Origin bridge minigame")
    parser.add_argument("--auto", action="store_true", help="enable automatic input")
    parser.add_argument("--overlay", action="store_true", help="show the Windows overlay with automatic Retry")
    parser.add_argument("--check-input", action="store_true", help="check Windows input privileges without sending keystrokes")
    parser.add_argument("--start", action="store_true", help="start when a round is ready")
    parser.add_argument("--one-run", action="store_true", help="exit terminal mode at the first round end after an attempt")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--title", default=DEFAULT_TITLE, help="regular expression for the window title")
    parser.add_argument("--profile", type=Path, default=default_profile_path())
    parser.add_argument("--save-profile", type=Path, help="save session calibration to another profile")
    parser.add_argument("--log", type=Path, help="new JSONL file for session events and metrics")
    parser.add_argument("--capture", choices=("auto", "dxgi", "mss"), default="auto")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--fps", type=float, default=75)
    parser.add_argument("--seconds", type=float, help="maximum session duration in terminal mode or automation duration in overlay mode")
    for flag, default in (("toggle", "F8"), ("debug-key", "F9"), ("quit", "F10")):
        parser.add_argument(f"--{flag}", default=default, type=str.upper)
    args = parser.parse_args()
    if args.overlay:
        if sys.platform != "win32":
            parser.error("The overlay is available on Windows only")
        args.auto = True
    keys = (args.toggle, args.debug_key, args.quit)
    if len(set(keys)) != 3 or any(not re.fullmatch(r"F([1-9]|1[0-9]|20)", k) for k in keys):
        parser.error("The three keys must be distinct and between F1 and F20")
    if (args.start or args.one_run) and not args.auto:
        parser.error("--start and --one-run require --auto")
    if args.check_input and args.auto:
        parser.error("--check-input cannot be combined with --auto")
    if not 640 <= args.width <= 3840 or not 10 <= args.fps <= 200 or (args.seconds is not None and args.seconds <= 0):
        parser.error("Width must be 640–3840, frame rate 10–200, and duration positive")
    return args


def check_input(args):
    keyboard = Keyboard(backend(), args.title, False)
    deadline = perf_counter() + (args.seconds or 15)
    print("Bring the minigame window to the foreground.", flush=True)
    while perf_counter() < deadline:
        window = keyboard.active()
        if window is not None:
            access = keyboard.input_access(window)
            if access.blocked:
                print(access.reason())
                return 2
            if access.source is None or access.target is None:
                print("Could not determine the integrity level.")
                return 1
            print(f"UIPI-compatible integrity levels (controller {access.source:#x}, game {access.target:#x}).")
            return 0
        sleep(.04)
    print("No minigame window was found in the foreground.")
    return 1



def main():
    args = args_from_cli()
    if args.check_input:
        if sys.platform != "win32":
            print("Process integrity checks are available on Windows only.")
            return 1
        return check_input(args)
    cv2.setNumThreads(1)
    return Session(args).run()
