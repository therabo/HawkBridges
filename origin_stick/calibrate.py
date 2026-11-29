"""Extract growth, rotation and center errors from a recording made with record."""

import argparse
import json
from dataclasses import dataclass, field
from math import cos, hypot, pi, sin, sqrt
from pathlib import Path
from statistics import mean, median, pstdev

import cv2
import numpy as np

from .calibration import Profile, growth_fit, representative
from .vision import Vision, target_geometry


@dataclass
class Trial:
    start: int
    anchor: object
    scale: float
    samples: list = field(default_factory=list)
    turn: list = field(default_factory=list)
    settled: list = field(default_factory=list)
    ratings: list = field(default_factory=list)
    shifted: float | None = None

    def summarize(self):
        if len(self.samples) < 3 or not self.turn:
            return None
        fit = growth_fit(self.samples)
        if fit is None or not 120 < fit[0] < 750 or fit[2] > 9:
            return None
        speed, _, residual = fit
        split = len(self.samples)//2
        early0, early1 = self.samples[0], self.samples[split]
        late0, late1 = self.samples[split], self.samples[-1]
        early_speed = (early1[1]-early0[1])/(early1[0]-early0[0])
        late_speed = (late1[1]-late0[1])/(late1[0]-late0[0])
        quadratic = None
        acceleration = None
        if len(self.samples) >= 5:
            t = np.array([s[0]-early0[0] for s in self.samples])
            y = np.array([s[1] for s in self.samples])
            coefficients = np.polyfit(t, y, 2)
            predicted = np.polyval(coefficients, t)
            acceleration = float(2*coefficients[0])
            quadratic = float(np.sqrt(np.mean((y-predicted)**2)))
        dx, dy, goal_angle = target_geometry(self.anchor)
        radius = representative([stick.length for _, _, stick in self.turn])
        angle = median(stick.angle for _, _, stick in self.settled) if self.settled else None
        x_error = None if angle is None else (radius*cos(angle)-dx)/self.scale
        y_error = None if angle is None else (radius*sin(angle)-dy)/self.scale
        last = self.samples[-1][0]
        first_turn = self.turn[0][1]
        ratings = set(self.ratings)
        rating = next((label for label in ("OOPS", "PERFECT", "GREAT", "GOOD") if label in ratings), None)
        return dict(
            first_frame=self.start,
            first_rotation_frame=self.turn[0][0],
            first_visible_s=self.samples[0][0],
            first_rotation_s=first_turn,
            last_vertical_s=last,
            growth_span_s=last-self.samples[0][0],
            growth_samples=len(self.samples),
            speed_px720_s=speed,
            early_speed_px720_s=early_speed,
            late_speed_px720_s=late_speed,
            linear_rmse_px720=residual,
            quadratic_rmse_px720=quadratic,
            acceleration_px720_s2=acceleration,
            target_dx_px720=dx/self.scale,
            target_dy_px720=dy/self.scale,
            target_euclidean_px720=hypot(dx, dy)/self.scale,
            rotating_radius_px720=radius/self.scale,
            final_angle_deg=None if angle is None else angle*180/pi,
            target_angle_deg=goal_angle*180/pi,
            error_x_px720=x_error,
            error_y_px720=y_error,
            rotation_visible_s=self.settled[0][1]-first_turn if self.settled else None,
            crossing_camera_s=self.shifted-first_turn if self.shifted is not None else None,
            rating=rating,
        )


def camera_moved(original, observed, tolerance):
    shifts = []
    stationary = set()
    for i, a in enumerate(original.platforms):
        for b in observed.platforms:
            if abs((a.right-a.left)-(b.right-b.left)) > 2*tolerance:
                continue
            dx, dy = b.center-a.center, b.y-a.y
            if abs(dx) <= tolerance and abs(dy) <= tolerance:
                stationary.add(i)
            elif dx < -5*tolerance:
                shifts.append((i, dx, dy))
    return len(stationary) < 2 and any(
        i != j and abs(dx-ex) <= tolerance and abs(dy-ey) <= tolerance
        for k, (i, dx, dy) in enumerate(shifts)
        for j, ex, ey in shifts[k+1:]
    )


def key_pulses(sequence):
    pulses = []
    previous = press = None
    for row in sequence:
        for stamp, down in ((row["before_time"], row["space_before"]), (row["after_time"], row["space_after"])):
            if previous is None or stamp-previous[0] > .30:
                press = None
            elif down != previous[1]:
                edge = ((previous[0]+stamp)/2, (stamp-previous[0])/2)
                if down:
                    press = edge
                elif press is not None:
                    pulses.append((press, edge))
                    press = None
            previous = stamp, down
    return pulses


def analyze(path):
    vision = Vision()
    sequence = [json.loads(line) for line in (path / "frames.jsonl").read_text(encoding="utf-8").splitlines()]
    trials, trial = [], None
    last_time = -1.0
    for i, record in enumerate(sequence):
        now = record["time"]
        if now <= last_time:
            continue
        last_time = now
        im = cv2.imread(str(path / record["file"]))
        if im is None:
            raise ValueError(f"Fotogramma illeggibile: {record['file']}")
        vision.update(im)
        scene = vision.scene()
        if trial is not None:
            elapsed = now - trial.samples[-1][0]
            pivot = trial.anchor.pivot
            dx, dy, angle = target_geometry(trial.anchor)
            if scene.result:
                if elapsed < 1.1:
                    trial.ratings.append(scene.result)
                if scene.result == "GAME OVER":
                    trials.append(trial)
                    trial = None
                    continue
            if trial.settled and elapsed > .47 and camera_moved(trial.anchor, scene, vision.px(5)):
                trial.shifted = now
            if trial.shifted is not None or elapsed > 1.7:
                trials.append(trial)
                trial = None
            else:
                previous = trial.samples[-1][1] * trial.scale
                rod = vision.vertical(pivot, previous)
                if not trial.turn and rod is not None and elapsed < .23:
                    if rod.length > previous + vision.px(1):
                        trial.samples.append((now, rod.length/trial.scale))
                    continue
                expected = representative([s.length for _, _, s in trial.turn]) if trial.turn else previous + vision.px(13)
                if elapsed < .85 and expected >= vision.px(36):
                    rod = vision.rotated(pivot, expected, angle)
                    if rod is not None and rod.angle > -1.48:
                        if rod.angle < -.16:
                            trial.turn.append((i, now, rod))
                        elif abs(rod.angle - angle) < .075 and trial.turn:
                            trial.settled.append((i, now, rod))
                continue
        if scene.ready:
            rod = vision.vertical(scene.pivot)
            if rod is not None and vision.px(9) <= rod.length <= vision.px(135):
                trial = Trial(i, scene, vision.unit, [(now, rod.length/vision.unit)])
    if trial is not None:
        trials.append(trial)
    rows = [result for trial in trials if (result := trial.summarize()) is not None]
    pulses = key_pulses(sequence)
    for row in rows:
        for (down, down_bound), (up, up_bound) in pulses:
            if (
                -.035 <= row["first_visible_s"]-down <= .30
                and -.035 <= row["first_rotation_s"]-up <= .31
            ):
                row["space_input"] = dict(
                    estimated_hold_s=up-down,
                    hold_sampling_bound_s=down_bound+up_bound,
                    press_to_first_visible_s=row["first_visible_s"]-down,
                    release_to_first_rotation_s=row["first_rotation_s"]-up,
                )
                break
    measured = [row for row in rows if row["error_x_px720"] is not None]
    vertical = [r["target_dy_px720"] for r in measured]
    errors = [r["error_x_px720"] for r in measured]
    credible = [r for r in measured if r["rating"] != "OOPS"]
    horizontal = [abs(r["final_angle_deg"]) for r in credible]
    euclidean = [abs(r["final_angle_deg"]-r["target_angle_deg"]) for r in credible]
    common = [r for r in rows if r["quadratic_rmse_px720"] is not None]
    if len(sequence) >= 2:
        periods = [b["time"]-a["time"] for a, b in zip(sequence, sequence[1:]) if 0 < b["time"]-a["time"] < .25]
    else:
        periods = []
    if not sequence:
        raise ValueError("La registrazione non contiene fotogrammi della finestra del gioco")
    stats = dict(
        captured_frames=len(sequence),
        key_samples_active=sum(r["space_before"] or r["space_after"] for r in sequence),
        complete_key_pulses=len(pulses),
        matched_key_pulses=sum("space_input" in row for row in rows),
        capture_ms=mean(r["capture_ms"] for r in sequence),
        median_sample_fps=1/median(periods) if periods else None,
        trials_measured=len(rows),
        endpoint_measurements=len(measured),
        speed_median_px720_s=median(r["speed_px720_s"] for r in rows) if rows else None,
        early_speed_median_px720_s=median(r["early_speed_px720_s"] for r in rows) if rows else None,
        late_speed_median_px720_s=median(r["late_speed_px720_s"] for r in rows) if rows else None,
        mean_linear_rmse_px720=mean(r["linear_rmse_px720"] for r in rows) if rows else None,
        mean_linear_rmse_same_trials_px720=mean(r["linear_rmse_px720"] for r in common) if common else None,
        mean_quadratic_rmse_px720=mean(r["quadratic_rmse_px720"] for r in common) if common else None,
        acceleration_median_px720_s2=median(r["acceleration_px720_s2"] for r in common) if common else None,
        mean_abs_error_px720=mean(map(abs, errors)) if errors else None,
        max_abs_error_px720=max(map(abs, errors)) if errors else None,
        signed_error_std_px720=pstdev(errors) if errors else None,
        dy_range_px720=[min(vertical), max(vertical)] if vertical else None,
        horizontal_angle_rmse_deg=sqrt(mean(e*e for e in horizontal)) if horizontal else None,
        euclidean_angle_rmse_deg=sqrt(mean(e*e for e in euclidean)) if euclidean else None,
        mean_observed_rotation_s=mean(r["rotation_visible_s"] for r in measured) if measured else None,
        mean_camera_shift_s=mean(r["crossing_camera_s"] for r in rows if r["crossing_camera_s"] is not None)
        if any(r["crossing_camera_s"] is not None for r in rows) else None,
    )
    return {"summary": stats, "trials": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    report = analyze(args.recording)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    stats = report["summary"]
    print(json.dumps(stats, indent=2))
    if args.profile:
        if stats["trials_measured"] < 3 or stats["endpoint_measurements"] < 2:
            parser.error("Servono almeno tre crescite e due rotazioni misurabili per creare il profilo")
        euclid, horizontal = stats["euclidean_angle_rmse_deg"], stats["horizontal_angle_rmse_deg"]
        model = "euclidean" if euclid is None or euclid <= horizontal else "horizontal"
        acceleration = min(1500.0, max(0.0, stats["acceleration_median_px720_s2"] or 0.0))
        Profile(speed=stats["speed_median_px720_s"], geometry=model, acceleration=acceleration).save(args.profile)


if __name__ == "__main__":
    main()
