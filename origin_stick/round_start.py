"""Begin one round, sending at most one confirmed Retry click."""

from math import hypot


RETRY_NOT_CONFIRMED = "Retry was not confirmed"
RETRY_CLICK_FAILED = "Retry click was not sent"


class RoundStart:
    def __init__(self):
        self.reset()

    def reset(self):
        self.first_frame = None
        self.candidate = None
        self.clicked_at = None
        self.ready_frames = 0

    def advance(self, window, frame, scene, vision, click):
        now = frame.time
        if self.first_frame is None:
            self.first_frame = now
        if self.clicked_at is not None and now-self.clicked_at > 6.0:
            return RETRY_NOT_CONFIRMED
        if self.clicked_at is None and now-self.first_frame > 8.0:
            return "Minigame not detected"
        if scene.result == "GAME OVER":
            self.ready_frames = 0
            if self.clicked_at is not None:
                return None
            point = vision.retry_button()
            previous, self.candidate = self.candidate, point
            if previous is None or point is None or hypot(point[0]-previous[0], point[1]-previous[1]) > vision.px(3):
                return None
            left, top, right, bottom = window.rect
            height, width = frame.image.shape[:2]
            x0, y0, x1, y1 = getattr(frame, "viewport", None) or (0, 0, right-left, bottom-top)
            x = left + x0 + int(point[0]*(x1-x0)/width)
            y = top + y0 + int(point[1]*(y1-y0)/height)
            if not click(window, x, y):
                return RETRY_CLICK_FAILED
            self.clicked_at = now
            return "retry"
        self.candidate = None
        self.ready_frames = self.ready_frames+1 if scene.ready else 0
        if self.ready_frames >= 2 and (self.clicked_at is None or now-self.clicked_at >= .16):
            return "start"
        return None
