"""Wspólna część wiersza poleceń. Polecenia systemowe dodaje platforma."""
import argparse
import subprocess
import sys

from glowdeck import __version__, platforms


def run(args):
    from glowdeck import panel
    return panel.main(autostart=args.autostart)


def main(argv=None):
    platform = platforms.current()
    parser = argparse.ArgumentParser(prog="glow-deck", description="Glow Deck — RGB i ekran USB")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("run", help="Uruchom panel Glow Deck")
    runner.add_argument("--autostart", action="store_true",
                        help="Zacznij w zasobniku i od razu zastosuj aktywny profil")
    runner.set_defaults(handler=run)
    platform.add_commands(commands)
    args = parser.parse_args(argv)
    platform.check_user()
    return args.handler(args)


def entry():
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(errors="replace")  # a Windows console may lack some characters
    try:
        return main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Glow Deck — {error}")
