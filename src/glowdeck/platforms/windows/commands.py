"""Autostart i diagnostyka w Windows."""
import subprocess
import sys
import winreg
from pathlib import Path

from glowdeck.platforms.windows import devices, lhm, ram

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Glow Deck"


def startup_command():
    if getattr(sys, "frozen", False):  # a packaged application
        program = [Path(sys.executable).with_name("GlowDeck.exe")]
    else:
        # pythonw has no console window.
        program = [Path(sys.executable).with_name("pythonw.exe"), Path(sys.argv[0]).resolve()]
    return subprocess.list2cmdline([str(item).replace("/", "\\") for item in program]
                                   + ["run", "--autostart"])


def autostart(enable):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enable:
            command = startup_command()
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command)
            print(f"Włączono autostart Glow Deck — {command}")
            return
        try:
            winreg.DeleteValue(key, NAME)
        except FileNotFoundError:
            pass
        print("Wyłączono autostart Glow Deck.")


def doctor():
    print("Płyta główna —", devices.board_name() or "nieznana")
    ready = True
    for name, find in (("MSI Mystic Light", devices.lighting_path),
                       ("Turing LCD 3,5″", devices.display_port)):
        try:
            print(f"{name} — {find()}")
        except OSError as error:
            print(f"{name} — {error}")
            ready = False
    for name in devices.rivals(devices.BUS_RIVALS):
        print(f"{name} jest uruchomiony. Zamknij go przed użyciem Glow Deck.")
        ready = False
    try:
        reading = lhm.read()
        print(f"LibreHardwareMonitor — CPU {reading.cpu_temp}°C, {reading.cpu_watts} W")
    except (OSError, ValueError):
        print("LibreHardwareMonitor — brak. Bez niego nie ma temperatury CPU ani poboru mocy.")
    ready = ram.report() and ready
    return 0 if ready else 1


def quit_panel():
    from glowdeck.platforms.windows.tray import quit_running
    quit_running()
    ram.stop()


def memory(args):
    if args.enable:
        ram.enable()
    elif args.disable:
        ram.disable()
    else:
        return 0 if ram.report() else 1


def register(commands):
    startup = commands.add_parser("autostart", help="Uruchamiaj panel po zalogowaniu")
    startup.add_argument("--disable", action="store_true", help="Wyłącz autostart")
    startup.set_defaults(handler=lambda args: autostart(not args.disable))
    commands.add_parser("doctor", help="Sprawdź urządzenia i czujniki").set_defaults(
        handler=lambda args: doctor())
    lights = commands.add_parser("ram", help="Sprawdź podświetlenie RAM")
    action = lights.add_mutually_exclusive_group()
    action.add_argument("--enable", action="store_true", help="Włącz (administrator)")
    action.add_argument("--disable", action="store_true", help="Wyłącz (administrator)")
    lights.set_defaults(handler=memory)
    commands.add_parser("ram-helper").set_defaults(handler=lambda args: ram.serve())
    commands.add_parser("quit", help="Zamknij uruchomiony panel").set_defaults(
        handler=lambda args: quit_panel())
