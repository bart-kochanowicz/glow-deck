"""Start spakowanej aplikacji. Wersja okienkowa nie ma konsoli."""
import ctypes
import os
import sys
from pathlib import Path

windowed = Path(sys.executable).stem.lower() == "glowdeck"
if windowed:
    folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "glow-deck"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        log = (folder / "log.txt").open("w", encoding="utf-8", buffering=1)
    except PermissionError:  # another copy keeps its log
        log = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stderr = log
    if len(sys.argv) == 1:
        sys.argv.append("run")

from glowdeck.cli import entry  # noqa: E402

try:
    sys.exit(entry())
except SystemExit as result:
    if windowed and isinstance(result.code, str):
        print(result.code)
        ctypes.WinDLL("user32").MessageBoxW(None, result.code, "Glow Deck", 0x10)
    raise
