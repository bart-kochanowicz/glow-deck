# PyInstaller w MSYS2 UCRT64, po pobraniu sterownika przez fetch_pawnio.py:
#   pyinstaller packaging/windows/glow-deck.spec
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from glowdeck import logo

icon = Path(workpath) / "glow-deck.ico"
icon.parent.mkdir(parents=True, exist_ok=True)
sizes = (16, 20, 24, 32, 40, 48, 64, 256)
logo.icon(256).save(icon, sizes=[(size, size) for size in sizes],
                    append_images=[logo.icon(size) for size in sizes[:-1]])

# Licences of GTK and the other libraries from MSYS2.
licenses = Path(sys.prefix) / "share/licenses"
pawnio = ROOT / "build/pawnio"

analysis = Analysis(
    [str(ROOT / "packaging/windows/launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(ROOT / "LICENSE"), "."), (str(licenses), "licenses"),
           (str(pawnio / "SmbusPIIX4.bin"), "pawnio"), (str(pawnio / "COPYING"), "pawnio")],
    # Loaded only when used, so the analysis cannot see them.
    hiddenimports=["glowdeck.panel", *[f"glowdeck.platforms.windows.{path.stem}" for path in
                                       (ROOT / "src/glowdeck/platforms/windows").glob("*.py")
                                       if path.stem != "__init__"]],
    hooksconfig={"gi": {"module-versions": {"Gtk": "4.0", "Gdk": "4.0", "Gsk": "4.0"},
                        "icons": ["Adwaita"], "themes": [], "languages": ["pl"]}},
    excludes=["tkinter", "glowdeck.platforms.linux", "glowdeck.background"],
)
archive = PYZ(analysis.pure)
options = {"exclude_binaries": True, "icon": str(icon), "upx": False}
window = EXE(archive, analysis.scripts, name="GlowDeck", console=False, **options)
console = EXE(archive, analysis.scripts, name="glow-deck-cli", console=True, **options)
COLLECT(window, console, analysis.binaries, analysis.datas, name="GlowDeck", upx=False)
