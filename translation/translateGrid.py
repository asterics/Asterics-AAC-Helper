#!/usr/bin/env python3
"""Starts TranslateGrid, the translation app for AsTeRICS Grid files.

Usage: python translateGrid.py [file.grd]

Run install.py once before the first start.
"""
import ctypes.util
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
REQUIRED = ("PySide6", "argostranslate", "deep_translator")


def environment_python():
    """Python of the environment that install.py creates (separate for each operating system)."""
    folder = FOLDER / f".venv-{sys.platform}"
    return folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def main():
    missing = [name for name in REQUIRED if find_spec(name) is None]
    if missing:
        python = environment_python()
        if python.exists() and "TRANSLATEGRID_STARTED" not in os.environ:
            env = {**os.environ, "TRANSLATEGRID_STARTED": "1"}
            return subprocess.call([str(python), str(FOLDER / "translateGrid.py"), *sys.argv[1:]], env=env)
        print("TranslateGrid is not installed completely. Please run this first:\n\n    python install.py\n")
        print("Missing: " + ", ".join(missing))
        return 1
    if (sys.platform.startswith("linux") and os.environ.get("DISPLAY") and not os.environ.get("QT_QPA_PLATFORM")
            and not os.environ.get("WAYLAND_DISPLAY") and not ctypes.util.find_library("xcb-cursor")):
        print("A system library is missing, so the window can't be opened. On Debian or Ubuntu, install it with:"
              "\n\n    sudo apt install libxcb-cursor0\n")
        return 1
    sys.path.insert(0, str(FOLDER))
    from gridtranslate.app import main as run

    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
