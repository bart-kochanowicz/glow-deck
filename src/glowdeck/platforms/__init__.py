"""Wybór implementacji systemowej. Moduły systemowe ładują się dopiero przy użyciu."""
import sys
from functools import lru_cache


@lru_cache(maxsize=1)
def current():
    if sys.platform == "linux":
        from glowdeck.platforms.linux import LinuxPlatform
        return LinuxPlatform()
    if sys.platform == "win32":
        from glowdeck.platforms.windows import WindowsPlatform
        return WindowsPlatform()
    raise RuntimeError(f"Nieobsługiwany system {sys.platform}")
