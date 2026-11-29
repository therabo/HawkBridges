<p align="center">
  <img src="assets/logo.png" width="190" alt="Hawk jumping between two platforms">
</p>

<h1 align="center">HawkBridges</h1>

HawkBridges automatically plays [Charge! Make Way for the Mighty Hawk](https://7ds.gg/charge-make-way-for-the-mighty-hawk-charge-make-way-for-the-mighty-hawk/) in **The Seven Deadly Sins: Origin**. It detects the next platform on screen and times the Space key to build a bridge and cross.

## Quick start

Open a terminal in the project folder. Use Python 3.10–3.13.

### Windows

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m hawkbridges --overlay
```

If the game runs as administrator, launch the overlay with [Start overlay (administrator).cmd](<Start overlay (administrator).cmd>) and confirm the Windows prompt.

Bring the minigame to the foreground. Select **Start** to play the current round or **Retry and start** from the results screen. **Stop** pauses automation. **×** closes the overlay.

### macOS and Linux

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m hawkbridges --auto
```

On macOS, grant Screen Recording and Accessibility permissions. Bring the minigame to the foreground and press **F8** to start or pause. Press **F10** to quit.
