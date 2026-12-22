"""Testy wywołań systemowych Windows. Działają też pod Wine."""
import sys
import unittest

if sys.platform != "win32":
    raise unittest.SkipTest("Testy tylko dla Windows")
