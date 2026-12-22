"""Start spakowanej aplikacji. Wersja okienkowa nie ma konsoli."""
import ctypes
import os
import sys
from pathlib import Path

windowed = Path(sys.executable).stem.lower() == "glowdeck"
helper = sys.argv[1:2] == ["ram-helper"]


def open_log():
    if not helper:  # it has administrator rights and must not write to the user's folder
        folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "glow-deck"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            return (folder / "log.txt").open("w", encoding="utf-8", buffering=1)
        except PermissionError:  # another copy keeps its log
            pass
    return open(os.devnull, "w", encoding="utf-8")


if windowed:
    sys.stdout = sys.stderr = open_log()
    if len(sys.argv) == 1:
        sys.argv.append("run")

from glowdeck.cli import entry  # noqa: E402

try:
    sys.exit(entry())
except SystemExit as result:
    if windowed and not helper and isinstance(result.code, str):
        print(result.code)
        ctypes.WinDLL("user32").MessageBoxW(None, result.code, "Glow Deck", 0x10)
    raise
