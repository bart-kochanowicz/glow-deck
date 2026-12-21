#!/usr/bin/env python3
"""Uruchamia Glow Deck z katalogu projektu, bez instalowania pakietu."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from glowdeck.cli import entry  # noqa: E402

if __name__ == "__main__":
    sys.exit(entry())
