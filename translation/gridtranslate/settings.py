"""User settings, stored in the user's configuration folder."""
import json
import os
import sys
from pathlib import Path


def config_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "translategrid" / "settings.json"


class Settings:
    def __init__(self, path=None):
        self.path = Path(path) if path else config_path()
        self.provider = "libretranslate"
        self.last_folder = ""
        self.options = {}  # provider id -> {"api_key": ..., "url": ..., "model": ..., "remember_key": ...}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.provider = data.get("provider", self.provider)
            self.last_folder = data.get("last_folder", "")
            self.options = data.get("options", {})
        except (OSError, ValueError, AttributeError):
            pass

    def for_provider(self, provider_id):
        return self.options.setdefault(provider_id, {})

    def save(self):
        options = {
            pid: {k: v for k, v in opts.items() if k != "api_key" or opts.get("remember_key")}
            for pid, opts in self.options.items()
        }
        data = {"provider": self.provider, "last_folder": self.last_folder, "options": options}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # API keys may be stored here, so only the user may read the file
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
