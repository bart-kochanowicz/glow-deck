"""Instalacja, autostart i diagnostyka na Fedorze i Bazzite x86_64."""
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import glowdeck
from glowdeck import logo
from glowdeck.platforms.linux import devices, signalrgb_repo

PACKAGE = Path(glowdeck.__file__).resolve().parent
LAUNCHER = Path(__file__).parent / "data/launch.sh"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
ROOT = DATA / "glow-deck"
CURRENT = ROOT / "current"
# Named after the application ID, so Wayland panels find the window icon.
DESKTOP = DATA / "applications/pl.glowdeck.Panel.desktop"
LEGACY_DESKTOP = DATA / "applications/glow-deck.desktop"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
AUTOSTART = CONFIG / "autostart/glow-deck.desktop"
RUNNER = "run.py"
ICON = "icon.svg"
# Flat copies made before the code became a package.
LEGACY_FILES = ("panel.py", "hardware.py", "memory_rgb.py", "devices.py", "dashboard.py",
                "tray.py", "power.py", "gamescope.py", "profiles.py")


def managed(entry):
    return entry.is_file() and "X-GlowDeck-Managed=true" in entry.read_text().splitlines()


def installed():
    return (CURRENT / "version").is_file()


def copy_app(target):
    """Standalone copy, so the panel keeps working when the source directory moves."""
    remove_app(target)
    shutil.copytree(PACKAGE, target / PACKAGE.name, ignore=shutil.ignore_patterns("__pycache__"))
    (target / RUNNER).write_text(
        "import sys\n\nfrom glowdeck.cli import entry\n\nsys.exit(entry())\n")
    (target / ICON).write_text(logo.svg())


def remove_app(target):
    for name in (RUNNER, ICON, *LEGACY_FILES):
        (target / name).unlink(missing_ok=True)
    for name in (PACKAGE.name, "__pycache__"):
        shutil.rmtree(target / name, ignore_errors=True)


def extract(deb, stage):
    # Extract the vendor application and icon only. Never run Debian maintainer scripts.
    archive = deb.with_name("data.tar.zst")
    with archive.open("wb") as stream:
        subprocess.run(["ar", "p", deb, archive.name], stdout=stream, check=True)
    subprocess.run([
        "tar", "--extract", "--file", archive, "--directory", stage,
        "--no-same-owner", "./opt/signalrgb", "./usr/share/pixmaps/signalrgb.png",
    ], check=True)
    shutil.copy2(LAUNCHER, stage / "launch.sh")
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


def desktop_entry(target):
    return f"""[Desktop Entry]
Type=Application
Name=Glow Deck
Comment=Sterowanie oświetleniem RGB i ekranami USB
Exec=/usr/bin/python3 "{target}/{RUNNER}" run
Icon={target}/{ICON}
Categories=Settings;HardwareSettings;
StartupWMClass=pl.glowdeck.Panel
Terminal=false
X-GlowDeck-Managed=true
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
    if (CURRENT.exists() and not installed()) or (DESKTOP.exists() and not managed(DESKTOP)):
        raise RuntimeError("Istnieje już katalog lub skrót spoza instalacji Glow Deck")
    ROOT.mkdir(parents=True, exist_ok=True)
    DESKTOP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        work = Path(temp)
        deb, version = signalrgb_repo.fetch(work)
        stage = work / "new"
        stage.mkdir()
        extract(deb, stage)
        copy_app(stage)
        link_libraries(stage)
        check_libraries(stage)
        (stage / "version").write_text(version + "\n")
        shortcut = work / DESKTOP.name
        shortcut.write_text(desktop_entry(CURRENT))
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", shortcut], check=True)

        activate(stage, shortcut)
        LEGACY_DESKTOP.unlink(missing_ok=True)
    if managed(AUTOSTART):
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
    if not installed():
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
ExecStart=/usr/bin/python3 -u "{standalone}/{RUNNER}" background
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
    if AUTOSTART.exists() and not managed(AUTOSTART):
        if enable:
            raise RuntimeError(f"Istnieje własny wpis autostartu użytkownika w {AUTOSTART}")
        return
    if not enable:
        AUTOSTART.unlink(missing_ok=True)
        gamescope_startup(False, standalone)
        if managed(DESKTOP) and not installed():
            DESKTOP.unlink()
        if standalone.is_dir():
            remove_app(standalone)
            if not any(standalone.iterdir()):
                standalone.rmdir()
        return
    if not DATA.is_absolute() or any(ch in str(DATA) for ch in '\n\r"\\`$%'):
        raise ValueError("Nieobsługiwana ścieżka XDG_DATA_HOME")
    standalone.mkdir(parents=True, exist_ok=True)
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    copy_app(standalone)
    AUTOSTART.write_text(f"""[Desktop Entry]
Type=Application
Name=Glow Deck
Comment=Uruchom podświetlenie i ekran USB
Exec=/usr/bin/python3 "{standalone}/{RUNNER}" run --autostart
Icon={standalone}/{ICON}
Terminal=false
X-GlowDeck-Managed=true
""")
    # A full installation has its own menu entry for the same application ID.
    if not installed() and (managed(DESKTOP) or not DESKTOP.exists()):
        DESKTOP.parent.mkdir(parents=True, exist_ok=True)
        DESKTOP.write_text(desktop_entry(standalone))
    gamescope_startup(True, standalone)
    print(f"Włączono autostart Glow Deck — {AUTOSTART}")


def uninstall():
    autostart(False)
    if installed():
        shutil.rmtree(CURRENT)
        for entry in (DESKTOP, LEGACY_DESKTOP):
            entry.unlink(missing_ok=True)
        if not any(ROOT.iterdir()):
            ROOT.rmdir()
    print("Zachowano ustawienia SignalRGB oraz ewentualne reguły udev.")


def signalrgb():
    launcher = CURRENT / "launch.sh"
    if not launcher.is_file():
        raise RuntimeError("Najpierw uruchom ./install.sh")
    os.execl(launcher, str(launcher))


def background():
    from glowdeck import background as worker
    worker.main()


def register(commands):
    installer = commands.add_parser("install", help="Zainstaluj lub zaktualizuj aplikację i SignalRGB")
    installer.add_argument("--devices", action="store_true",
                           help="Skonfiguruj również dostęp do MSI i Turing przez udev (sudo)")
    installer.set_defaults(handler=lambda args: install(args.devices))
    startup = commands.add_parser("autostart", help="Dodaj panel do autostartu lub odśwież jego kopię")
    startup.add_argument("--disable", action="store_true", help="Usuń wpis autostartu")
    startup.set_defaults(handler=lambda args: autostart(not args.disable))
    for name, handler, text in (
        ("doctor", doctor, "Sprawdź biblioteki i uprawnienia urządzeń"),
        ("devices", devices.setup, "Zainstaluj reguły udev (sudo)"),
        ("background", background, "Steruj urządzeniami bez okna (sesja Gamescope)"),
        ("signalrgb", signalrgb, "Uruchom SignalRGB"),
        ("uninstall", uninstall, "Usuń aplikację i skrót"),
    ):
        # The default argument binds each handler, not the last one of the loop.
        commands.add_parser(name, help=text).set_defaults(handler=lambda args, run=handler: run())
