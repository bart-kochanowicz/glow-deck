#!/usr/bin/env python3
"""Glow Deck — SignalRGB dla Fedory i Bazzite x86_64."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import devices
import repository

SOURCE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
ROOT = DATA / "glow-deck"
CURRENT = ROOT / "current"
DESKTOP = DATA / "applications/glow-deck.desktop"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
AUTOSTART = CONFIG / "autostart/glow-deck.desktop"
PANEL_FILES = ("panel.py", "hardware.py", "memory_rgb.py", "devices.py", "dashboard.py",
               "tray.py", "power.py", "gamescope.py", "profiles.py")


def extract(deb, stage):
    # Extract the vendor application and icon only. Never run Debian maintainer scripts.
    archive = deb.with_name("data.tar.zst")
    with archive.open("wb") as stream:
        subprocess.run(["ar", "p", deb, archive.name], stdout=stream, check=True)
    subprocess.run([
        "tar", "--extract", "--file", archive, "--directory", stage,
        "--no-same-owner", "./opt/signalrgb", "./usr/share/pixmaps/signalrgb.png",
    ], check=True)
    shutil.copy2(SOURCE / "launch.sh", stage / "launch.sh")
    (stage / "launch.sh").chmod(0o755)


def link_libraries(stage, libdir=Path("/usr/lib64")):
    compat = stage / "compat"
    compat.mkdir()
    for name, fedora_name in (("libbz2.so.1.0", "libbz2.so.1"),
                              ("libtesseract.so.5", "libtesseract.so.5.5")):
        if not (libdir / name).exists() and (libdir / fedora_name).exists():
            (compat / name).symlink_to(libdir / fedora_name)


def check_libraries(stage):
    app = stage / "opt/signalrgb"
    env = dict(os.environ, LD_LIBRARY_PATH=f"{app}/lib:{stage}/compat", LC_ALL="C")
    for binary in ("SignalRgb", "SignalRgbLcdWebHost", "QtWebEngineProcess",
                   "plugins/platforms/libqwayland.so", "plugins/platforms/libqxcb.so"):
        result = subprocess.run(["ldd", "-r", app / binary], env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        errors = [line for line in result.stdout.splitlines()
                  if "not found" in line or "undefined symbol" in line]
        if result.returncode or errors:
            raise RuntimeError(f"Błąd bibliotek {binary}\n" + ("\n".join(errors) or result.stdout))
    if not Path("/usr/share/tesseract/tessdata/eng.traineddata").exists():
        print("Brak angielskiego modelu OCR. Sprawdź pakiet tesseract-langpack-eng.")


def desktop_entry():
    return f"""[Desktop Entry]
Type=Application
Name=Glow Deck
Comment=Sterowanie oświetleniem RGB i ekranami USB
Exec=/usr/bin/python3 "{CURRENT}/panel.py"
Icon={CURRENT}/usr/share/pixmaps/signalrgb.png
Categories=Settings;HardwareSettings;
StartupWMClass=pl.glowdeck.Panel
Terminal=false
"""


def install(with_devices=False):
    if sys.version_info < (3, 11):
        raise RuntimeError("Wymagany Python 3.11 lub nowszy")
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("Wymagany Linux x86_64")
    if not DATA.is_absolute() or any(ch in str(DATA) for ch in '\n\r"\\`$%:'):
        raise ValueError("Użyj bezwzględnej ścieżki XDG_DATA_HOME bez znaków specjalnych")
    tools = ("curl", "gpg", "gpgv", "ar", "tar", "zstd", "ldd")
    missing = [tool for tool in tools if not shutil.which(tool)]
    if missing:
        raise RuntimeError("Brakujące narzędzia — " + ", ".join(missing))
    if (CURRENT.exists() or DESKTOP.exists()) and not (CURRENT / "version").is_file():
        raise RuntimeError("Istnieje już katalog lub skrót spoza instalacji Glow Deck")
    ROOT.mkdir(parents=True, exist_ok=True)
    DESKTOP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        work = Path(temp)
        deb, version = repository.fetch(work)
        stage = work / "new"
        stage.mkdir()
        extract(deb, stage)
        for name in PANEL_FILES:
            shutil.copy2(SOURCE / name, stage / name)
        link_libraries(stage)
        check_libraries(stage)
        (stage / "version").write_text(version + "\n")
        shortcut = work / DESKTOP.name
        shortcut.write_text(desktop_entry())
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", shortcut], check=True)

        activate(stage, shortcut)
    if AUTOSTART.is_file() and "X-GlowDeck-Managed=true" in AUTOSTART.read_text().splitlines():
        autostart(True)
    print(f"Zainstalowano SignalRGB {version}. W menu wybierz Glow Deck.")
    if with_devices:
        return devices.setup()
    devices.diagnose()


def activate(stage, shortcut):
    previous = stage.parent / "previous"
    if CURRENT.exists():
        CURRENT.rename(previous)
    try:
        stage.rename(CURRENT)
        shortcut.replace(DESKTOP)
    except BaseException:
        if not stage.exists():
            CURRENT.rename(stage)
        if previous.exists():
            previous.rename(CURRENT)
        raise


def doctor():
    ready = devices.diagnose()
    if not (CURRENT / "version").is_file():
        print("Brak lokalnej instalacji Glow Deck. Uruchom ./install.sh")
        return 1
    print("SignalRGB", (CURRENT / "version").read_text().strip())
    check_libraries(CURRENT)
    print("Biblioteki SignalRGB — OK")
    return 0 if ready else 1


def gamescope_startup(enable, standalone):
    units = CONFIG / "systemd/user"
    template = units / "glow-deck-gamescope@.service"
    marker = "# Managed by Glow Deck"
    if template.exists() and not template.read_text().startswith(marker):
        raise RuntimeError(f"Istnieje własna usługa {template}")
    if enable and not Path("/usr/lib/systemd/user/gamescope-session-plus@.service").exists():
        return
    if enable:
        units.mkdir(parents=True, exist_ok=True)
        template.write_text(f"""{marker}
[Unit]
Description=Glow Deck (Gamescope %i)
PartOf=gamescope-session-plus@%i.service graphical-session.target
After=gamescope-session-plus@%i.service graphical-session.target

[Service]
ExecStart=/usr/bin/python3 -u "{standalone}/gamescope.py"
Restart=on-failure
RestartSec=5
""")
    for session in ("steam", "ogui-steam"):
        wants = units / f"gamescope-session-plus@{session}.service.wants"
        link = wants / f"glow-deck-gamescope@{session}.service"
        if enable:
            wants.mkdir(parents=True, exist_ok=True)
            if not link.is_symlink():
                link.symlink_to(template)
        elif link.is_symlink() and link.readlink() == template:
            link.unlink()
    if not enable:
        template.unlink(missing_ok=True)
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS") and shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)


def autostart(enable):
    standalone = ROOT / "autostart"
    if AUTOSTART.exists() and "X-GlowDeck-Managed=true" not in AUTOSTART.read_text().splitlines():
        if enable:
            raise RuntimeError(f"Istnieje własny wpis autostartu użytkownika w {AUTOSTART}")
        return
    if not enable:
        AUTOSTART.unlink(missing_ok=True)
        gamescope_startup(False, standalone)
        if standalone.is_dir():
            for name in PANEL_FILES:
                (standalone / name).unlink(missing_ok=True)
            shutil.rmtree(standalone / "__pycache__", ignore_errors=True)
            if not any(standalone.iterdir()):
                standalone.rmdir()
        return
    if not DATA.is_absolute() or any(ch in str(DATA) for ch in '\n\r"\\`$%'):
        raise ValueError("Nieobsługiwana ścieżka XDG_DATA_HOME")
    standalone.mkdir(parents=True, exist_ok=True)
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    for name in PANEL_FILES:
        shutil.copy2(SOURCE / name, standalone / name)
    AUTOSTART.write_text(f"""[Desktop Entry]
Type=Application
Name=Glow Deck
Comment=Uruchom podświetlenie i ekran USB
Exec=/usr/bin/python3 "{standalone}/panel.py" --autostart
Icon=preferences-desktop-color
Terminal=false
X-GlowDeck-Managed=true
""")
    gamescope_startup(True, standalone)
    print(f"Włączono autostart Glow Deck — {AUTOSTART}")


def uninstall():
    autostart(False)
    if (CURRENT / "version").is_file():
        shutil.rmtree(CURRENT)
        DESKTOP.unlink(missing_ok=True)
        if not any(ROOT.iterdir()):
            ROOT.rmdir()
    print("Zachowano ustawienia SignalRGB oraz ewentualne reguły udev.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    installer = commands.add_parser("install", help="Zainstaluj lub zaktualizuj aplikację")
    installer.add_argument("--devices", action="store_true",
                           help="Skonfiguruj również dostęp do MSI i Turing przez udev (sudo)")
    commands.add_parser("doctor", help="Sprawdź biblioteki i uprawnienia urządzeń")
    commands.add_parser("devices", help="Zainstaluj reguły udev (sudo)")
    startup = commands.add_parser("autostart", help="Dodaj panel do autostartu lub odśwież jego kopię")
    startup.add_argument("--disable", action="store_true", help="Usuń wpis autostartu")
    commands.add_parser("run", help="Uruchom panel Glow Deck")
    commands.add_parser("signalrgb", help="Uruchom SignalRGB")
    commands.add_parser("uninstall", help="Usuń aplikację i skrót")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Uruchom jako użytkownik sesji graficznej, bez sudo")
    if args.command == "install":
        return install(args.devices)
    if args.command == "autostart":
        return autostart(not args.disable)
    if args.command == "run":
        import panel
        return panel.main()
    if args.command == "signalrgb":
        launcher = CURRENT / "launch.sh"
        if not launcher.is_file():
            raise RuntimeError("Najpierw uruchom ./install.sh")
        os.execl(launcher, str(launcher))
    return {"doctor": doctor, "devices": devices.setup, "uninstall": uninstall}[args.command]()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Glow Deck — {error}")
