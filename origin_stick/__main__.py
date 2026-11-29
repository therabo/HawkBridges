import argparse
import json
import re
import signal
import sys
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev
from time import perf_counter, sleep

import cv2
from mss.exception import ScreenShotError

from .calibration import Profile
from .capture import Capture
from .control import Controller, State
from .platform_io import Keyboard, backend
from .vision import Vision


DEFAULT_TITLE = r"Seven\s*Deadly\s*Sins"
PREVIEW = "Origin Stick - debug"


class RunLog:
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


def preview(controller, frame, processing_ms):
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
        f"Asta {value(controller.rod.length if controller.rod else None, unit)} / "
        f"{value(controller.target, unit)} px720  |  prevista {value(controller.predicted,unit)}",
        f"Vel. {value(controller.speed,unit)} px720/s  |  errore x {value(controller.error)}",
        f"FPS ciclo {1/controller.sample_period:.1f}  |  FPS cap. equivalente {1000/max(.01,frame.capture_ms):.1f}",
        f"Cattura {frame.capture_ms:.1f} ms  |  CV {processing_ms:.1f} ms"
        f"  |  rilascio stimato {value(controller.profile.release_ms if controller.profile else None)} ms",
    ]
    cv2.rectangle(image, (7, 7), (min(image.shape[1]-1, 625), 118), (26, 26, 26), -1)
    for i, line in enumerate(lines):
        cv2.putText(image, line, (15, 27+20*i), cv2.FONT_HERSHEY_SIMPLEX, .51, (244, 244, 244), 1, cv2.LINE_AA)
    cv2.imshow(PREVIEW, image)
    cv2.waitKey(1)


def args_from_cli():
    parser = argparse.ArgumentParser(description="Controllo visivo del minigioco di Origin")
    parser.add_argument("--auto", action="store_true", help="abilita gli input automatici")
    parser.add_argument("--overlay", action="store_true", help="pannello Windows con avvio automatico da Riprova")
    parser.add_argument("--check-input", action="store_true", help="verifica i privilegi di input Windows senza inviare tasti")
    parser.add_argument("--start", action="store_true", help="avvia quando vede una partita pronta")
    parser.add_argument("--one-run", action="store_true", help="esci al primo fine partita dopo un tentativo")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--title", default=DEFAULT_TITLE, help="espressione regolare del titolo finestra")
    parser.add_argument("--profile", type=Path, default=Path("profilo.json"))
    parser.add_argument("--save-profile", type=Path, help="salva gli aggiornamenti misurati in un altro profilo")
    parser.add_argument("--log", type=Path, help="file JSONL nuovo per eventi e metriche")
    parser.add_argument("--capture", choices=("auto", "dxgi", "mss"), default="auto")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--fps", type=float, default=75)
    parser.add_argument("--seconds", type=float, help="durata massima della sessione")
    for flag, default in (("toggle", "F8"), ("debug-key", "F9"), ("quit", "F10")):
        parser.add_argument(f"--{flag}", default=default, type=str.upper)
    args = parser.parse_args()
    if args.overlay:
        if sys.platform != "win32":
            parser.error("Il pannello in sovraimpressione è disponibile su Windows")
        args.auto = True
    keys = (args.toggle, args.debug_key, args.quit)
    if len(set(keys)) != 3 or any(not re.fullmatch(r"F([1-9]|1[0-9]|20)", k) for k in keys):
        parser.error("I tre tasti devono essere distinti e compresi tra F1 e F20")
    if (args.start or args.one_run) and not args.auto:
        parser.error("--start e --one-run richiedono --auto")
    if args.check_input and args.auto:
        parser.error("--check-input si usa senza --auto")
    if not 640 <= args.width <= 3840 or not 10 <= args.fps <= 200 or (args.seconds is not None and args.seconds <= 0):
        parser.error("Larghezza 640–3840, frequenza 10–200 e durata positiva")
    return args


def main():
    args = args_from_cli()
    if args.check_input:
        if sys.platform != "win32":
            print("Il controllo di integrità dei processi è specifico di Windows.")
            return 1
        return check_input(args)
    cv2.setNumThreads(1)
    log = capture = keyboard = overlay = restart = None
    debug, running, arm = args.debug, True, args.start
    cached = checked_window = None
    last_full = 0.0
    capture_failed_at = None
    exit_reason = None
    key_state = dict.fromkeys((args.toggle, args.debug_key, args.quit), False)
    began = perf_counter()

    def signal_stop(signum, _):
        nonlocal running, exit_reason
        exit_reason = signal.Signals(signum).name
        running = False

    signal.signal(signal.SIGINT, signal_stop)
    signal.signal(signal.SIGTERM, signal_stop)
    try:
        log_path = args.log
        if args.overlay and log_path is None:
            directory = Path("logs")
            directory.mkdir(exist_ok=True)
            log_path = directory / datetime.now().strftime("origin-%Y%m%d-%H%M%S-%f.jsonl")
        log = RunLog(log_path)
        profile = Profile.load(args.profile) if args.auto or args.profile.is_file() else None
        native = backend()
        keyboard = Keyboard(native, args.title, args.auto)
        capture = Capture(args.width, args.capture)
        vision = Vision()
        if args.overlay:
            from .round_start import RoundStart
            from .windows_overlay import Overlay

            overlay = Overlay(native.user)
            restart = RoundStart()

        def edge(key):
            down = native.down(key)
            new = down and not key_state[key]
            key_state[key] = down
            return new

        def keep(expected):
            nonlocal running, arm, exit_reason
            buttons = overlay.poll() if overlay else ()
            if edge(args.quit):
                exit_reason = args.quit
                running = False
            if args.seconds and perf_counter()-began >= args.seconds:
                exit_reason = "Limite di durata"
                running = False
            if "close" in buttons:
                exit_reason = "Pannello chiuso"
                running = False
            if not running:
                controller.stop("Arresto richiesto")
                return False
            if edge(args.toggle) or "toggle" in buttons:
                controller.stop("Pausa")
                arm = False
                return False
            if keyboard.active() != expected:
                controller.stop("Focus o dimensioni della finestra cambiati")
                return False
            return True

        controller = Controller(keyboard, vision, profile, log, keep)
        print(f"Cattura {capture.name}. {args.toggle} avvio/pausa, {args.debug_key} debug, {args.quit} uscita.",
              flush=True)
        if not args.auto:
            print("Analisi visiva attiva.", flush=True)
        log("session", capture=capture.name, automatic=args.auto, overlay=args.overlay)
        while running and (args.seconds is None or perf_counter()-began < args.seconds):
            now = perf_counter()
            buttons = overlay.poll() if overlay else ()
            if edge(args.quit) or "close" in buttons:
                exit_reason = "Pannello chiuso" if "close" in buttons else args.quit
                break
            if edge(args.debug_key):
                debug = not debug
                if not debug:
                    cv2.destroyAllWindows()
            window = keyboard.active()
            toggled = edge(args.toggle) or "toggle" in buttons
            inactive = controller.state in (State.IDLE, State.GAME_OVER)
            if window and args.auto and ((arm and window.identity != checked_window) or (toggled and inactive and not arm)):
                checked_window = window.identity
                access = keyboard.input_access(window)
                if access is not None and access.blocked:
                    log("input_blocked", source_integrity=access.source, target_integrity=access.target)
                    controller.stop(access.reason())
                    if overlay is None:
                        exit_reason = "Privilegi di input incompatibili"
                        return 2
                    arm, toggled = False, False
            if toggled and args.auto:
                if not inactive or arm:
                    controller.stop("Pausa")
                    arm = False
                elif overlay:
                    restart.reset()
                    log.last_stop = None
                    arm = True
                elif window:
                    controller.start()
                    arm = False
                else:
                    arm = True
                    print("In attesa della finestra del minigioco", flush=True)
            if window is None:
                if overlay:
                    overlay.update(None, "", "", False)
                    if arm and restart.first_frame is not None:
                        arm = False
                        controller.stop("Focus perso durante l’avvio")
                if controller.state not in (State.IDLE, State.GAME_OVER):
                    controller.stop("Focus perso")
                if debug and cached is not None:
                    cv2.waitKey(1)
                sleep(.018)
                continue
            narrow = (
                capture.dx is not None and not debug and cached is not None
                and controller.state == State.GROWING_STICK and window == controller.window
            )
            plan = controller.release_plan if narrow else None
            if plan and plan[0]-now <= .003:
                controller.commit_release(window)
                continue
            narrow = narrow and (now-last_full < .12 or (plan and plan[0]-now < .034))
            try:
                if narrow:
                    frame = capture.growth(window, cached, controller.anchor.pivot)
                else:
                    frame = capture.read(window)
                    last_full = now
            except (ScreenShotError, OSError, ValueError) as error:
                if capture_failed_at is None:
                    log("capture_error", reason=str(error))
                    capture_failed_at = now
                if keyboard.held:
                    controller.stop("Cattura dello schermo non disponibile")
                if overlay:
                    progressing = controller.state not in (State.IDLE, State.GAME_OVER)
                    action = "Annulla" if arm else "Ferma" if progressing else "Avvia"
                    overlay.update(window, "Cattura sospesa", action, arm or progressing)
                sleep(.10)
                continue
            if frame is None:
                sleep(.0015)
                continue
            if capture_failed_at is not None:
                downtime = now-capture_failed_at
                log("capture_recovered", downtime_s=downtime)
                if controller.state in (State.CALIBRATING, State.DETECTING_PLATFORM):
                    controller.started += downtime
                    controller.still_since = None
                capture_failed_at = None
            if keyboard.active() != window:
                if controller.state not in (State.IDLE, State.GAME_OVER):
                    controller.stop("Focus perso durante la cattura")
                continue
            if narrow:
                controller.observe_growth(frame, window)
                continue
            if (
                cached is not None and (cached.size, cached.viewport) != (frame.size, frame.viewport)
                and controller.state not in (State.IDLE, State.GAME_OVER)
            ):
                controller.stop("Dimensioni dell’area di gioco cambiate")
            start = perf_counter()
            controller.observe(frame, window)
            processing_ms = (perf_counter()-start)*1000
            cached = frame
            if arm:
                if restart:
                    action = restart.advance(window, frame, controller.scene, vision, native.click)
                    if action == "retry":
                        log("retry_clicked")
                    elif action == "start":
                        controller.start()
                        arm = False
                    elif action is not None:
                        controller.stop(action)
                        arm = False
                elif controller.scene.ready:
                    controller.start()
                    arm = False
            if overlay:
                update_overlay(overlay, window, controller, arm, restart, log.last_stop)
            if args.one_run and controller.state == State.GAME_OVER and (log.results or log.interrupted):
                exit_reason = "Fine partita"
                break
            if debug:
                preview(controller, frame, processing_ms)
            if capture.dx is None or debug or controller.state != State.GROWING_STICK:
                sleep(max(0.0, 1/args.fps - (perf_counter()-now)))
        if controller.active_attempt:
            controller.stop("Sessione terminata durante un tentativo")
        if args.save_profile and profile and log.results:
            profile.save(args.save_profile)
        return 0
    except (OSError, ValueError, RuntimeError, ImportError, cv2.error) as error:
        print(f"Arresto: {error}", file=sys.stderr, flush=True)
        if log is not None:
            log("error", reason=str(error), kind=type(error).__name__)
        exit_reason = "Errore"
        return 1
    finally:
        if keyboard is not None:
            for _ in range(3):
                try:
                    keyboard.release()
                    break
                except RuntimeError as error:
                    print(f"Rilascio Spazio: {error}", file=sys.stderr, flush=True)
                    sleep(.008)
        if capture is not None:
            capture.close()
        if overlay is not None:
            overlay.close()
        cv2.destroyAllWindows()
        if log is not None:
            log("exit", reason=exit_reason or ("Limite di durata" if args.seconds else "Terminato"))
            log.close()


def check_input(args):
    keyboard = Keyboard(backend(), args.title, False)
    deadline = perf_counter() + (args.seconds or 15)
    print("Metti a fuoco la finestra del minigioco.", flush=True)
    while perf_counter() < deadline:
        window = keyboard.active()
        if window is not None:
            access = keyboard.input_access(window)
            if access.blocked:
                print(access.reason())
                return 2
            if access.source is None or access.target is None:
                print("Livello di integrità non determinabile.")
                return 1
            print(f"Livelli compatibili con UIPI (controller {access.source:#x}, gioco {access.target:#x}).")
            return 0
        sleep(.04)
    print("Finestra del minigioco in primo piano non trovata.")
    return 1


def update_overlay(overlay, window, controller, armed, restart, stop):
    if armed:
        status = "Riprova in corso…" if restart.clicked_at is not None else "Avvio in corso…"
        action, active = "Annulla", True
    elif controller.state not in (State.IDLE, State.GAME_OVER):
        status, action, active = "Automazione attiva", "Ferma", True
        if controller.state == State.DETECTING_PLATFORM and controller.reported_detection_wait:
            status = "Ricerca bersaglio…"
    else:
        finished = controller.scene and controller.scene.result == "GAME OVER"
        action, active = ("Riprova e avvia" if finished else "Avvia"), False
        if stop and stop.startswith("Windows UIPI"):
            status = "Serve amministratore"
        elif stop and stop.startswith("Riprova"):
            status = "Riprova non riuscito"
        elif stop and stop.startswith("Click"):
            status = "Click non inviato"
        elif finished:
            status = "Partita conclusa"
        elif stop == "Pausa":
            status = "In pausa"
        elif stop:
            status = "Automazione ferma"
        else:
            status = "Pronto" if controller.scene and controller.scene.ready else "Apri il minigioco"
    overlay.update(window, status, action, active)


if __name__ == "__main__":
    raise SystemExit(main())
