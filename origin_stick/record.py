"""Record game-window frames and sampled Space transitions without injecting input."""

import argparse
import json
import re
from pathlib import Path
from time import perf_counter, sleep

import cv2

from .capture import Capture
from .platform_io import backend


DEFAULT_TITLE = r"Seven\s*Deadly\s*Sins"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=float, default=25)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--capture", choices=("auto", "mss", "dxgi"), default="auto")
    parser.add_argument("--title", default=DEFAULT_TITLE)
    args = parser.parse_args()
    if args.seconds <= 0 or args.width < 320:
        parser.error("Usa una durata positiva e una larghezza di almeno 320 px")
    args.output.mkdir(parents=True, exist_ok=False)
    target = re.compile(args.title, re.IGNORECASE)
    native = backend()
    capture = Capture(args.width, args.capture)
    cv2.setNumThreads(1)
    zero = perf_counter()
    index = 0
    print(f"Registrazione passiva via {capture.name}. Metti a fuoco il minigioco.", flush=True)
    try:
        with (args.output / "frames.jsonl").open("w", encoding="utf-8") as log:
            while perf_counter() - zero < args.seconds:
                window = native.active(target)
                if window is None:
                    sleep(0.03)
                    continue
                before = native.down("space")
                before_time = perf_counter()
                frame = capture.read(window)
                after = native.down("space")
                after_time = perf_counter()
                if native.active(target) != window:
                    continue
                name = f"{index:06d}.jpg"
                success, jpg = cv2.imencode(".jpg", frame.image, [cv2.IMWRITE_JPEG_QUALITY, 93])
                if not success:
                    raise RuntimeError("Codifica del frame non riuscita")
                (args.output / name).write_bytes(jpg.tobytes())
                log.write(json.dumps(dict(
                    file=name, time=frame.time-zero, capture_ms=frame.capture_ms,
                    source_size=frame.size, scale=frame.scale,
                    space_before=before, before_time=before_time-zero,
                    space_after=after, after_time=after_time-zero,
                )) + "\n")
                index += 1
    finally:
        capture.close()
    print(f"{index} fotogrammi registrati", flush=True)


if __name__ == "__main__":
    main()
