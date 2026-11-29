"""JSONL session events and the console summary."""

import json
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev
from time import perf_counter


class RunLog:
    @classmethod
    def open(cls, path, overlay):
        if overlay and path is None:
            directory = Path("logs")
            directory.mkdir(exist_ok=True)
            path = directory / datetime.now().strftime("hawkbridges-%Y%m%d-%H%M%S-%f.jsonl")
        return cls(path)

    def __init__(self, file):
        self.zero = perf_counter()
        self.file = file.open("x", encoding="utf-8", buffering=1) if file else None
        self.results, self.ages, self.captures = [], [], []
        self.interrupted = 0
        self.last_stop = None

    def __call__(self, event, **info):
        record = {"t": perf_counter()-self.zero, "event": event, **info}
        if self.file:
            self.file.write(json.dumps(record, allow_nan=False) + "\n")
        if event == "summary":
            print(json.dumps(record), flush=True)
        elif event == "state" and info["value"] != "CALCULATING_TARGET":
            print(info["value"], flush=True)
        elif event == "stop":
            self.last_stop = info["reason"]
            print(info["reason"], flush=True)
        elif event == "result":
            self.results.append(info)
            print(json.dumps(record), flush=True)
        elif event == "attempt_interrupted":
            self.interrupted += 1
        elif event == "release":
            self.ages.append(info["frame_age_ms"])
        elif event == "growth":
            self.captures.append(info["capture_ms"])

    def close(self):
        hits = [r for r in self.results if r["success"]]
        known = [r for r in hits if r["rating"] in ("PERFECT", "GREAT", "GOOD")]
        perfect = sum(r["rating"] == "PERFECT" for r in known)
        errors = [r["error_x_px720"] for r in self.results if r["error_x_px720"] is not None]
        times = [r["time_s"] for r in hits if r["time_s"] is not None]
        delays = [r["delay_s"] for r in hits if r["delay_s"] is not None and 0 <= r["delay_s"] < .13]
        self("summary", crossed=len(hits), perfect_confirmed=perfect, rated_crossings=len(known),
             perfect_percent=100*perfect/len(hits) if hits and len(hits) == len(known) else None,
             failed=len(self.results)-len(hits), interrupted=self.interrupted,
             endpoints=len(errors), mean_abs_error_px720=mean(map(abs, errors)) if errors else None,
             max_abs_error_px720=max(map(abs, errors)) if errors else None,
             signed_error_std_px720=pstdev(errors) if errors else None,
             mean_crossing_s=mean(times) if times else None,
             mean_capture_ms=mean(self.captures) if self.captures else None,
             mean_frame_age_at_release_ms=mean(self.ages) if self.ages else None,
             mean_effective_release_delay_ms=1000*mean(delays) if delays else None)
        if self.file:
            self.file.close()
