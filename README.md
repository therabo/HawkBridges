# HawkBridges

HawkBridges automates the bridge minigame in The Seven Deadly Sins: Origin. It observes the stick on screen and presses and releases Space based on the distance to the target platform.

## Installation

Open a terminal in the project directory. Use Python 3.10–3.13.

**Windows with PowerShell**

~~~powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

**macOS and Linux**

~~~bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
~~~

The commands below use `python` from the virtual environment. You can also use its full path as shown above.

| Platform | Capture | Window and input |
| --- | --- | --- |
| Windows | DXGI on a single monitor or MSS, including on multiple monitors | Win32 client area and SendInput |
| macOS | MSS with Quartz | AppKit for the foreground window and Quartz for keyboard input. The terminal needs Screen Recording permission, plus Accessibility permission for automatic input. |
| Linux | MSS on X11 | EWMH for the active window and XTEST for keyboard input. Use a native X11 session with an EWMH-compatible window manager. |

Use borderless windowed mode if exclusive fullscreen produces black frames. On Windows you can select MSS with `--capture mss`. [MSS documentation](https://python-mss.readthedocs.io/latest/usage.html) · [DXcam documentation](https://ra1nty.github.io/DXcam/) · [XTEST protocol](https://xorg.freedesktop.org/archive/X11R6.7.0/PDF/xtest.pdf)

### Windows input privileges

Run `python -m hawkbridges --check-input` and bring the game to the foreground within 15 seconds. This command compares process integrity levels without sending keystrokes. A standard controller process (`0x2000`) cannot send Space to an elevated game process (`0x3000`). HawkBridges reports this before attempting input. [Microsoft SendInput documentation](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput)

Use a standard terminal for a standard game process. If the game runs elevated, open PowerShell as administrator, confirm the Windows prompt, and run the command from the project directory.

~~~powershell
.\.venv\Scripts\python.exe -m hawkbridges --auto --start --one-run --log session.jsonl
~~~

## Running HawkBridges

### Windows overlay

Run `python -m hawkbridges --overlay`. If the game runs as administrator, you can also open **Start overlay (administrator).cmd** after installing the virtual environment in `.venv`. Confirm the Windows prompt.

Bring the minigame to the foreground. The **HawkBridges** overlay appears in the upper-left corner. Select **Start** when a round is ready. After a round ends, select **Retry and start**. HawkBridges clicks the game's retry button once and waits for the new round before pressing Space. **Stop** releases Space and pauses automation. The overlay stays open, so you can select **Start** again or use **Retry and start** after a round ends. Select **×** to close the overlay.

The overlay keeps the game focused and hides when you switch windows. The quit shortcut and `--one-run` exit terminal mode. In overlay mode, `--seconds` pauses automation when the time limit is reached. Use borderless windowed mode if exclusive fullscreen hides it.

### Terminal and visual analysis

~~~text
python -m hawkbridges --debug
python -m hawkbridges --auto --log session.jsonl
python -m hawkbridges --auto --start --one-run --log single-round.jsonl
~~~

The first command displays the visual analysis. For the second, open the minigame and press **F8** to start or pause automation. The third waits for a playable round and starts automatically. Open or restart the round in the game and keep it in the foreground while crossing. **F9** toggles the debug preview and **F10** quits. Set different keys with `--toggle`, `--debug-key`, and `--quit`. On some laptops, hold **Fn** for the function keys.

The entire game window must be on-screen. If the preview takes focus, bring the game back to the foreground and press **F8** to resume. Place the preview next to the game or on another monitor. The default window pattern matches titles such as `SevenDeadlySins`. Use `--title` to supply a different regular expression.

HawkBridges presses Space only when the selected game window is active. When it stops, encounters an error, or loses focus, it attempts to release its own Space press. A forced process termination can prevent cleanup.

The overlay writes a session log to `logs/`. Look for `press`, `growth`, `release`, and `result` to follow an attempt. The `stop`, `exit`, and `error` events explain pauses, exits, and errors. HawkBridges keeps looking when a target is briefly obscured. If capture fails during stick growth, it releases Space.

## Calibration

HawkBridges loads `config/profile.json` by default and updates its growth and latency estimates during the round. Existing working directories with a `profilo.json` file continue to use that file. Use `--profile` to select a specific profile and `--save-profile` to save updates from the session.

With DXGI, HawkBridges follows the stick at native resolution in a narrow capture region and synchronizes input when it detects a stable cadence. It detects symmetric black bars and uses the game viewport to aim and click Retry.

## Project layout

| Path | Responsibility |
| --- | --- |
| `hawkbridges/cli.py`, `application.py` | Command-line options, session lifecycle, and coordination |
| `hawkbridges/capture.py`, `vision.py`, `geometry.py` | Frame acquisition, visual detection, and screen-space game geometry |
| `hawkbridges/control.py`, `calibration.py`, `round_start.py` | Game state and Space timing, calibration, and Retry coordination |
| `hawkbridges/platform_io.py`, `platforms/` | Focus and input guards, with native Windows, macOS, and X11 backends |
| `hawkbridges/ui.py`, `windows_overlay.py`, `diagnostics.py` | Debug preview, Windows overlay, and session diagnostics |
| `config/profile.json` | Default calibration profile |
