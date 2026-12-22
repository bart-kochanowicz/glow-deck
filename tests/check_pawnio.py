"""Sprawdź prawdziwy sterownik PawnIO bez dotykania SMBus. Wymaga Windows i administratora.

Uruchom po fetch_pawnio.py i instalacji sterownika. Na maszynie wirtualnej moduł
SMBus ma odmówić pracy, bo nie znajduje kontrolera AMD.
"""
import platform
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from glowdeck.drivers import msi  # noqa: E402
from glowdeck.platforms.windows import devices, pawnio  # noqa: E402

FILES = Path(__file__).resolve().parents[1] / "build/pawnio"
NOT_SUPPORTED = 50

if devices.board_name() == msi.BOARD:
    sys.exit("To sprawdzenie jest dla maszyny testowej. Tu użyj: glow-deck-cli ram")
with closing(pawnio.Module((FILES / "Echo.bin").read_bytes())) as echo:
    assert echo.execute("ioctl_not", (7,), 1) == (~7,)
try:
    pawnio.Module((FILES / "SmbusPIIX4.bin").read_bytes())
except OSError as error:
    assert error.winerror == NOT_SUPPORTED, error
else:
    sys.exit("Moduł SMBus wczytany na maszynie bez kontrolera AMD")
print("PawnIO OK, Windows", platform.version())
