"""Testy wymagające Linuksa i PyGObject."""
import sys
import unittest

if sys.platform != "linux":
    raise unittest.SkipTest("Testy tylko dla Linuksa")
