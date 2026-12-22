"""Pobierz podpisany sterownik PawnIO i jego moduł SMBus do build/pawnio.

Wersje i sumy są stałe. Zmieniaj je razem, po przejrzeniu kodu modułu
https://github.com/namazso/PawnIO.Modules/blob/0.2.12/SmbusPIIX4.p
"""
import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

TARGET = Path(__file__).resolve().parents[2] / "build/pawnio"
MODULES = ("https://github.com/namazso/PawnIO.Modules/releases/download/0.2.12/release_0_2_12.zip",
           "09698897ce19b92f1043a2e322cfcf0b1fe823e0b576971b178a65244fb0af9d")
DRIVER = ("https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe",
          "1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032")


def download(url, digest):
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f"Zła suma kontrolna: {url}")
    return data


def main():
    TARGET.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(download(*MODULES))) as archive:
        for name in ("SmbusPIIX4.bin", "Echo.bin", "COPYING"):
            (TARGET / name).write_bytes(archive.read(name))
    (TARGET / "PawnIO_setup.exe").write_bytes(download(*DRIVER))
    print("Gotowe —", TARGET)


if __name__ == "__main__":
    main()
