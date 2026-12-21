"""Pobieranie SignalRGB z podpisanego repozytorium APT wydawcy."""

import hashlib
import re
import subprocess
from email.parser import Parser
from pathlib import Path

BASE = "https://pkgs.signalrgb.com"
FINGERPRINT = "9732D971D1DFC80AF59B30107A22FD695C82F229"
INDEX = "main/binary-amd64/Packages"


def download(url, output):
    subprocess.run([
        "curl", "-q", "--proto", "=https", "--fail", "--location", "--silent",
        "--show-error", "--retry", "2", "--connect-timeout", "15",
        "--output", output, f"{BASE}/{url}",
    ], check=True)


def check_file(path, size, digest):
    if path.stat().st_size != int(size):
        raise ValueError(f"{path.name} — niezgodny rozmiar")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != digest:
        raise ValueError(f"{path.name} — niezgodna suma SHA-256")


def verify_release(work):
    home = work / "gnupg"
    home.mkdir(mode=0o700)
    key = work / "key.asc"
    keyring = work / "key.gpg"
    download("signalrgb-archive-keyring.asc", key)
    gpg = ["gpg", "--no-options", "--homedir", home, "--batch"]
    info = subprocess.check_output(
        [*gpg, "--with-colons", "--show-keys", key], text=True
    ).splitlines()
    fingerprints = [line.split(":")[9] for line in info if line.startswith("fpr:")]
    # The first fingerprint belongs to the primary key. Subkeys may sign releases.
    if sum(line.startswith("pub:") for line in info) != 1 or fingerprints[:1] != [FINGERPRINT]:
        raise ValueError("Nieznany klucz wydawcy SignalRGB")
    subprocess.run([*gpg, "--output", keyring, "--dearmor", key], check=True)

    signed = work / "InRelease"
    release = work / "Release"
    download("apt/dists/stable/InRelease", signed)
    subprocess.run([
        "gpgv", "--homedir", home, "--keyring", keyring,
        "--output", release, signed,
    ], check=True)
    return release.read_text()


def index_checksum(release):
    fields = Parser().parsestr(release)
    if fields["Origin"] != "SignalRGB" or fields["Suite"] != "stable":
        raise ValueError("Oczekiwano repozytorium SignalRGB stable")
    for row in fields.get("SHA256", "").splitlines():
        if row.strip():
            digest, size, path = row.split()
            if path == INDEX:
                return size, digest
    raise ValueError("Brak sumy SHA-256 indeksu amd64")


def package_info(index):
    for record in index.strip().split("\n\n"):
        fields = Parser().parsestr(record)
        if fields["Package"] != "signalrgb" or fields["Architecture"] != "amd64":
            continue
        filename = fields.get("Filename", "")
        if not re.fullmatch(r"pool/stable/main/s/signalrgb/signalrgb_[\w.+~-]+_amd64\.deb", filename):
            raise ValueError("Nieoczekiwana ścieżka pakietu")
        if not all(fields[key] for key in ("Version", "Size", "SHA256")):
            raise ValueError("Niekompletne metadane pakietu")
        return fields
    raise ValueError("Brak pakietu signalrgb dla amd64")


def fetch(work: Path):
    size, digest = index_checksum(verify_release(work))
    index = work / "Packages"
    download(f"apt/dists/stable/{INDEX}", index)
    check_file(index, size, digest)
    package = package_info(index.read_text())
    print(f"Pobieram SignalRGB {package['Version']} ({int(package['Size']) // 1048576} MiB)…",
          flush=True)
    deb = work / "signalrgb.deb"
    download(f"apt/{package['Filename']}", deb)
    check_file(deb, package["Size"], package["SHA256"])
    return deb, package["Version"]
