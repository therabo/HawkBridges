"""Render the debug preview and the overlay status."""

import cv2

from . import APP_NAME
from .control import State
from .round_start import RETRY_CLICK_FAILED, RETRY_NOT_CONFIRMED


PAUSED = "Paused"
PREVIEW = f"{APP_NAME} - debug"


def show_preview(controller, frame, processing_ms):
    image = frame.image.copy()
    vision, scene = controller.vision, controller.scene
    if scene is not None:
        for p in scene.platforms:
            color = (0, 245, 255) if p == scene.next else (75, 245, 90) if p == scene.current else (230, 190, 110)
            cv2.rectangle(image, (p.left, p.y), (p.right, p.y+vision.px(15)), color, 2)
            cv2.circle(image, (round(p.center), p.y), 5, (0, 230, 255), 2)
            cv2.line(image, (p.blue_left, p.y+vision.px(16)), (p.blue_right, p.y+vision.px(16)), (255, 160, 0), 2)
        if scene.player:
            cv2.circle(image, tuple(map(round, scene.player)), 4, (220, 50, 255), -1)
    reference = controller.anchor or scene
    if reference and reference.pivot:
        p = tuple(map(round, reference.pivot))
        cv2.circle(image, p, 5, (0, 120, 255), -1)
        if controller.rod:
            cv2.line(image, p, tuple(map(round, controller.rod.tip)), (25, 255, 80), 2)
    unit = vision.unit

    def value(n, divisor=1.0):
        return f"{n/divisor:.1f}" if n is not None else "-"

    lines = [
        f"{controller.state.name}   {scene.result or ''}",
        f"Stick {value(controller.rod.length if controller.rod else None, unit)} / "
        f"{value(controller.target, unit)} px720  |  predicted {value(controller.predicted,unit)}",
        f"Speed {value(controller.speed,unit)} px720/s  |  x error {value(controller.error)}",
        f"Loop FPS {1/controller.sample_period:.1f}  |  Equiv. capture FPS {1000/max(.01,frame.capture_ms):.1f}",
        f"Capture {frame.capture_ms:.1f} ms  |  CV {processing_ms:.1f} ms"
        f"  |  release estimate {value(controller.profile.release_ms if controller.profile else None)} ms",
    ]
    cv2.rectangle(image, (7, 7), (min(image.shape[1]-1, 625), 118), (26, 26, 26), -1)
    for i, line in enumerate(lines):
        cv2.putText(image, line, (15, 27+20*i), cv2.FONT_HERSHEY_SIMPLEX, .51, (244, 244, 244), 1, cv2.LINE_AA)
    cv2.imshow(PREVIEW, image)
    cv2.waitKey(1)


def update_overlay(overlay, window, controller, armed, restart, stop):
    if armed:
        status = "Retrying…" if restart.clicked_at is not None else "Starting…"
        action, active = "Cancel", True
    elif controller.state not in (State.IDLE, State.GAME_OVER):
        status, action, active = "Automation active", "Stop", True
        if controller.state == State.DETECTING_PLATFORM and controller.reported_detection_wait:
            status = "Finding target…"
    else:
        finished = controller.scene and controller.scene.result == "GAME OVER"
        action, active = ("Retry and start" if finished else "Start"), False
        if stop and stop.startswith("Windows UIPI"):
            status = "Administrator required"
        elif stop == RETRY_NOT_CONFIRMED:
            status = "Retry failed"
        elif stop == RETRY_CLICK_FAILED:
            status = "Click not sent"
        elif finished:
            status = "Round ended"
        elif stop == PAUSED:
            status = PAUSED
        elif stop:
            status = "Automation stopped"
        else:
            status = "Ready" if controller.scene and controller.scene.ready else "Open the minigame"
    overlay.update(window, status, action, active)
