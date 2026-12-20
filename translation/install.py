#!/usr/bin/env python3
"""Installs everything TranslateGrid needs into its own folder (.venv-...) next to this file.

Usage: python install.py
Running it again updates the installation. To uninstall, delete the .venv-... folder.
"""
import ctypes.util
import shutil
import subprocess
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent


def install_system_package():
    """Qt needs this small library to open windows on most Linux desktops."""
    if not sys.platform.startswith("linux") or ctypes.util.find_library("xcb-cursor"):
        return True
    command = ["sudo", "apt-get", "install", "-y", "libxcb-cursor0"]
    print("\nThe system library xcb-cursor is missing. Without it, the window may not open.")
    if shutil.which("apt-get") and shutil.which("sudo") and sys.stdin.isatty():
        answer = input("Install it now? This needs your administrator password. [Y/n] ").strip().lower()
        if answer in ("", "y", "yes") and subprocess.call(command) == 0:
            return True
    print("Please install it yourself, on Debian or Ubuntu with:\n\n    sudo apt install libxcb-cursor0")
    return False


def main():
    if sys.version_info < (3, 10):
        print(f"Python 3.10 or newer is needed, this is Python {sys.version.split()[0]}.")
        return 1

    env = FOLDER / f".venv-{sys.platform}"
    python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    print(f"1/3  Preparing {env}")
    if subprocess.call([sys.executable, "-m", "venv", str(env)]):
        print("\nThe environment could not be created.")
        if sys.platform.startswith("linux"):
            print("On Debian or Ubuntu, install the missing package and try again:\n\n    sudo apt install python3-venv")
        return 1

    print("2/3  Downloading and installing the requirements (about 0.5 GB), please wait")
    pip = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--upgrade"]
    if subprocess.call([*pip, "-r", str(FOLDER / "requirements.txt")]):
        print("\nThe installation failed. Please check your internet connection and the messages above.")
        return 1

    print("3/3  Checking the installation")
    check = "import PySide6.QtWidgets, argostranslate.translate, deep_translator"
    if subprocess.call([str(python), "-c", check]):
        print("\nThe installed packages can't be loaded, see the message above.")
        return 1
    install_system_package()

    print("\nDone. Start the app with:\n\n    python translateGrid.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
